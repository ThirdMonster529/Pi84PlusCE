"""Low-overhead Raspberry Pi telemetry and physical-link-only power controls."""
import logging
import struct
import subprocess
import threading
from pathlib import Path

from . import __version__
from .release_format import version_number

LOG = logging.getLogger("pi84.system")
# runtime version u32, temperature tenths C i16, RAM total/available MiB
# u16, CPU percentage u8, uptime seconds u32. Unknown sentinel values.
WIRE = struct.Struct("<IhHHBI")
UNKNOWN_TEMP = -32768
UNKNOWN_CPU = 255
UNKNOWN_UPTIME = 0xffffffff


def _cpu(path):
    words = path.read_text().splitlines()[0].split()
    if words[0] != "cpu" or len(words) < 5:
        raise ValueError("Missing CPU counters")
    # guest fields are already included in user/nice, avoid double counting.
    values = [int(x) for x in words[1:9]]
    return sum(values), values[3] + (values[4] if len(values) > 4 else 0)


def snapshot(cancel, proc=Path("/proc"), thermal=Path("/sys/class/thermal/thermal_zone0/temp")):
    temp, total, available, cpu, uptime = UNKNOWN_TEMP, 0, 0, UNKNOWN_CPU, UNKNOWN_UPTIME
    try:
        value = int(thermal.read_text().strip()) // 100
        if -1000 <= value <= 2000:
            temp = value
    except (OSError, ValueError):
        pass
    try:
        rows = {}
        for line in (proc/"meminfo").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                rows[key] = int(value.split()[0])
        if rows["MemTotal"] > 0 and 0 <= rows["MemAvailable"] <= rows["MemTotal"]:
            total = min(65535, max(1, rows["MemTotal"]//1024))
            available = min(total, rows["MemAvailable"]//1024)
    except (OSError, ValueError, KeyError, IndexError):
        pass
    try:
        uptime = min(UNKNOWN_UPTIME-1, max(0, int(float((proc/"uptime").read_text().split()[0]))))
    except (OSError, ValueError, IndexError, OverflowError):
        pass
    try:
        a, idle_a = _cpu(proc/"stat")
        if cancel.wait(.20):
            return None
        b, idle_b = _cpu(proc/"stat")
        if b > a and 0 <= idle_b-idle_a <= b-a:
            cpu = round(100*(1-(idle_b-idle_a)/(b-a)))
    except (OSError, ValueError, IndexError):
        pass
    if cancel.is_set():
        return None
    return WIRE.pack(version_number(__version__), temp, total, available, cpu, uptime)


class PowerError(Exception):
    pass


# Single pending command per runtime; transient systemd unit name also avoids
# duplicate requests through a physical USB disconnect/reconnect.
_power_lock = threading.Lock()
_power_requested = False


def schedule_power(payload, state_dir, cancel):
    global _power_requested
    if payload not in (b"\x00", b"\x01"):
        raise PowerError("Invalid power action.")
    with _power_lock:
        if _power_requested:
            raise PowerError("A power action is already scheduled.")
        if (Path(state_dir)/"ota-pending.json").exists():
            raise PowerError("Update being verified. Wait before powering off.")
        if cancel.is_set():
            raise PowerError("Power action cancelled.")
        action = "reboot" if payload == b"\x00" else "poweroff"
        # Schedule through PID 1, not a shell or an abrupt power cut. Give
        # USB enough time to send DONE before systemd stops the Pi84 service.
        command = ["/usr/bin/systemd-run", "--quiet", "--on-active=4s",
                   "--unit=pi84-power-request", "/usr/bin/systemctl", "--no-block", action]
        try:
            result = subprocess.run(command, capture_output=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise PowerError("Could not schedule Pi power action.") from exc
        if result.returncode:
            raise PowerError("Could not schedule Pi power action.")
        _power_requested = True
        LOG.info("Requested orderly Pi %s via local calculator.", action)


def power_pending():
    with _power_lock:
        return _power_requested


def extended(wlan="wlan0"):
    """IPv4 of configured wireless interface, root disk usage and link signal."""
    import fcntl
    import os
    import socket
    ip=b"0.0.0.0"
    signal=255
    try:
        name=str(wlan).encode("ascii")
        if not 1<=len(name)<=15:raise ValueError("Interface")
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            info=fcntl.ioctl(sock.fileno(),0x8915,struct.pack("256s",name))
            ip=socket.inet_ntoa(info[20:24]).encode("ascii")
        for line in Path("/proc/net/wireless").read_text().splitlines():
            interface,_,values=line.partition(":")
            if interface.strip()==wlan:
                quality=float(values.split()[1])
                signal=max(0,min(100,round(quality*100/70)))
    except (OSError,ValueError,IndexError,UnicodeError):pass
    used=255
    try:
        disk=os.statvfs("/")
        if disk.f_blocks:used=round(100*(disk.f_blocks-disk.f_bfree)/disk.f_blocks)
    except OSError:pass
    return bytes((used,signal))+ip


def storage(path="/"):
    """Total and available filesystem capacity in GiB, no writes or tree walk."""
    import os
    try:
        s=os.statvfs(path)
        return s.f_blocks*s.f_frsize/2**30, s.f_bavail*s.f_frsize/2**30
    except OSError:
        return None
