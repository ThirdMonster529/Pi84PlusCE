"""Deterministic scheduling, idle reservation and exclusive bridge lease tests."""
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from pi84 import auto_ota as a, calc_ota, protocol as p, remote_update
from pi84.config import Config
from pi84.network import Network
from test_ota_v031 import PTY, manual_ota, ota


class Clock:
    def __init__(self):self.t=1000
    def __call__(self):return self.t
    def advance(self,seconds):self.t+=seconds


class Net:
    online=False
    safe=True
    def ota_available(self):return self.online
    def ota_restart_safe(self):return self.safe


class Client:
    def __init__(self,version=a.MIN_IDLE_VERSION):
        self.handshake=True;self.reported_slot=(0,version);self.active=None
        self.worker=None;self.image=None;self.live=None;self.restart_until=0
        self.closed=threading.Event();self.out=queue.Queue();self.control=queue.Queue()
        self.frames=[]
    def emit(self,kind,payload=b""):self.frames.append((kind,payload))


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg=Config(Path(self.tmp.name)/"config.json")
        self.net=Net();self.stop=threading.Event();self.clock=Clock()
        self.ota=a.AutomaticOTA(self.cfg,self.net,self.stop,clock=self.clock,enabled=True)
        self.ticket=(Path(self.tmp.name),"test-token")
        self.power=patch("pi84.system_info.power_pending",return_value=False)
        self.power.start()
    def tearDown(self):
        self.stop.set()
        if self.ota.worker:self.ota.worker.join(2)
        self.power.stop();self.tmp.cleanup()
    def settle(self):
        if self.ota.worker:self.ota.worker.join(2)
    def stage(self,session=None):
        self.net.online=True
        with patch.object(remote_update,"check",return_value=("ready",self.ticket)):
            self.ota.tick(session);self.settle()
        self.assertEqual(self.ota.ticket,self.ticket)
    def test_wifi_transition_and_quarter_hour_schedule(self):
        with patch.object(remote_update,"check",return_value=("current",None)) as check:
            self.ota.tick();self.settle();check.assert_not_called()
            self.clock.advance(22);self.net.online=True
            self.ota.tick();self.settle();self.assertEqual(check.call_count,1)
            self.clock.advance(899);self.ota.tick();self.settle();self.assertEqual(check.call_count,1)
            self.clock.advance(1);self.ota.tick();self.settle();self.assertEqual(check.call_count,2)
            self.net.online=False;self.ota.tick()
            self.net.online=True;self.ota.tick();self.settle();self.assertEqual(check.call_count,3)
    def test_error_retries_after_one_minute_and_probation_holds(self):
        self.net.online=True;self.ota.pending_path.touch()
        with patch.object(remote_update,"check",side_effect=[calc_ota.TransferError("failed"),("current",None)]) as check:
            self.ota.tick();check.assert_not_called()
            self.ota.pending_path.unlink();self.ota.tick();self.settle();self.assertEqual(check.call_count,1)
            self.clock.advance(59);self.ota.tick();self.settle();self.assertEqual(check.call_count,1)
            self.clock.advance(1);self.ota.tick();self.settle();self.assertEqual(check.call_count,2)
    def test_old_slot_and_active_chat_not_interrupted(self):
        old=Client(0x405);self.stage(old)
        with patch.object(remote_update,"apply") as apply:
            self.ota.tick(old);self.assertFalse(old.frames)
            current=Client();current.active=(9,threading.Event());self.ota.tick(current)
            self.assertFalse(current.frames);apply.assert_not_called()
            current.active=None;current.image=b"attached";self.ota.tick(current)
            self.assertFalse(current.frames)
            current.image=None;current.live=object();self.ota.tick(current);self.assertFalse(current.frames)
            current.live=None;self.net.safe=False;self.ota.tick(current);self.assertFalse(current.frames)
            self.net.safe=True;self.ota.tick(current)
            kind,challenge=current.frames[-1];self.assertEqual(kind,p.RESTART_QUERY);self.assertEqual(challenge[0],1)
            self.ota.acknowledge(current,b"wrong");apply.assert_not_called()
            self.ota.acknowledge(Client(),challenge);apply.assert_not_called()
            self.ota.acknowledge(current,challenge)
            apply.assert_called_once_with(self.ticket);self.assertTrue(self.ota.restarting)
            self.assertGreater(current.restart_until,self.clock())
            self.ota.acknowledge(current,challenge);apply.assert_called_once()
    def test_stale_nonce_and_ticket_renew_only_after_idle(self):
        client=Client();self.stage(client)
        with patch.object(remote_update,"apply") as apply,patch.object(remote_update,"check",return_value=("ready",self.ticket)) as check:
            self.ota.tick(client);first=client.frames[-1][1]
            self.clock.advance(a.CHALLENGE_LIFE);self.ota.acknowledge(client,first);apply.assert_not_called()
            self.clock.advance(a.TICKET_LIFE);self.ota.tick(client)
            self.assertTrue(self.ota.wait_idle);self.assertIsNone(self.ota.ticket)
            renewal=client.frames[-1][1];self.assertEqual(renewal[0],0)
            self.ota.acknowledge(client,first);self.assertTrue(self.ota.wait_idle)
            self.ota.acknowledge(client,renewal)
            self.ota.tick(client);self.settle();self.assertEqual(check.call_count,1)
            self.clock.advance(a.QUERY_INTERVAL);self.ota.tick(client)
            final=client.frames[-1][1];self.assertEqual(final[0],1)
            self.ota.acknowledge(client,final);apply.assert_called_once_with(self.ticket)
    def test_disconnected_delay_and_recent_transfer(self):
        self.stage()
        with patch.object(remote_update,"apply") as apply:
            self.clock.advance(a.DISCONNECTED_IDLE-1);self.ota.tick();apply.assert_not_called()
            calc_ota.atomic_json(self.ota.journal_path,{"attempt":{"state":"transferring","time":time.time()}})
            self.clock.advance(1);self.ota.tick();apply.assert_not_called()
            self.ota.journal_path.unlink();self.ota.tick();apply.assert_called_once_with(self.ticket)
    def test_manual_lease_invalidates_auto_ticket_and_never_overlaps(self):
        client=Client();self.stage(client);self.ota.tick(client)
        nonce=client.frames[-1][1]
        with patch.object(remote_update,"apply") as apply:
            with self.ota.manual(threading.Event(),lambda:None):
                self.assertIsNone(self.ota.ticket)
                self.ota.acknowledge(client,nonce);apply.assert_not_called()
                self.ota.tick(client)
            self.assertEqual(self.ota.next_check,self.clock()+a.RETRY)
            self.ota.acknowledge(client,nonce);apply.assert_not_called()
        # A slow background bridge check cannot overlap the manual request.
        entered=threading.Event();release=threading.Event();manual_entered=threading.Event()
        def slow(*_):entered.set();release.wait(2);return "current",None
        def manual():
            with self.ota.manual(threading.Event(),lambda:None):manual_entered.set()
        self.clock.advance(a.RETRY)
        with patch.object(remote_update,"check",side_effect=slow):
            self.ota.tick(client);self.assertTrue(entered.wait(1))
            thread=threading.Thread(target=manual);thread.start()
            self.assertFalse(manual_entered.wait(.1))
            release.set();thread.join(2);self.assertTrue(manual_entered.is_set())
    def test_apply_write_failure_retries_not_stuck(self):
        self.stage()
        self.clock.advance(a.DISCONNECTED_IDLE)
        with patch.object(remote_update,"apply",side_effect=OSError):
            self.ota.tick()
        self.assertFalse(self.ota.restarting);self.assertIsNone(self.ota.ticket)
        self.assertEqual(self.ota.next_check,self.clock()+a.RETRY)
    def test_expired_ticket_busy_still_checks_every_15_minutes(self):
        client=Client();client.active=(1,threading.Event());self.stage(client)
        with patch.object(remote_update,"check",return_value=("ready",self.ticket)) as check:
            self.clock.advance(a.TICKET_LIFE);self.ota.tick(client);self.settle()
            self.assertTrue(self.ota.wait_idle);check.assert_not_called()
            self.clock.advance(a.INTERVAL-a.TICKET_LIFE)
            self.ota.tick(client);self.settle()
            check.assert_called_once();self.assertEqual(self.ota.ticket,self.ticket)
    def test_disconnected_worker_must_finish_before_activation(self):
        client=Client();done=threading.Event()
        client.worker=threading.Thread(target=lambda:done.wait(2));client.worker.start()
        self.ota.retire(client);self.stage()
        try:
            with patch.object(remote_update,"apply") as apply:
                self.clock.advance(a.DISCONNECTED_IDLE);self.ota.tick();apply.assert_not_called()
                done.set();client.worker.join(1);self.ota.tick();apply.assert_called_once_with(self.ticket)
        finally:
            done.set();client.worker.join(1)
    def test_restart_deadline_recovers_if_bootstrap_never_stops(self):
        self.stage();self.clock.advance(a.DISCONNECTED_IDLE)
        with patch.object(remote_update,"apply"):
            self.ota.tick()
        self.assertTrue(self.ota.restarting)
        self.clock.advance(a.RESTART_DEADLINE+1);self.ota.tick()
        self.assertFalse(self.ota.restarting)
        self.assertEqual(self.ota.next_check,self.clock()+a.RETRY)
    def test_existing_bootstrap_bridge_interoperability(self):
        root=Path(self.tmp.name);old=root/"old";old.mkdir()
        new=root/"new";new.mkdir()
        (old/"VERSION").write_text("0.4.6");(new/"VERSION").write_text("0.4.7")
        cfg=root/"ota.json";cfg.write_text('{"repo":"owner/project"}')
        key=root/"ota-public.pem";key.touch()
        bridge=manual_ota.ManualOTA(old,root/"bridge")
        done=threading.Event();applied=[]
        def poll():
            while not done.is_set():
                staged=bridge.poll()
                if staged:
                    applied.append(staged);done.set()
                else:done.wait(.01)
        client=Client();self.net.online=True
        from unittest.mock import patch
        try:
            with patch.dict("os.environ",{"PI84_OTA_BRIDGE":str(bridge.directory)}), \
                 patch.object(ota,"CONFIG",cfg),patch.object(ota,"PUBLIC",key), \
                 patch.object(ota,"load_trust",return_value=("owner/project",b"mock-only")), \
                 patch.object(ota,"wifi_available",return_value=True),patch.object(ota,"stage",return_value=new):
                worker=threading.Thread(target=poll);worker.start()
                try:
                    self.ota.tick(client);self.settle();self.assertIsNotNone(self.ota.ticket)
                    self.ota.tick(client);nonce=client.frames[-1][1]
                    self.assertEqual(applied,[])
                    self.ota.acknowledge(client,nonce)
                    self.assertTrue(done.wait(2));self.assertEqual(applied,[new])
                finally:
                    done.set();worker.join(2)
        finally:
            done.set()
    def test_network_available_even_when_provider_offline(self):
        network=Network(self.cfg)
        network.station_online.set();network.set("OFFLINE","Missing API key")
        self.assertTrue(network.ota_available());self.assertTrue(network.ota_restart_safe())
        network.dashboard=object();self.assertFalse(network.ota_restart_safe())
        network.dashboard=None;network.request_setup()
        self.assertFalse(network.ota_available())


class SerialReservationTests(unittest.TestCase):
    def test_real_pty_challenge_ack_and_manual_probe_stays_local(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link:
            net=Net()
            manager=a.AutomaticOTA(link.session.cfg,net,link.stop,enabled=True)
            link.session.automatic=manager
            with patch.object(remote_update,"check",return_value=("ready",(Path(d),"token"))) as check,patch.object(remote_update,"apply") as apply:
                # Old slot may be served normally but cannot grant an auto restart.
                link.send(p.UPDATE_REPORT,0,calc_ota.REPORT.pack(0,0x405,0,0,0))
                link.receive(p.UPDATE_REPORT_OK,0)
                net.online=True
                deadline=time.monotonic()+2
                while manager.ticket is None and time.monotonic()<deadline:time.sleep(.02)
                self.assertIsNotNone(manager.ticket);check.assert_called_once()
                with self.assertRaises(AssertionError):link.receive(p.RESTART_QUERY,0,.1)
                link.send(p.UPDATE_REPORT,0,calc_ota.REPORT.pack(0,a.MIN_IDLE_VERSION,0,0,0))
                link.receive(p.UPDATE_REPORT_OK,0)
                raw=link.receive(p.RESTART_QUERY,0).payload
                self.assertEqual(len(raw),5);self.assertEqual(raw[0],1)
                apply.assert_not_called()
                link.send(p.RESTART_IDLE,0,b"bad")
                time.sleep(.05);apply.assert_not_called()
                link.send(p.RESTART_IDLE,0,raw)
                deadline=time.monotonic()+2
                while not apply.called and time.monotonic()<deadline:time.sleep(.02)
                apply.assert_called_once_with((Path(d),"token"))
                link.send(p.CHAT,11,b"new chat")
                self.assertIn(b"restarting",link.receive(p.ERROR,11).payload)
