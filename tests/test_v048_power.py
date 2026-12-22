"""Power-loss mitigation tests. These do not simulate flash hardware."""
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from pi84 import auto_ota, calc_ota, durability, power_storage, remote_update, system_info
from pi84.config import Config
from pi84.history import History
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"pi"/"bootstrap"))
import ota
class Net:
    def ota_available(self): return True
    def ota_restart_safe(self): return True


class StorageTests(unittest.TestCase):
    def test_root_normal_and_overlay(self):
        rw = frozenset(["rw"])
        ro = frozenset(["ro"])
        self.assertEqual(power_storage.inspect(lambda p: ("ext4", rw)),
                         {"mode": "standard", "ready": True})
        self.assertFalse(power_storage.inspect(lambda p: ("overlay", rw))["ready"])
        self.assertFalse(power_storage.inspect(lambda p: ("ext4", ro))["ready"])
        def mounted(p):
            return ("overlay", rw) if p == "/" else ("ext4", rw)
        self.assertTrue(power_storage.inspect(mounted)["ready"])
        def broken(p):
            return ("ext4", ro) if p == "/var/lib/pi84" else mounted(p)
        self.assertEqual(power_storage.inspect(broken)["missing_persistent_paths"],
                         ["/var/lib/pi84"])

    def test_unknown_fails_closed(self):
        def missing(p):
            raise OSError("mount missing")
        self.assertFalse(power_storage.inspect(missing)["ready"])
        with patch.object(power_storage, "inspect", return_value=power_storage.inspect(missing)):
            with self.assertRaises(RuntimeError):
                power_storage.require_persistent()
            with self.assertRaises(RuntimeError):
                power_storage.require_maintenance()

    def test_protected_root_no_local_maintenance(self):
        with patch.object(power_storage, "inspect", return_value={"mode":"protected_root","ready":True}):
            self.assertTrue(power_storage.require_persistent()["ready"])
            with self.assertRaises(RuntimeError):
                power_storage.require_maintenance()

    def test_atomic_config_and_journal_sync_directory_after_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            observed = []
            real_sync = os.fsync
            def sync(fd):
                observed.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
                real_sync(fd)
            with patch.object(os, "fsync", side_effect=sync):
                cfg = Config(root/"config.json")
                self.assertEqual(observed, ["file","directory"])
                observed.clear()
                calc_ota.atomic_json(root/"journal.json", {"state":"test"})
                self.assertEqual(observed, ["file","directory"])
                observed.clear()
                ota.atomic_json(root/"bootstrap.json", {"state":"test"})
                self.assertEqual(observed, ["file","directory"])
                observed.clear()
                ota.durable_unlink(root/"bootstrap.json")
                self.assertEqual(observed, ["directory"])
            self.assertEqual(calc_ota.read_json(root/"journal.json", {}), {"state":"test"})
            self.assertEqual(Config(root/"config.json").snapshot(), cfg.snapshot())

    def test_tree_flushes_descendants_before_directory_entries(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"child").mkdir()
            (root/"child"/"data").write_text("test")
            observed = []
            real_sync = os.fsync
            def sync(fd):
                observed.append(Path(os.readlink("/proc/self/fd/"+str(fd))).relative_to(root))
                real_sync(fd)
            with patch.object(os, "fsync", side_effect=sync):
                ota.sync_tree(root)
            self.assertEqual(observed, [Path("child/data"),Path("child"),Path(".")])
            (root/"link").symlink_to(root/"child"/"data")
            with self.assertRaises(ValueError):
                ota.sync_tree(root)

    def test_history_synchronous_extra_and_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"history.db"
            history = History(path)
            chat = history.new()
            with history.db() as db:
                self.assertEqual(db.execute("PRAGMA synchronous").fetchone()[0], 3)
            self.assertEqual(History(path).current(),chat)

    def test_bootstrap_and_runtime_storage_check_match(self):
        root = Path(__file__).resolve().parents[1]/"pi"
        self.assertEqual((root/"bootstrap/power_storage.py").read_bytes(),
                         (root/"pi84/power_storage.py").read_bytes())


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.scheduler = auto_ota.AutomaticOTA(Config(self.root/"config.json"), Net(), threading.Event(),enabled=True)
        self.bridge = patch.dict(os.environ, {"PI84_OTA_BRIDGE":str(self.root/"bridge")})
        self.bridge.start()
        self.addCleanup(self.bridge.stop)
        (self.root/"bridge").mkdir()

    def blocked(self):
        with self.assertRaises(system_info.PowerError):
            with self.scheduler.power_guard():
                self.fail("Power allowed during update")

    def test_power_conflicts_and_releases_lease(self):
        with self.scheduler.power_guard():
            self.blocked()
        self.assertTrue(self.scheduler.lock.acquire(False))
        self.scheduler.lock.release()
        for flag in ("restarting",):
            setattr(self.scheduler,flag,True)
            self.blocked()
            setattr(self.scheduler,flag,False)
        self.scheduler.pending_path.touch()
        self.blocked()
        self.scheduler.pending_path.unlink()
        self.scheduler.manual_waiting.set()
        self.blocked()
        self.scheduler.manual_waiting.clear()
        with self.scheduler.power_guard():
            pass

    def test_activity_and_canceled_bridge(self):
        self.assertEqual(self.scheduler.activity(),0)
        request = self.root/"bridge"/"request.json"
        response = self.root/"bridge"/"response.json"
        calc_ota.atomic_json(request, {"id":"1","action":"check"})
        self.assertTrue(remote_update.outstanding())
        self.assertEqual(self.scheduler.activity(),1)
        self.blocked()
        calc_ota.atomic_json(response, {"id":"old","state":"ready"})
        self.blocked()
        calc_ota.atomic_json(response, {"id":"1","state":"ready"})
        self.assertFalse(remote_update.outstanding())
        self.assertEqual(self.scheduler.activity(),0)
        self.scheduler.pending_path.touch()
        self.assertEqual(self.scheduler.activity(),2)
        self.blocked()

    def test_manual_rejects_scheduled_shutdown(self):
        with patch.object(system_info,"power_pending",return_value=True):
            with self.assertRaises(calc_ota.TransferError):
                with self.scheduler.manual(threading.Event(),lambda:None):
                    self.fail("Update allowed while shutdown is scheduled")
        self.assertFalse(self.scheduler.lock.locked())
        self.assertFalse(self.scheduler.manual_waiting.is_set())


if __name__ == "__main__":
    unittest.main()
