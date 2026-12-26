import argparse
import logging
import os
import json
from pathlib import Path
import signal
import threading

from .config import Config


def bootstrap_policy_present():
    try:
        # Fixed bootstrap is deliberately not part of the OTA runtime.
        return 'POLICY="2"' in Path("/opt/pi84-bootstrap/ota.py").read_text().splitlines()
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser(description="Pi84 device service")
    parser.add_argument("--config", default="/var/lib/pi84/config.json")
    parser.add_argument("--self-test", action="store_true", help="Validate runtime and bundled calculator files without networking")
    parser.add_argument("--print-setup", action="store_true", help="Show local setup Wi-Fi credentials and exit")
    parser.add_argument("--update-status", action="store_true", help="Show last calculator update and running version")
    parser.add_argument("--dev-install",type=Path,help="Approve a locally signed SDK 2 test package")
    parser.add_argument("--configure-app",choices=("email","home","chess"),help="Configure a first-party app locally")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.dev_install or args.configure_app:
        from . import app_admin
        from .power_storage import require_persistent
        if os.geteuid()!=0:parser.error("Run local app administration with sudo")
        require_persistent()
        # Never use a user-supplied configuration path to write privileged app state.
        if Path(args.config)!=Path("/var/lib/pi84/config.json"):parser.error("Use official Pi84 state directory")
        try:
            if args.dev_install:
                identity=app_admin.dev_install(Path(args.config).parent,args.dev_install)
                print("Installed in My Apps: "+identity if identity else "Cancelled")
            else:app_admin.configure(Path(args.config).parent,args.configure_app)
        except (ValueError,OSError,TypeError,KeyError) as e:parser.error(str(e))
        return
    if args.self_test:
        from . import __version__
        from .release_format import ti_payload,version_number
        root=Path(__file__).resolve().parents[1]
        assert (root/"VERSION").read_text().strip()==__version__
        version_number(__version__)
        for i,name in enumerate(("P84A.8xp","P84B.8xp")):
            ti_payload((root/"calculator"/name).read_bytes(),i)
        import base64
        from .native_usb import entries, LIBS
        from .native_assets import LAUNCHER, CLIBS, UPDATER
        from .preferences import DEFAULT, WIRE, decode
        launcher = list(entries(base64.b64decode(LAUNCHER)))
        assert len(launcher)==1 and launcher[0][:2]==("PI84",6)
        updater = list(entries(base64.b64decode(UPDATER)))
        assert len(updater)==1 and updater[0][:2]==("P84UPD",6)
        assert updater[0][2][2:4]==b"\xef\x7b"
        assert {row[0] for row in entries(base64.b64decode(CLIBS))}==set(LIBS)
        assert decode(WIRE.pack(0,1,1024,1))==DEFAULT
        print("Pi84 runtime self-test OK:",__version__)
        return
    if args.update_status:
        from .calc_ota import read_json
        from . import __version__
        folder=Path(args.config).parent
        state=read_json(folder/"calculator-ota.json", {})
        ota=read_json(folder/"ota.json", {})
        repo=ota.get("repo") if isinstance(ota,dict) else None
        from .power_storage import inspect
        print(json.dumps({"pi_version":__version__, "power_storage":inspect(),
                          "github_ota":{"configured":bool(repo and (folder/"ota-public.pem").is_file()),
                                        "repository":repo,
                                        "manual_bridge_installed":Path("/opt/pi84-bootstrap/manual_ota.py").is_file(),
                                        "hardened_bootstrap_installed":bootstrap_policy_present(),
                                        "automatic":read_json(folder/"automatic-ota.json",{})},
                          "calculator":state},indent=2))
        return
    # Older stable bootstraps may not yet include this guard. Never create
    # fresh ephemeral user state when mounted on an unprepared RAM overlay.
    from .power_storage import require_persistent
    require_persistent()
    cfg = Config(args.config)
    if args.print_setup:
        print("Setup Wi-Fi:", cfg.get("setup_ssid"))
        print("Password:", cfg.get("setup_password"))
        print("Portal: http://10.42.0.1")
        return
    from .network import Network
    from .service import usb_loop
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    net = Network(cfg)
    net.start()
    # Signal the stable launcher only after the main runtime initializes.
    health=os.environ.get("PI84_HEALTH_FILE")
    if health:
        from . import __version__
        target=Path(health)
        tmp=target.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pid":os.getpid(),"version":__version__}))
        os.replace(tmp,target)
    try:
        usb_loop(cfg, net, stop)
    finally:
        stop.set()
        net.stop()


if __name__ == "__main__":
    main()
