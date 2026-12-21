import argparse
import logging
import os
import json
from pathlib import Path
import signal
import threading

from .config import Config
from .network import Network
from .service import usb_loop


def main():
    parser = argparse.ArgumentParser(description="Pi84 device service")
    parser.add_argument("--config", default="/var/lib/pi84/config.json")
    parser.add_argument("--self-test", action="store_true", help="Validate runtime and bundled calculator files without networking")
    parser.add_argument("--print-setup", action="store_true", help="Show local setup Wi-Fi credentials and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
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
        from .native_assets import LAUNCHER, CLIBS
        from .preferences import DEFAULT, WIRE, decode
        launcher = list(entries(base64.b64decode(LAUNCHER)))
        assert len(launcher)==1 and launcher[0][:2]==("PI84",6)
        assert {row[0] for row in entries(base64.b64decode(CLIBS))}==set(LIBS)
        assert decode(WIRE.pack(0,1,1024,1))==DEFAULT
        print("Pi84 runtime self-test OK:",__version__)
        return
    cfg = Config(args.config)
    if args.print_setup:
        print("Setup Wi-Fi:", cfg.get("setup_ssid"))
        print("Password:", cfg.get("setup_password"))
        print("Portal: http://10.42.0.1")
        return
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
