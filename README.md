# Pi84 — v0.2.1 OTA hardware-test release

A native messaging-style TI-84 Plus CE application and a headless Raspberry Pi Zero W backend. This is a fresh implementation, not a fork of calcGPT. The prebuilt calculator binary was compiled with CE C/C++ Toolchain v15.0.

## 1. What is in the package?

| Location | Contents |
|---|---|
| `release/PI84.8xp` | Fixed A/B calculator launcher |
| `release/P84A.8xp` | Initial chat application (slot A) |
| `release/P84B.8xp` | Alternate slot build for OTA (do not transfer for initial setup) |
| `release/pi84-runtime.tar.gz` | Unsigned runtime bundle for GitHub releases |
| `OTA.md` | Signed OTA publishing, provisioning and recovery guide |
| `release/clibs.8xg` | Official matching CE C libraries (v15.0) |
| `calculator/src/` | Native C UI, pixel-width word wrapping, USB protocol |
| `calculator/makefile` | CE toolchain build |
| `pi/pi84/` | Python USB, Groq, camera, Wi-Fi and setup service |
| `pi/install.sh` | Raspberry Pi installer |
| `pi/doctor.sh` | Diagnostic script for OS, Wi-Fi, serial, camera and logs |
| `tests/` | Host-side tests and simulated serial integration |
| `docs/` | Wire protocol, test results, upstream licenses |

**Hardware-test release:** the launcher and both program slots compile and the 21 host tests pass; no real TI-84 Plus CE, Pi Zero W, or camera was attached to the development environment. Follow the staged hardware checks below. Back up calculator variables before testing any new native program.

## 2. Raspberry Pi installation (first)

Use **Raspberry Pi OS Lite (32-bit)**, ideally Bookworm for the first test. Trixie Lite is also the intended target, but both need physical verification. The original Zero W is ARMv6 and cannot run the 64-bit images. Raspberry Pi Imager may list Bookworm under legacy images.

1. Flash the SD card. Set a username/password, hostname (e.g. `pi84`), locale, correct Wi-Fi country and enable SSH in Raspberry Pi Imager. Temporarily configure Wi-Fi so the Pi has Internet access to install packages. Boot and SSH to the Pi.
2. Extract the Pi84 ZIP on your PC. Copy the **pi** directory over to the Pi. For example (PowerShell on Windows, after changing into the extracted Pi84 folder):

   ```powershell
   scp -r pi YOUR_PI_USER@pi84.local:~/pi84-install
   ssh YOUR_PI_USER@pi84.local
   ```

   Replace the username and hostname with the ones you actually configured. The original Pi Zero W requires 2.4 GHz Wi-Fi; ensure your router or phone hotspot supports it.
3. Run:

   ```bash
   cd ~/pi84-install
   sudo bash install.sh
   ```

   This installs distro Python packages (no heavyweight OpenAI SDK), NetworkManager, dnsmasq-base and camera tools if available. It copies the backend to `/opt/pi84-runtime/0.2.1`, installs the fixed bootstrap in `/opt/pi84-bootstrap`, creates the systemd service and enables it for future boots. On a fresh installation it prints the default setup SSID `Pi84PlusCE` and password `rasberryti`. Existing custom setup credentials are preserved. The installer does not start the new service automatically on the current boot so SSH remains connected until you choose.
4. Before starting it, verify the camera:

   ```bash
   rpicam-hello --list-cameras
   rpicam-still --nopreview --timeout 1000 --width 1920 --height 1080 -o /tmp/pi84-test.jpg
   ```

   On an installation using the old tool names, substitute `libcamera-hello` and `libcamera-still`. If no camera appears or capture fails, confirm the actual Arducam module model, OS compatibility, ribbon orientation and sensor overlay against Arducam's instructions. No vendor-specific overlay is automatically installed because the sensor is unknown.

5. Start the service:

   ```bash
   sudo systemctl start pi84
   ```

   SSH may disconnect when the Pi switches its Wi-Fi to setup mode. It starts automatically on future boots.

## 3. Calculator installation

1. Install TI Connect CE: https://education.ti.com/en/products/computer-software/ti-connect-ce-sw
2. Connect TI-84 Plus CE to the PC using a **data-capable** USB cable.
3. Send `release/clibs.8xg` to calculator archive and both `release/PI84.8xp` (fixed launcher) and `release/P84A.8xp` (initial chat application) to the calculator. You do not need to transfer P84B on the first installation. If TI Connect cannot transfer a group, use the matching individually packaged libraries from https://github.com/CE-Programming/libraries/releases/tag/v15.0.
4. Launch PI84 (not P84A) using an installed native-program launcher (for example a compatible Cesium setup), or the OS's native `Asm(` mechanism if available. On newer OS releases which block native programs, consult the launcher documentation for your exact version: https://yvantt.github.io/arTIfiCE/ and https://github.com/mateoconlechuga/cesium. This package does not modify the calculator OS or include any launcher.

Disconnect the PC cable. Use a **micro-USB OTG host adapter** on the Pi Zero W port labeled `USB` (not `PWR IN`) and a calculator-compatible mini-USB data cable. Power the Pi from its separate power input. Do not connect two USB hosts or attempt to power the Pi from an unverified calculator battery circuit.

When PI84 runs, it should expose a USB CDC ACM serial device; the Pi searches for USB VID/PID `16c0:05e1` and opens its `/dev/ttyACM*` device. The chat program's status starts at NO USB, changes to LINK, then displays the Pi's network state.

## 4. First-time Wi-Fi / Groq setup

Before connecting to the setup network, obtain a Groq API key at https://console.groq.com/keys. Do not paste it into this chat or share it publicly.

- Each time the Pi's backend starts, it gives NetworkManager about **30 seconds** to connect to saved networks. This timer starts when the backend starts, after any configured OTA startup check, not at electrical power-on. Wi-Fi scanning and starting the AP take additional time.
- If there is no Wi-Fi connection after that period, or no working key/model on a connected network, the Pi opens its WPA2 setup network: **SSID `Pi84PlusCE`, password `rasberryti`** on a fresh installation.
- The calculator automatically shows the SSID/password when it receives the setup status; or select MODE → Connection information. If needed, read the credentials on the Pi with `cd /opt/pi84-current && sudo python3 -m pi84 --print-setup`.
- Join the setup network on your phone/PC. Many devices will show the captive portal automatically. If yours does not, open **http://10.42.0.1** (HTTP, not HTTPS).
- Choose or enter your 2.4 GHz Wi-Fi SSID, password, API key (or leave it blank to retain the previously stored key), and model ID.
- The default is `qwen/qwen3.8-27b`, which Groq's currently documented model list supports for both text and images. Model availability and rate limits vary; check https://console.groq.com/docs/models and https://console.groq.com/docs/rate-limits if needed.
- Select **Save & connect**. The phone disconnects as the Pi uses its single Wi-Fi radio to join the chosen network. Successful networks are saved by NetworkManager. Invalid Wi-Fi credentials trigger a return to setup mode; invalid API keys/models reopen the setup portal after validation.
- Once the Pi can authenticate to Groq and the model is listed, the calculator shows READY.
- To enter setup even when connected, select MODE → Start Wi-Fi / API setup.

The portal supports open or WPA/WPA2 personal networks, hidden SSIDs, and manual entry. It does not implement WPA-Enterprise or upstream captive-portal sign-in. A WPA3-only or 5 GHz-only network may not be compatible with the original Zero W. Use an authorized personal/home network.

The setup hotspot is password-protected and the web server is bound to the setup IP only. The form uses a per-session anti-CSRF token and does not log credentials. It is HTTP over the WPA2-protected local link, **not HTTPS**. The default hotspot password is intentionally shared across all fresh Pi84 installations and is public; use initial setup only in a trusted environment. For private use, edit `setup_ssid` and `setup_password` in the root-only configuration file as shown in section 6, using a new unique password of 8–63 characters before submitting sensitive information. Multiple nearby units with the same default SSID may be difficult to distinguish. Keys are stored as plaintext in a root-only (0600) configuration file, and Wi-Fi credentials live in NetworkManager's saved profiles. The OS administrator can read them; nmcli may temporarily expose Wi-Fi arguments to other local users while connecting. This is not a hardware-backed secret vault.

Photos and prompts are sent over HTTPS to Groq. Do not photograph or upload private information without permission.

## 5. Chat controls

### Conversation

| Key | Action |
|---|---|
| LEFT / RIGHT | Highlight camera / message box |
| UP / DOWN | Scroll conversation (hold to repeat) |
| ENTER | Activate highlighted control |
| MODE | Settings |
| CLEAR | Stop a running request, discard an attached photo, or open the exit option |

### Message editor

The default mode uses the physical TI-84 alphabet labels in lowercase. Press ALPHA repeatedly to switch **abc → ABC → 123**. The 0 key inserts a space in letter modes. In numeric mode, the physical digits/operators work normally. The 2nd key toggles a symbols mode; DEL deletes the character before the cursor. LEFT/RIGHT move the insertion point, UP/DOWN go to the start/end, CLEAR cancels, ENTER sends.

Frequently used symbols in 2nd mode: MATH [, APPS ], PRGM {, VARS }, SIN >, RECIP <, COS =, TAN !, ^ ?, x² :, comma ;, LOG @, LN #, STO _, and arithmetic keys. The 0 key remains a space. Use numeric mode to enter numbers (including 0).

### Camera

1. Select the dedicated camera icon using LEFT and press ENTER.
2. The Pi captures a JPEG at 1920×1080 by default and sends a 160×120 paletted preview. Preview uses a letterbox to preserve aspect ratio.
3. Select Retake / Accept / Cancel using LEFT/RIGHT, ENTER.
4. Accept opens a text editor. Add a prompt or send immediately with ENTER when the field is empty.
5. The Pi sends the higher-resolution JPEG to Groq; the calculator only receives the small preview and text response.

The camera is currently a still-image workflow, not live video. No physical shutter sound/LED control is added. The preview is not retained as a chat thumbnail; the chat displays a [Photo] marker.

### Conversation memory

The calculator keeps the most recent **8 message bubbles** in RAM, up to 3,000 ASCII characters each, and each user prompt is up to 480 characters. A new conversation clears both calculator and Pi session history via MODE → New conversation. The Pi retains the latest six complete exchanges (12 text messages); photo bytes are only included in the original image request. Reopening the calculator program or restarting/reconnecting the Pi can reset server-side context. There is no persistent chat log.

## 6. Diagnostics and configuration

```bash
sudo systemctl status pi84 --no-pager
sudo journalctl -u pi84 -n 80 --no-pager
sudo journalctl -u pi84 -f
sudo systemctl restart pi84
sudo bash ~/pi84-install/doctor.sh
```

With the service stopped, advanced settings can be edited at `/var/lib/pi84/config.json`. Do not publish this file; it contains the API key and the setup passphrase.

```bash
sudo systemctl stop pi84
sudoedit /var/lib/pi84/config.json
sudo systemctl start pi84
```

| Field | Default / purpose |
|---|---|
| camera_width, camera_height | 1920, 1080 — configure actual supported sensor mode |
| camera_utility | empty = auto-detect rpicam-still/libcamera-still |
| camera_index | 0 |
| serial_port | empty = USB VID/PID auto-detect; set `/dev/ttyACM0` only for diagnostics if auto-detection fails |
| setup_after | 30 seconds |
| setup_ssid | Pi84PlusCE (fresh install) |
| setup_password | rasberryti (fresh install; change for private use) |
| wlan | wlan0 |
| model | qwen/qwen3.8-27b |

If your Arducam supports 4K, you can test 3840×2160 after the default works. The Pi Zero W has 512 MB RAM; 4K capture/encoding is heavier, and large JPEGs are resized/compressed for upload. Check camera stability and memory before increasing resolution.

If the calculator never changes from NO USB, check OTG orientation and data cable; check whether opening PI84 creates a serial device on the Pi. If LINK appears but no READY/OFFLINE status, check the Pi log, `ls /dev/ttyACM*` and serial autodetection. If the camera fails but text chat operates, focus on camera driver/OS support.

If the setup hotspot appears but the portal doesn't open, manually enter http://10.42.0.1. If neither works, check logs from the Pi's local console or power-cycle with a known saved network. If a local dnsmasq service already binds DHCP/DNS on wlan0/port 53, resolve that conflict rather than running two servers.

Uninstall the service (keeps settings and saved Wi-Fi profiles):

```bash
sudo systemctl disable --now pi84
sudo rm /etc/systemd/system/pi84.service /etc/udev/rules.d/90-pi84.rules
sudo systemctl daemon-reload
sudo rm -rf /opt/pi84-bootstrap /opt/pi84-runtime
sudo rm -f /opt/pi84-current
```

Only remove `/var/lib/pi84` if you explicitly want to erase the stored API key and configuration. NetworkManager profiles named `pi84-wifi-...` remain available for reconnection.

## 7. Over-the-air updates

See **OTA.md**. OTA is disabled until you configure a public GitHub release repository and pin your Ed25519 public signing key. From then on, the stable Pi bootstrap verifies signed releases on startup, stages new versions, and retains earlier releases. Calculator updates write only the inactive program slot, validate the payload, and let the fixed launcher select the newest valid slot. The launchers themselves and OS/library updates are manual. Start by testing basic hardware operation before enabling automatic updates.

## 8. Rebuilding / developing

Download CEdev v15.0 from https://github.com/CE-Programming/toolchain/releases/tag/v15.0. On Windows open the toolchain shell or add its bin directory to PATH. On Linux add CEdev/bin to PATH. Keep the project path free of spaces if your make setup requires it.

```sh
python3 tools/build_release.py
```

The script generates the fixed launcher, both calculator slots, and the matching runtime archive in `release/`. Increment the version in `pi/pi84/__init__.py` before building a new OTA release. The matching C libraries are included, with license notices in docs.

To run the source/host tests on a Linux development computer:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install pyserial requests Pillow
PYTHONPATH=pi python -m unittest discover -s tests -v
```

The integration test uses a real Linux pseudo-terminal with pyserial, mocked Groq responses and camera JPEG/preview data. C protocol testing uses the host C compiler to cross-check binary compatibility with Python; calculator firmware compilation uses CEdev. No live API key required.

## 9. Initial testing checklist

Test in order: (1) native program opens and exits using its settings menu; (2) status changes to LINK when connected; (3) setup hotspot works and credentials persist across power cycles; (4) send a short chat and scroll a long response; (5) capture photo and accept/retake/cancel; (6) disconnect USB while a response streams and reconnect; (7) wrong Wi-Fi password or expired key returns to setup; (8) test power cycle and recovery; (9) measure actual boot time and memory. Use this for normal learning and experimentation, not in exams where outside assistance is prohibited.

## References

- CE C/C++ Toolchain v15.0: https://github.com/CE-Programming/toolchain/releases/tag/v15.0
- CE library pack: https://github.com/CE-Programming/libraries/releases/tag/v15.0
- CE serial driver API: https://ce-programming.github.io/toolchain/
- Raspberry Pi configuration and camera docs: https://www.raspberrypi.com/documentation/
- NetworkManager reference: https://networkmanager.dev/docs/api/latest/nmcli.html
- Groq vision docs: https://console.groq.com/docs/vision
