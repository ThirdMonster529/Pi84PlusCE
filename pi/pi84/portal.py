"""Local-only captive setup portal. No HTTPS interception or remote assets."""
import html
import http.server
import secrets
import threading
from urllib.parse import parse_qs, urlsplit

IP = "10.42.0.1"
CSS = """*{box-sizing:border-box}body{margin:0;background:#f3f5f9;color:#172033;
font:16px system-ui,sans-serif}main{max-width:440px;margin:26px auto;padding:24px;
background:white;border:1px solid #dfe5ee;border-radius:18px}h1{margin:0;font-size:27px}
h2{font-size:17px;margin:22px 0 12px}p{line-height:1.45;color:#4f5d73}
label{display:block;font-size:14px;font-weight:600;margin:14px 0 6px}input,button{
font:inherit;width:100%;padding:12px;border:1px solid #b7c2d5;border-radius:8px}
button{margin-top:22px;background:#245bd7;color:white;border:0;font-weight:650}
.note{background:#eef3ff;padding:12px;border-radius:8px;font-size:14px}
.error{background:#fff2e4;color:#78410a;padding:12px;border-radius:8px}
small{display:block;color:#66738a;margin-top:14px;line-height:1.4}hr{border:0;border-top:1px solid #e1e6ed;margin:20px 0}
@media(max-width:480px){main{margin:12px;padding:20px}}"""


def page(title, content):
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f"<body><main>{content}</main></body></html>").encode()


def render(config, networks, token, error=""):
    options = "".join(f"<option value='{html.escape(ssid, quote=True)}'></option>" for ssid in networks)
    model = html.escape(config.get("model"), quote=True)
    key_hint = "Leave blank to retain current provider" if config.get("api_key") or config.snapshot().get("provider","groq")!="groq" else "gsk_..."
    msg = f"<p class='error'>{html.escape(error)}</p>" if error else ""
    return page("Pi84 setup", f"""
<h1>Pi84</h1><p>Connect your calculator to AI.</p>{msg}
<form method="post" action="/configure" autocomplete="off">
<input type="hidden" name="token" value="{token}">
<h2>Wi-Fi</h2><label for="ssid">Network name (SSID)</label>
<input id="ssid" name="ssid" list="networks" maxlength="32" required placeholder="Select or type a network">
<datalist id="networks">{options}</datalist>
<label for="password">Wi-Fi password</label>
<input id="password" name="password" type="password" maxlength="64" placeholder="Leave blank for an open network" autocomplete="new-password">
<label><input type="checkbox" name="hidden" value="1" style="width:auto"> Hidden network</label>
<hr><h2>AI configuration</h2>
<label for="key">Groq API key</label>
<input id="key" name="key" type="password" maxlength="300" placeholder="{key_hint}" autocomplete="new-password">
<label for="model">Model ID</label><input id="model" name="model" list="models" value="{model}" maxlength="120" required>
<datalist id="models"><option value="openai/gpt-oss-120b"></option><option value="qwen/qwen3.8-27b"></option></datalist>
<p class="note">Get a key at console.groq.com/keys before joining this setup Wi-Fi. GPT-OSS is text-only. Select Qwen for image support. Leave the key blank to connect Wi-Fi only or retain the active provider. Configure keys and other providers in the calculator's local HTTPS dashboard.</p>
<button type="submit">Save &amp; connect</button>
<small>Your Wi-Fi will disconnect briefly while Pi84 connects. If setup fails, rejoin the Pi84 hotspot and try again. Credentials stay on this device.</small>
</form>""")


def validate(fields, config):
    val = lambda name: fields.get(name, [""])[0]
    ssid, password, key, model = val("ssid"), val("password"), val("key").strip(), val("model").strip()
    def safe(s):
        return all(ord(c) >= 32 and c != "\x7f" for c in s)
    if not ssid or len(ssid.encode("utf-8")) > 32 or not safe(ssid):
        raise ValueError("Enter a valid Wi-Fi network name (1–32 UTF-8 bytes).")
    if password and (not safe(password) or not (8 <= len(password.encode("utf-8")) <= 63
                   or len(password) == 64 and all(c in "0123456789abcdefABCDEF" for c in password))):
        raise ValueError("Enter a WPA/WPA2 password of 8–63 bytes, or a 64-digit hexadecimal key.")
    if not key and (config.snapshot().get("provider","groq")!="groq" or not config.get("api_key")):
        return dict(ssid=ssid,password=password,key="",model=config.get("model"),hidden=val("hidden")=="1",keep_provider=True)
    key = key or config.get("api_key")
    if not key or len(key) > 300 or not key.startswith("gsk_") or not key.isascii() or any(c.isspace() for c in key):
        raise ValueError("Enter a valid Groq API key beginning with gsk_.")
    if not model or len(model) > 120 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/._-" for c in model):
        raise ValueError("Enter a valid Groq model ID.")
    return dict(ssid=ssid, password=password, key=key, model=model, hidden=val("hidden") == "1")


class Portal:
    def __init__(self, config, networks, submit, error="", address=IP, port=80):
        token = secrets.token_urlsafe(24)
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass  # Never log credentials, addresses or browser paths.
            def send_content(self, content, code=200):
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(content)
            def do_GET(self):
                if urlsplit(self.path).path == "/":
                    self.send_content(render(config, networks, token, error))
                else:
                    self.send_response(302)
                    self.send_header("Location", f"http://{address}" + (f":{port}" if port != 80 else "") + "/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
            def do_POST(self):
                if self.path != "/configure":
                    self.send_error(404)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 4096 or not self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
                        raise ValueError("Invalid setup form.")
                    form = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True, max_num_fields=12)
                    if not secrets.compare_digest(form.get("token", [""])[0], token):
                        raise ValueError("Reload the setup page and try again.")
                    values = validate(form, config)
                except (ValueError, UnicodeError):
                    self.send_content(render(config, networks, token, "Invalid or incomplete settings. Check the network, password, API key and model."), 400)
                    return
                # Reply before changing the network or shutting down the web server.
                self.send_content(page("Connecting", "<h1>Connecting…</h1><p>Pi84 is saving your settings and trying the selected network. You can close this window. If the connection fails, join the Pi84 hotspot again.</p>"))
                self.wfile.flush()
                submit(values)
        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True
            def get_request(self):
                sock, address = super().get_request()
                sock.settimeout(8)
                return sock, address
        self.server = Server((address, port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
