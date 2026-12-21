"""Provider-specific profiles. Secrets are kept separate; no automatic provider fallback."""
import dataclasses
import ipaddress
import hashlib
import re
from urllib.parse import urlsplit
import requests
from . import groq, preferences

IDS = ("groq", "openai", "compatible")
LABELS = {"groq": "Groq", "openai": "OpenAI", "compatible": "Compatible server"}
FIXED = {"groq": groq.BASE, "openai": "https://api.openai.com/v1"}
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,119}\Z")

@dataclasses.dataclass(frozen=True)
class Profile:
    provider: str
    base: str
    model: str
    key: str = dataclasses.field(repr=False)
    vision: bool = False
    @property
    def label(self): return LABELS[self.provider]
    @property
    def usage_key(self):
        if self.provider=="groq":return self.model
        prefix=self.provider+(":"+hashlib.sha256(self.base.encode()).hexdigest()[:12] if self.provider=="compatible" else "")
        return prefix+":"+self.model

def endpoint(value):
    if not isinstance(value, str) or len(value)>240 or any(ord(c)<33 or c=="\\" for c in value):
        raise ValueError("Invalid API endpoint.")
    try:
        u=urlsplit(value)
        port=u.port
    except ValueError:
        raise ValueError("Invalid API endpoint.") from None
    if u.scheme not in ("http","https") or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Use an http(s) API base URL without credentials or query.")
    if u.scheme=="http":
        # Never send a key over plaintext. Restrict HTTP to literal private LAN
        # or loopback addresses; do not permit DNS tricks/redirects.
        try: ip=ipaddress.ip_address(u.hostname)
        except ValueError: raise ValueError("HTTP requires a literal local IP address.") from None
        if not (ip.is_loopback or (ip.version==4 and any(ip in ipaddress.ip_network(x) for x in
              ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))):
            raise ValueError("Public endpoints require HTTPS.")
    return value.rstrip("/")

def profile(cfg, selected=None):
    v=cfg.snapshot()
    provider=selected or v.get("provider","groq")
    if provider not in IDS: provider="groq"
    if provider=="groq":
        model=v["model"]; key=v["api_key"]
        vision=model==preferences.QWEN
        return Profile(provider,FIXED[provider], model,key,vision)
    raw=v.get("provider_profiles",{}).get(provider,{})
    base=FIXED[provider] if provider in FIXED else raw.get("base","")
    return Profile(provider,base,raw.get("model",""),raw.get("key",""),bool(raw.get("vision",False)))

def active_model(cfg):
    return profile(cfg).model

def save(cfg, provider, model, key="", base="", vision=False, *, clear_key=False):
    with cfg.lock:
        return _save(cfg,provider,model,key,base,vision,clear_key=clear_key)

def _save(cfg, provider, model, key="", base="", vision=False, *, clear_key=False):
    if provider not in IDS or not MODEL.fullmatch(model or ""):
        raise ValueError("Invalid provider or model ID.")
    if not isinstance(key,str) or len(key)>400 or not key.isascii() or any(c.isspace() for c in key):
        raise ValueError("Invalid API key.")
    old=profile(cfg,provider)
    base=FIXED[provider] if provider in FIXED else endpoint(base)
    # A changed destination may never inherit its old bearer credential.
    if not key and not clear_key and old.base==base:
        key=old.key
    if base.startswith("http:") and key:
        raise ValueError("Plain HTTP local servers must not use API keys.")
    if provider in FIXED and not key:
        raise ValueError("This provider requires an API key.")
    if provider=="groq":
        if not key.startswith("gsk_"): raise ValueError("Invalid Groq API key.")
        cfg.update(provider=provider,model=model,api_key=key)
    else:
        profiles=dict(cfg.snapshot().get("provider_profiles",{}))
        profiles[provider]=dict(base=base,model=model,key=key,vision=bool(vision))
        cfg.update(provider=provider,provider_profiles=profiles)

def choose(cfg, provider, model=None):
    p=profile(cfg, provider)
    if provider not in IDS or not p.model or not p.base: raise ValueError("Configure this provider in the dashboard first.")
    if provider=="groq" and model:
        if model not in preferences.MODELS: raise ValueError("Invalid built-in model.")
        cfg.update(provider=provider,model=model)
    else: cfg.update(provider=provider)

def headers(p):
    return {"Authorization":"Bearer "+p.key} if p.key else {}

def models(p, timeout=7):
    if not p.base: raise ValueError("Configure an API endpoint first.")
    try:
        with requests.get(p.base+"/models",headers=headers(p),timeout=timeout,allow_redirects=False) as res:
            if res.status_code in (401,403): raise groq.APIError("Provider credentials rejected.")
            if res.status_code!=200: raise groq.APIError("Provider model list unavailable.")
            return sorted({x["id"] for x in res.json().get("data",[]) if isinstance(x,dict) and MODEL.fullmatch(x.get("id",""))})[:200]
    except (requests.RequestException,ValueError,TypeError,AttributeError):
        raise groq.APIError("Provider model list unavailable.") from None

def verify(cfg):
    p=profile(cfg)
    if p.provider=="groq": return groq.verify(p.key,p.model)
    if not p.base or not p.model or (p.provider=="openai" and not p.key): return "key"
    try: return "ready" if p.model in models(p) else "model"
    except groq.APIError as e:
        return "key" if "credentials" in str(e) else "offline"

def stream(p, history, prompt, image, cancel, settings=None, usage=None):
    if image is not None and not p.vision:
        raise groq.APIError("Selected model is text only. Configure a vision model first.")
    if p.provider=="groq":
        if settings is None:return groq.stream(p.key,p.model,history,prompt,image,cancel)
        return groq.stream(p.key,p.model,history,prompt,image,cancel,settings=settings,usage=usage)
    return groq.stream(p.key,p.model,history,prompt,image,cancel,settings,usage,
                       base=p.base,label=p.label,compatible=True)

def preference_state(cfg):
    p=profile(cfg)
    label=(p.label+" / "+p.model)[:94]
    return bytes([int(p.vision)])+groq.ascii_text(label).encode("ascii")
