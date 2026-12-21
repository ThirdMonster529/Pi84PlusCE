"""NetworkManager station / WPA2 setup AP supervisor."""
import logging
import queue
import secrets
import subprocess
import threading
import time

from .groq import verify
from . import providers
from .portal import IP, Portal

LOG = logging.getLogger("pi84.network")
PROFILE = "pi84-setup-ap"


def nm(*args, timeout=12, check=True):
    result = subprocess.run(["nmcli", "--wait", str(max(1, timeout-1)), *args],
                            capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        # nmcli may echo sensitive arguments in error messages; do not expose them.
        raise RuntimeError("NetworkManager command failed.")
    return result


def split_nm(line):
    values, current, escaped = [], "", False
    for c in line:
        if escaped:
            current += c
            escaped = False
        elif c == "\\":
            escaped = True
        elif c == ":":
            values.append(current)
            current = ""
        else:
            current += c
    return values + [current]


class Network:
    def __init__(self, config):
        self.cfg = config
        self.wlan = config.get("wlan")
        self.lock = threading.Lock()
        self.state, self.detail = "BOOT", "Pi starting"
        self.stop_event, self.force = threading.Event(), threading.Event()
        self.recheck=threading.Event()
        self.station_online=threading.Event()
        self.submissions = queue.Queue(maxsize=1)
        self.portal = None
        self.dashboard = None
        self.saved_requests = queue.Queue(maxsize=1)
        self.dns = None
        self.setup_error = ""
        self.thread = threading.Thread(target=self.run, name="network", daemon=True)

    def start(self):
        self.thread.start()

    def set(self, state, detail=""):
        with self.lock:
            if (self.state, self.detail) != (state, detail):
                LOG.info("Network state: %s", state)
            self.state, self.detail = state, detail

    def status(self):
        with self.lock:
            if self.state == "SETUP":
                return "SETUP\n" + self.cfg.get("setup_ssid") + "\n" + self.cfg.get("setup_password")
            return self.state + "\n" + self.detail

    def ota_available(self):
        return (self.station_online.is_set() and not self.force.is_set()
                and self.saved_requests.empty() and not self.stop_event.is_set())

    def ota_restart_safe(self):
        with self.lock:
            return self.ota_available() and self.dashboard is None and self.portal is None

    def ready(self):
        with self.lock:
            return self.state == "READY"

    def settings_changed(self):
        self.recheck.set()

    def request_setup(self):
        self.station_online.clear()
        self.force.set()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=45)
        if self.thread.is_alive():
            LOG.warning("Network thread did not finish before shutdown.")

    def station(self):
        result = nm("-t", "-f", "GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS", "dev", "show",
                    self.wlan, timeout=5, check=False)
        values = {}
        for row in result.stdout.splitlines():
            fields = split_nm(row)
            if len(fields) >= 2:
                values[fields[0]] = ":".join(fields[1:])
        return (values.get("GENERAL.STATE", "").startswith("100") and
                values.get("GENERAL.CONNECTION") not in (None, "", "--", PROFILE) and
                any(k.startswith("IP4.ADDRESS") and v and v != "--" for k, v in values.items()))

    def scan(self):
        result = nm("-t", "-f", "SSID", "dev", "wifi", "list", "ifname", self.wlan,
                    "--rescan", "yes", timeout=8, check=False)
        return list(dict.fromkeys(split_nm(line)[0] for line in result.stdout.splitlines()
                                  if line and split_nm(line)[0] not in ("", self.cfg.get("setup_ssid"))))[:60]

    def wifi_info(self, scan=False):
        # nmcli escapes colons and backslashes; never expose passwords.
        result=nm("-t","-f","IN-USE,SSID,SIGNAL,SECURITY","dev","wifi","list","ifname",self.wlan,
                  "--rescan","yes" if scan else "no",timeout=8,check=False)
        seen={}
        for line in result.stdout.splitlines():
            fields=split_nm(line)
            if len(fields)!=4 or not fields[1]:continue
            active,ssid,signal,security=fields
            try: signal=max(0,min(100,int(signal)))
            except ValueError:signal=0
            if ssid not in seen or active=="*" or (not seen[ssid][0] and signal>seen[ssid][2]):
                seen[ssid]=(active=="*",ssid,signal,security)
        return sorted(seen.values(),key=lambda x:(not x[0],-x[2],x[1]))[:60]

    def saved_wifi(self):
        result=nm("-t","-f","UUID,TYPE,NAME","con","show",timeout=6,check=False)
        import uuid
        rows=[]
        for line in result.stdout.splitlines():
            fields=split_nm(line)
            if len(fields)!=3 or fields[1] not in ("wifi","802-11-wireless") or fields[2]==PROFILE:continue
            try:
                if str(uuid.UUID(fields[0]))!=fields[0]:continue
            except ValueError:continue
            rows.append((fields[0],fields[2]))
        return rows[:60]

    def request_saved(self, profile):
        if profile not in {r[0] for r in self.saved_wifi()}:
            raise ValueError("Saved Wi-Fi profile no longer exists.")
        if (self.cfg.path.parent/"ota-pending.json").exists():
            raise ValueError("Wait for OTA verification before switching networks.")
        try:self.saved_requests.put_nowait(profile)
        except queue.Full:raise ValueError("A network change is already queued.") from None

    def dashboard_address(self):
        # Bind only to the current station IPv4, never wildcard/AP.
        if not self.station():raise ValueError("Connect to regular Wi-Fi first.")
        result=nm("-t","-g","IP4.ADDRESS","dev","show",self.wlan,timeout=5,check=False)
        import ipaddress
        for line in result.stdout.splitlines():
            try:
                ip=ipaddress.IPv4Interface(line).ip
                if not ip.is_loopback and not ip.is_unspecified and str(ip)!=IP:return str(ip)
            except ValueError:pass
        raise ValueError("No station IPv4 address.")

    def open_dashboard(self):
        from .dashboard import Dashboard
        addr=self.dashboard_address()
        with self.lock:
            if self.state=="SETUP":raise ValueError("Exit setup first.")
            if self.dashboard and self.dashboard.address==addr and not self.dashboard.expired():
                return self.dashboard.info()
        self.close_dashboard()
        candidate=Dashboard(self.cfg,self,addr)
        with self.lock:self.dashboard=candidate
        return candidate.info()

    def close_dashboard(self):
        with self.lock:
            old,self.dashboard=self.dashboard,None
        if old:old.stop()

    def submit(self, form):
        try:
            self.submissions.put_nowait(form)
        except queue.Full:
            pass

    def start_ap(self):
        networks = self.scan()
        nm("con", "delete", PROFILE, check=False)
        nm("con", "add", "type", "wifi", "ifname", self.wlan, "con-name", PROFILE,
           "ssid", self.cfg.get("setup_ssid"), "connection.autoconnect", "no",
           "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg",
           "802-11-wireless-security.key-mgmt", "wpa-psk",
           "802-11-wireless-security.proto", "rsn",
           "802-11-wireless-security.pairwise", "ccmp",
           "802-11-wireless-security.group", "ccmp",
           "802-11-wireless-security.psk", self.cfg.get("setup_password"),
           "ipv4.method", "manual", "ipv4.addresses", IP + "/24",
           "ipv4.never-default", "yes", "ipv6.method", "disabled")
        nm("con", "up", PROFILE, timeout=18)
        # NetworkManager manages the AP. Dedicated dnsmasq only listens on AP IP.
        self.dns = subprocess.Popen([
            "dnsmasq", "--no-daemon", "--conf-file=/dev/null", "--no-resolv",
            "--no-hosts", "--bind-interfaces", "--interface=" + self.wlan,
            "--listen-address=" + IP, "--except-interface=lo", "--address=/#/" + IP,
            "--dhcp-range=10.42.0.20,10.42.0.100,255.255.255.0,1h",
            "--dhcp-option=3," + IP, "--dhcp-option=6," + IP,
            "--dhcp-leasefile=/run/pi84/dnsmasq.leases",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.35)
        if self.dns.poll() is not None:
            raise RuntimeError("Setup DNS/DHCP failed.")
        self.portal = Portal(self.cfg, networks, self.submit, self.setup_error)
        self.set("SETUP")

    def stop_ap(self):
        if self.portal:
            self.portal.stop()
            self.portal = None
        if self.dns:
            self.dns.terminate()
            try:
                self.dns.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.dns.kill()
                self.dns.wait()
            self.dns = None
        nm("con", "down", PROFILE, timeout=8, check=False)

    def join(self, form):
        # Create a new profile; do not destroy any previously saved network.
        profile = "pi84-wifi-" + secrets.token_hex(4)
        args = ["con", "add", "type", "wifi", "ifname", self.wlan, "con-name", profile,
                "ssid", form["ssid"], "connection.autoconnect", "no",
                "802-11-wireless.hidden", "yes" if form["hidden"] else "no"]
        if form["password"]:
            args += ["802-11-wireless-security.key-mgmt", "wpa-psk",
                     "802-11-wireless-security.psk", form["password"]]
        try:
            nm(*args)
            nm("con", "up", profile, timeout=26)
            if not self.station():
                raise RuntimeError("No IPv4 Wi-Fi connection.")
            nm("con", "modify", profile, "connection.autoconnect", "yes")
        except (RuntimeError, subprocess.SubprocessError, OSError):
            nm("con", "delete", profile, check=False)
            self.setup_error = "Could not join the network. Verify the password and use 2.4 GHz Wi-Fi."
            return False
        # Keep successfully joined profile. Persist key/model only after connecting.
        if not form.get("keep_provider"):self.cfg.update(api_key=form["key"], model=form["model"], provider="groq")
        return True

    def run(self):
        deadline = time.monotonic() + int(self.cfg.get("setup_after"))
        next_verify = 0
        want_setup = False
        try:
            while not self.stop_event.is_set():
                if self.recheck.is_set():
                    self.recheck.clear()
                    next_verify=0
                if self.force.is_set():
                    self.force.clear()
                    want_setup = True
                    self.setup_error = ""
                try:
                    if self.dashboard and self.dashboard.expired():self.close_dashboard()
                    if not want_setup:
                        try: selected=self.saved_requests.get_nowait()
                        except queue.Empty:selected=None
                        if selected:
                            self.station_online.clear()
                            self.close_dashboard()
                            self.set("BOOT","Switching saved Wi-Fi")
                            try:nm("con","up","uuid",selected,"ifname",self.wlan,timeout=26)
                            except (RuntimeError,OSError,subprocess.SubprocessError):LOG.warning("Saved Wi-Fi switch failed")
                            next_verify=0
                            deadline=time.monotonic()+int(self.cfg.get("setup_after"))
                    if want_setup:
                        self.station_online.clear()
                        self.close_dashboard()
                        if not self.portal:
                            self.set("BOOT", "Starting setup")
                            self.start_ap()
                        if self.dns.poll() is not None:
                            raise RuntimeError("Setup DNS service stopped.")
                        try:
                            form = self.submissions.get(timeout=0.5)
                        except queue.Empty:
                            continue
                        self.set("BOOT", "Joining Wi-Fi")
                        self.stop_ap()
                        if self.join(form):
                            want_setup = False
                            deadline = time.monotonic() + int(self.cfg.get("setup_after"))
                            next_verify = 0
                        continue
                    if self.station():
                        self.station_online.set()
                        deadline = time.monotonic() + int(self.cfg.get("setup_after"))
                        if time.monotonic() >= next_verify:
                            result = verify(self.cfg.get("api_key"), self.cfg.get("model")) if providers.profile(self.cfg).provider=="groq" else providers.verify(self.cfg)
                            next_verify = time.monotonic() + 60
                            if result == "ready":
                                self.set("READY", providers.profile(self.cfg).label+" ready")
                            elif result == "key":
                                # Wi-Fi works even without a provider. Keep station mode so
                                # the physical calculator can open the HTTPS dashboard.
                                self.set("OFFLINE","Configure API key in local dashboard")
                            elif result == "model":
                                self.set("OFFLINE","Model unavailable - select another")
                            else:
                                self.set("OFFLINE", "AI provider unavailable")
                                next_verify = time.monotonic() + 15
                        self.stop_event.wait(2)
                    else:
                        self.station_online.clear()
                        self.close_dashboard()
                        next_verify = 0
                        self.set("OFFLINE", "Searching Wi-Fi")
                        if time.monotonic() >= deadline:
                            want_setup = True
                        self.stop_event.wait(1)
                except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                    self.station_online.clear()
                    LOG.warning("Network operation failed (%s); retrying", type(exc).__name__)
                    self.set("OFFLINE", "Network retry")
                    if want_setup:
                        try:
                            self.stop_ap()
                        except Exception:
                            pass
                    self.stop_event.wait(5)
        finally:
            self.station_online.clear()
            self.close_dashboard()
            if self.portal or self.dns or want_setup:
                try:
                    self.stop_ap()
                except Exception:
                    pass
