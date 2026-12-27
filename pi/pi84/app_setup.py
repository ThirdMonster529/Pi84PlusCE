"""Owner-only configuration values. Used by the HTTPS dashboard and local CLI.

No SDK operations can access this module or any saved credential.
"""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from . import sdk2

EMAIL_PROVIDERS = {
    "icloud": ("iCloud Mail", "imap.mail.me.com", "smtp.mail.me.com", 587),
    "gmail": ("Gmail (app password, if available)", "imap.gmail.com", "smtp.gmail.com", 465),
    "yahoo": ("Yahoo Mail", "imap.mail.yahoo.com", "smtp.mail.yahoo.com", 465),
    "other": ("Other (IMAP + SMTP)", "", "", 587),
}

def read(root, app):
    if app not in ("email", "home", "chess", "phone"):
        raise ValueError("Unknown app")
    try:
        result=json.loads(sdk2.read_private(Path(root)/("official-"+app+".json"),16000),object_pairs_hook=sdk2.unique)
        if not isinstance(result,dict):raise ValueError("Invalid saved setup")
        return result
    except FileNotFoundError:
        return {}

def save(root,app,values):
    root=Path(root)
    if app not in ("email","home","chess","phone"):raise ValueError("Unknown app")
    with sdk2.storage_lock(root):
        old=read(root,app)
        if app=="email":
            provider=values.get("provider","other")
            if provider not in EMAIL_PROVIDERS:raise ValueError("Choose an email provider")
            _,ih,sh,port=EMAIL_PROVIDERS[provider]
            host=ih or values.get("host","").strip()
            smtp=sh or values.get("smtp","").strip()
            username=values.get("username","").strip()
            password=values.get("password","") or (old.get("password","") if old.get("username")==username and old.get("host")==host and (not old.get("smtp") or old.get("smtp")==smtp) else "")
            if not all(re.fullmatch(r"[A-Za-z0-9.-]{1,253}",h) and "." in h for h in (host,smtp)):raise ValueError("Enter valid IMAP and SMTP hostnames")
            if not re.fullmatch(r"[^\s<>@]{1,128}@[^\s<>@]{1,128}",username):raise ValueError("Enter your full email address")
            if not 1<=len(password)<=512 or any(ord(c)<32 for c in password):raise ValueError("Enter your provider's app-specific password")
            if provider=="other":
                try:port=int(values.get("port",587))
                except (ValueError,TypeError):raise ValueError("SMTP port must be 465 or 587") from None
                if port not in (465,587):raise ValueError("SMTP port must be 465 or 587")
            value={"provider":provider,"host":host.lower(),"smtp":smtp.lower(),"port":port,"username":username,"password":password}
        elif app=="home":
            origin=values.get("url","").strip().rstrip("/")
            u=urlsplit(origin)
            if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path:raise ValueError("Enter the trusted HTTPS Home Assistant origin")
            token=values.get("token","") or (old.get("token","") if old.get("url")==origin else "")
            entities=values.get("entities","")
            if isinstance(entities,str):entities=[x.strip() for x in entities.split(",") if x.strip()]
            if not isinstance(entities,list) or not 1<=len(entities)<=20 or any(not re.fullmatch(r"(?:switch|light)\.[a-z0-9_]+",x) for x in entities):raise ValueError("Enter up to 20 switch/light entity IDs")
            if not token or len(token)>4096 or any(ord(c)<33 for c in token):raise ValueError("Enter Home Assistant access token")
            value={"url":origin,"token":token,"entities":list(dict.fromkeys(entities))}
        elif app=="chess":
            token=values.get("token","") or old.get("token","")
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,256}",token):raise ValueError("Enter a Lichess personal access token")
            value={"token":token}
        else:
            address=values.get("address","").upper()
            from .phone_format import MAC
            if not MAC.fullmatch(address):raise ValueError("Select a paired Bluetooth device")
            value={"address":address}
        raw=json.dumps(value,separators=(",",":")).encode()
        sdk2.atomic(root/("official-"+app+".json"),raw)

def forget(root,app):
    if app not in ("email","home","chess","phone"):raise ValueError("Unknown app")
    with sdk2.storage_lock(root):
        (Path(root)/("official-"+app+".json")).unlink(missing_ok=True)
        sdk2.sync_dir(Path(root))

# Trusted, static instructions reused in calculator-native menu and dashboard.
GUIDES = {
 "messages": ("Messages", "Pair your iPhone in Settings / Wi-Fi & Internet / Bluetooth (pair with bluetoothctl over SSH if needed). Enable Show Notifications and Retry as SMS Text Message on the phone. Select the paired phone. Recent inbox reads visible messages; New message asks for number and text, then confirm. Check the phone if delivery is unknown. RCS is untested."),
 "contacts": ("Contacts", "Pair the phone and select it in Bluetooth settings. On iPhone enable Sync Contacts for the Pi. Open Contacts, browse pages, choose an entry to view its numbers. Phone access depends on PBAP permissions."),
 "email": ("Email", "Open Settings / Advanced / Local dashboard. On your phone or PC on the same Wi-Fi, open its HTTPS address, verify the fingerprint, enter the temporary PIN, then Official apps / Email. Choose iCloud, Gmail, Yahoo or Other. Use an app-specific password if your provider supports one; never paste your regular password into AI. Outlook OAuth is not supported yet. Save, then reopen Email. Read messages, compose and reply in the app."),
 "weather": ("Weather", "Open the app, select Search city and type a city. Internet required. Use a specific city name. Forecasts use Open-Meteo; check weather independently for safety-critical decisions."),
 "chess": ("Online Chess", "Create a Lichess personal access token with board:play access. Enter it in the local HTTPS dashboard under Official apps. Start a compatible game on Lichess, select Ongoing games and open a game. Enter a UCI move and confirm; Lichess checks legality. No engine assistance in online games."),
 "home": ("Smart Home", "On your Home Assistant server create a long-lived access token. In the local HTTPS dashboard, enter its trusted HTTPS origin, token and up to 20 explicitly allowed switch/light entity IDs. Refresh devices, select an entity ID and confirm on/off. Only explicitly permitted devices can be controlled."),
 "music": ("Music Remote", "Pair and select your phone in Bluetooth settings. Start Spotify or another media app on the phone. Open Music Remote, then Refresh or Connect media. Controls use AVRCP only; support and audio routing depend on the phone. No Spotify account or subscription is needed by Pi84. Get cover art optionally sends album and artist to MusicBrainz and Cover Art Archive through Wi-Fi. Art is approximate and held only for this session. If media control is unavailable, continue playback on the phone."),
 "bluetooth": ("Bluetooth", "Pair from the phone and the Pi using bluetoothctl over SSH. On iPhone enable Show Notifications and Sync Contacts. Open Bluetooth / Paired phones, select your phone by name; retry if it disconnects. Phone calls, audio and photo messaging are not supported."),
}
