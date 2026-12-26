"""Opt-in, time-limited HTTPS LAN dashboard. No third-party web assets."""
import hashlib
import html
import http.cookies
import http.server
import secrets
import ssl
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlencode
from . import __version__, providers, groq, system_info, appearance, community, app_setup
from .history import History, MAX_ID

CSS="""*{box-sizing:border-box}body{margin:0;background:#0b1420;color:#edf4fa;font:15px system-ui,sans-serif}header,main{max-width:1020px;margin:auto;padding:20px}header{display:flex;justify-content:space-between;gap:12px;align-items:center;border-bottom:1px solid #263b50}a{color:#8dded9;text-decoration:none}nav{display:flex;gap:7px;flex-wrap:wrap;margin-bottom:18px}nav a,button,.btn{padding:10px 14px;background:#1c3445;border:1px solid #39576b;border-radius:8px;color:#e5f9f8;font:inherit;display:inline-block}button{cursor:pointer}button.primary,.primary{background:#83dfce;color:#102a32;border:0;font-weight:700}h1{margin:0;font-size:26px}h2{font-size:19px;margin:0 0 14px}h3{font-size:16px}p{line-height:1.5}small,.muted{color:#9db0bf}section,article{background:#142331;border:1px solid #2b4050;border-radius:12px;padding:18px;margin:0 0 14px}label{display:block;margin:12px 0 5px;font-weight:600}input,textarea,select{width:100%;max-width:100%;padding:11px;border:1px solid #496275;background:#0b1722;color:#f1f5f8;border-radius:7px;font:inherit}input[type=checkbox]{width:auto}textarea{min-height:100px;resize:vertical}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.grid section{margin:0}.value{font-size:24px;font-weight:650;overflow-wrap:anywhere}.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.row>*{max-width:100%}.row input{flex:1;min-width:120px}.msg{white-space:pre-wrap;overflow-wrap:anywhere;max-width:88%;padding:12px;border-radius:10px;background:#1f3546;margin-bottom:12px}.user{margin-left:auto;background:#294943}.error{color:#ffc4af}.ok{color:#9be8c6}img{width:100%;max-height:420px;object-fit:contain;background:#09121b;border-radius:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere}form{margin:10px 0}button{margin-top:8px}@media(max-width:600px){header,main{padding:14px}nav a{padding:8px}.msg{max-width:100%}}"""
CSS+=".storagebar{display:flex;height:22px;border-radius:7px;overflow:hidden;background:#243647;margin:14px 0}.storagebar span{min-width:0}.swatch{display:inline-block;width:13px;height:13px;border-radius:3px;margin-right:8px}.setup-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px}.setup-grid section{margin:0}.appgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}.appgrid article{margin:0}.pixelicon{width:40px;height:40px;image-rendering:pixelated;display:inline-grid;grid-template-columns:repeat(8,5px);grid-template-rows:repeat(8,5px);margin-bottom:8px}.pixelicon b{display:block}.formnote{font-size:13px;color:#9db0bf}"
MAX_PIN_ATTEMPTS=5
TABS=(("","Overview"),("chats","Conversations"),("photos","Photos"),("favorites","Favorites"),("providers","AI providers"),("preferences","Preferences"),("appearance","Appearance"),("wifi","Wi-Fi"),("apps","Official apps"),("storage","Storage"),("help","Help"))
def esc(x):return html.escape(str(x),quote=True)
def url(path,**params):return "/"+path+("?" + urlencode(params) if params else "")
def button(label,cls=""):return f'<button class="{cls}" type="submit">{esc(label)}</button>'
def field(label,name,value="",typ="text",extra=""):
    return f'<label>{esc(label)}<input type="{typ}" name="{name}" value="{esc(value)}" {extra}></label>'
def check(label,name,checked=False):return f'<label><input type="checkbox" name="{name}" value="1" {"checked" if checked else ""}> {esc(label)}</label>'
def paging(path,page,more,**params):
    return '<div class="row">'+(f'<a class="btn" href="{esc(url(path,page=page-1,**params))}">Previous</a>' if page else "")+f'<small>Page {page+1}</small>'+(f'<a class="btn" href="{esc(url(path,page=page+1,**params))}">Next</a>' if more else "")+'</div>'
def layout(body,authenticated=False,csrf="",message=""):
    nav=''.join(f'<a href="/{name}">{label}</a>' for name,label in TABS) if authenticated else ""
    logout=f'<form method="post" action="/action"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="logout">{button("Sign out")}</form>' if authenticated else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Pi84 dashboard</title><style>{CSS}</style></head><body><header><div><h1>Pi84</h1><small>v{__version__} · Local dashboard</small></div>{logout}</header><main><nav>{nav}</nav>{f"<p class=ok>{esc(message)}</p>" if message else ""}{body}</main></body></html>').encode()
def form(csrf,action,body):
    return f'<form method="post" action="/action"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="{action}">{body}</form>'
def num(value,maximum=MAX_ID):
    try:n=int(value)
    except (TypeError,ValueError):raise ValueError("Invalid number.") from None
    if not 0<=n<=maximum:raise ValueError("Invalid number.")
    return n

class Dashboard:
    def __init__(self,cfg,network,address,port=8080,*,tls=True,lifetime=1800):
        self.cfg,self.network,self.address=cfg,network,address
        self.password=f"{secrets.randbelow(1_000_000):06d}"
        self.login_token=secrets.token_urlsafe(24)
        self.deadline=time.monotonic()+lifetime
        self.sessions={}
        self.lock=threading.RLock()
        self.failures=0
        self.store=History(cfg.path.parent/"conversations.sqlite3")
        self.temp=None
        self.tls=tls
        context=None
        self.fingerprint=""
        if tls:
            self.temp=tempfile.TemporaryDirectory(prefix="pi84-dashboard-")
            key=Path(self.temp.name)/"key.pem";cert=Path(self.temp.name)/"cert.pem"
            try:
                subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
                    "-nodes","-days","1","-subj","/CN=Pi84 local dashboard",
                    "-addext","subjectAltName=IP:"+address,"-keyout",str(key),"-out",str(cert)],
                    check=True,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.minimum_version=ssl.TLSVersion.TLSv1_2
                context.load_cert_chain(cert,key)
                self.fingerprint=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest().upper()
            except Exception:
                self.temp.cleanup();raise ValueError("Could not start local HTTPS dashboard.") from None
        owner=self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def send(self,raw,code=200,content="text/html; charset=utf-8",cookie=None):
                self.send_response(code)
                self.send_header("Content-Type",content)
                self.send_header("Content-Length",str(len(raw)))
                self.send_header("Cache-Control","no-store")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Referrer-Policy","same-origin")
                self.send_header("X-Frame-Options","DENY")
                self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
                if cookie is not None:self.send_header("Set-Cookie",cookie)
                self.end_headers()
                self.wfile.write(raw)
            def valid_host(self):
                return self.headers.get("Host","")==owner.host and not owner.expired()
            def session(self):
                try:
                    c=http.cookies.SimpleCookie(self.headers.get("Cookie",""))
                    token=c["p84"].value
                except (KeyError,http.cookies.CookieError):return None,None
                with owner.lock:return token,owner.sessions.get(token)
            def login_page(self,error=""):
                b='<section><h2>Sign in</h2><p>Enter the six-digit PIN shown in MODE → Local dashboard on the calculator.</p>'+form(owner.login_token,"login",field("Dashboard PIN","password",typ="password",extra='required autocomplete="off" inputmode="numeric" pattern="[0-9]{6}" minlength="6" maxlength="6"')+button("Sign in","primary"))+'</section>'
                self.send(layout(b,message=error),401 if error else 200)
            def do_GET(self):
                if not self.valid_host():self.send(b"Dashboard unavailable.",403,"text/plain");return
                _,csrf=self.session()
                if not csrf:self.login_page();return
                try:
                    parsed=urlsplit(self.path)
                    args={k:v[0] for k,v in parse_qs(parsed.query,max_num_fields=8).items()}
                    path=parsed.path.lstrip("/")
                    if path=="photo":
                        jpeg=owner.store.photo(num(args.get("chat")),num(args.get("id")))
                        if jpeg is None:self.send(b"Photo not found.",404,"text/plain")
                        else:self.send(jpeg,content="image/jpeg")
                        return
                    self.send(layout(owner.render(path,args,csrf),True,csrf))
                except (ValueError,KeyError,TypeError):
                    self.send(layout("<section>Invalid or unavailable page.</section>",True,csrf),400)
                except (OSError,RuntimeError):
                    self.send(layout("<section>Pi operation unavailable.</section>",True,csrf),503)
            def do_POST(self):
                # Privacy policies can suppress Origin or serialize it as null.
                # Still reject explicit foreign origins and cross-site browser
                # requests. All accepted POSTs require an unguessable CSRF token.
                origin=self.headers.get("Origin")
                site=self.headers.get("Sec-Fetch-Site")
                if (not self.valid_host() or self.path!="/action"
                        or origin not in (None,"null",owner.origin)
                        or site not in (None,"none","same-origin")):
                    self.send(b"Request rejected.",403,"text/plain");return
                try:
                    n=int(self.headers.get("Content-Length","0"))
                    if not 0<n<=8192 or not self.headers.get("Content-Type","").startswith("application/x-www-form-urlencoded"):
                        raise ValueError()
                    fields={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode(),keep_blank_values=True,max_num_fields=20).items()}
                except (ValueError,UnicodeError):
                    self.send(b"Invalid form.",400,"text/plain");return
                action=fields.get("action","")
                if action=="login":
                    with owner.lock:
                        # Invalid CSRF submissions cannot consume the PIN budget.
                        if not secrets.compare_digest(fields.get("csrf","").encode(),owner.login_token.encode()):
                            self.send(b"Request rejected. Reload the dashboard login page.",403,"text/plain");return
                        valid=(not owner.expired() and secrets.compare_digest(fields.get("password","").encode(),owner.password.encode()))
                        if not valid:
                            owner.failures+=1
                        else:
                            # Count failures cumulatively for this PIN lifetime.
                            token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
                            if len(owner.sessions)>=4:owner.sessions.pop(next(iter(owner.sessions)))
                            owner.sessions[token]=csrf
                    if not valid:self.login_page("Incorrect PIN, or too many attempts. Reopen dashboard on calculator.");return
                    self.send(layout(owner.render("",{},csrf),True,csrf),cookie=f"p84={token}; Path=/; HttpOnly; SameSite=Strict"+("; Secure" if owner.tls else ""));return
                token,csrf=self.session()
                if not csrf or not secrets.compare_digest(fields.get("csrf","").encode(),csrf.encode()):
                    self.send(b"Request rejected.",403,"text/plain");return
                if action=="logout":
                    with owner.lock:owner.sessions.pop(token,None)
                    self.send(layout("<section>Signed out. Reopen the page to sign in.</section>"),cookie="p84=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"+("; Secure" if owner.tls else ""));return
                try:
                    path,args,msg=owner.action(action,fields)
                    self.send(layout(owner.render(path,args,csrf),True,csrf,msg))
                except (ValueError,groq.APIError) as e:
                    self.send(layout(f'<section><p class="error">{esc(str(e))}</p><a href="/">Return to dashboard</a></section>',True,csrf),400)
                except (OSError,RuntimeError):
                    self.send(layout("<section>Operation failed. Check the Pi.</section>",True,csrf),503)
        class Server(http.server.ThreadingHTTPServer):
            daemon_threads=True
            allow_reuse_address=True
            slots=threading.BoundedSemaphore(4)
            def get_request(self):
                sock,addr=super().get_request();sock.settimeout(4)
                if context:
                    try:sock=context.wrap_socket(sock,server_side=True)
                    except Exception:sock.close();raise
                return sock,addr
            def process_request(self,request,client_address):
                if not self.slots.acquire(False):self.shutdown_request(request);return
                try:super().process_request(request,client_address)
                except Exception:self.slots.release();raise
            def handle_error(self,*args):pass  # Avoid leaking dashboard request details into logs.
            def process_request_thread(self,*args):
                try:super().process_request_thread(*args)
                finally:self.slots.release()
        try:self.server=Server((address,port),Handler)
        except OSError:
            if self.temp:self.temp.cleanup()
            raise ValueError("Dashboard port unavailable.") from None
        self.host=f"{address}:{self.server.server_port}"
        self.origin=("https://" if tls else "http://")+self.host
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def info(self):
        return (self.origin+"\nPIN: "+self.password+"\nExpires in "+str(max(0,int((self.deadline-time.monotonic())/60)))+" min.\nSelf-signed HTTPS. SHA256:\n"+self.fingerprint)
    def expired(self):return time.monotonic()>=self.deadline or self.failures>=MAX_PIN_ATTEMPTS
    def stop(self):
        self.deadline=0
        self.server.shutdown();self.server.server_close()
        self.thread.join(timeout=2)
        if self.temp:self.temp.cleanup()

    def action(self,action,f):
        if (self.cfg.path.parent/"ota-pending.json").exists():raise ValueError("Wait for update probation to finish.")
        if action=="app_setup":
            app=f.get("app","")
            if app not in ("email","home","chess"):raise ValueError("Unknown official app")
            app_setup.save(self.cfg.path.parent,app,f)
            return "apps",{},"Setup saved on this Pi. Reopen the calculator app to connect."
        if action=="app_forget":
            if f.get("confirm")!="1":raise ValueError("Confirm forgetting credentials")
            app_setup.forget(self.cfg.path.parent,f.get("app",""))
            return "apps",{},"Credentials removed."
        if action in ("appearance","theme_save","theme_delete"):
            appearance.update(self.cfg.path.parent,action,f)
            return "appearance",{},"Appearance saved on Pi. On calculator: Themes, press - twice to load."
        if action=="provider":
            providers.save(self.cfg,f.get("provider"),f.get("model","").strip(),f.get("key","").strip(),
                           f.get("base","").strip(),f.get("vision")=="1",clear_key=f.get("clear_key")=="1")
            self.network.settings_changed()
            return "providers",{},"Provider profile saved. The Pi will check its connection."
        if action=="models":
            p=providers.profile(self.cfg,f.get("provider"))
            return "providers",{"provider":p.provider,"models":providers.models(p)},"Available model IDs loaded."
        if action=="preferences":
            instructions=f.get("instructions","").strip()
            if len(instructions)>480:raise ValueError("Instructions must be at most 480 characters.")
            budget=num(f.get("budget"),12000)
            if budget not in (2500,4500,8000,12000):raise ValueError("Invalid context budget.")
            self.cfg.update(instructions=instructions,smart_context=f.get("smart")=="1",
                            context_chars=budget,auto_titles=f.get("titles")=="1")
            return "preferences",{},"Preferences saved."
        if action=="favorite":
            fid=num(f["id"]) if f.get("id") else None
            self.store.save_favorite(f.get("title",""),f.get("body",""),fid)
            return "favorites",{},"Favorite saved."
        if action=="delete_favorite":
            if f.get("confirm")!="1":raise ValueError("Confirm deletion first.")
            self.store.delete_favorite(num(f.get("id")))
            return "favorites",{},"Favorite deleted."
        if action=="rename":
            chat=num(f.get("chat"));self.store.rename(chat,f.get("title",""))
            return "chat",{"id":chat},"Conversation renamed."
        if action=="wifi":
            if f.get("confirm")!="1":raise ValueError("Confirm network switch first.")
            self.network.request_saved(f.get("uuid",""))
            return "wifi",{},"Switching saved network. Dashboard will disconnect."
        raise ValueError("Unknown dashboard action.")

    def render(self,path,args,csrf):
        p=providers.profile(self.cfg);v=self.cfg.snapshot();page=num(args.get("page",0),65535)
        if path=="":
            raw=system_info.snapshot(threading.Event())
            _,temp,total,avail,cpu,up=struct.unpack("<IhHHBI",raw)
            minute,day,last,retry=self.store.usage(p.usage_key)
            stats=[("Provider",p.label),("Model",p.model),("CPU temperature",f"{temp/10:.1f} °C" if temp!=-32768 else "N/A"),
                   ("RAM",f"{total-avail}/{total} MB" if total else "N/A"),("CPU",f"{cpu}%" if cpu<=100 else "N/A"),
                   ("Uptime",f"{up//60} min" if up!=0xffffffff else "N/A"),("Requests · last 24h",day[0]),("Tokens · last 24h",day[1]),("Retry cooldown",f"{retry}s" if retry else "None")]
            disk=system_info.storage()
            if disk is not None:
                capacity,free=disk
                stats.append(("SD / root storage",f"{free:.2f} GiB free / {capacity:.2f} GiB total"))
            req,req_limit,tok,tok_limit,age=self.store.quota(p.usage_key)
            if age is not None:
                stats.extend([("Provider remaining requests",f"{req if req is not None else 'N/A'} / {req_limit if req_limit is not None else 'N/A'}"),
                              ("Provider remaining tokens",f"{tok if tok is not None else 'N/A'} / {tok_limit if tok_limit is not None else 'N/A'}"),
                              ("Quota snapshot age",f"{age}s")])
            cards="".join(f'<section><small>{esc(k)}</small><div class="value">{esc(value)}</div></section>' for k,value in stats)
            return f'<section><h2>Device status</h2><p>{esc(self.network.status().splitlines()[0])} · session expires in {max(0,int((self.deadline-time.monotonic())/60))} min</p><small>Usage is local, estimates may differ from provider totals.</small></section><div class="grid">{cards}</div><section><h2>Updates and recovery</h2><p>Use the calculator menu for signed update checks and rollback. Hold 2nd while launching PI84 to select the older validated calculator slot.</p></section>'
        if path=="chats":
            q=str(args.get("q",""))[:100]
            rows,more=self.store.search(q,page) if q else self.store.list(page)
            b=f'<section><h2>Conversations</h2><form method="get" action="/chats" class="row"><input name="q" value="{esc(q)}" maxlength="100" placeholder="Search titles and messages">{button("Search")}</form></section>'
            for cid,title,count in rows:b+=f'<section><a href="/chat?id={cid}"><strong>{esc(title)}</strong></a><p class="muted">{count} messages</p></section>'
            return b+(paging("chats",page,more,q=q) if rows or page else "<p>No conversations found.</p>")
        if path=="chat":
            cid=num(args.get("id"));title=self.store.title(cid);rows,more=self.store.messages(cid,page)
            b=f'<section><h2>{esc(title)}</h2>'+form(csrf,"rename",f'<input type="hidden" name="chat" value="{cid}">'+field("Rename","title",title,extra='maxlength="40" required')+button("Save name"))+'</section>'
            for mid,role,body,photo in rows:
                b+=f'<div class="msg {"user" if role==0 else ""}"><small>{"You" if role==0 else "AI"}</small><div>{esc(body)}</div>'+ (f'<a href="/photo?chat={cid}&amp;id={mid}">View photo</a>' if photo else "")+'</div>'
            return b+paging("chat",page,more,id=cid)
        if path=="photos":
            rows,more=self.store.photos(page)
            b='<section><h2>Saved photos</h2><small>Images are loaded only when selected.</small></section>'
            for cid,mid,title,body in rows:b+=f'<section><a href="/photo?chat={cid}&amp;id={mid}"><strong>{esc(title)}</strong></a><p>{esc(body)}</p><a href="/chat?id={cid}">Open conversation</a></section>'
            return b+(paging("photos",page,more) if rows or page else "<p>No saved photos.</p>")
        if path=="favorites":
            rows,more=self.store.favorites(page)
            b='<section><h2>New favorite prompt</h2>'+form(csrf,"favorite",field("Name","title",extra='maxlength="40"')+'<label>Prompt<textarea name="body" maxlength="480" required></textarea></label>'+button("Save favorite","primary"))+'</section>'
            for fid,title,body in rows:
                b+='<section>'+form(csrf,"favorite",f'<input type="hidden" name="id" value="{fid}">'+field("Name","title",title,extra='maxlength="40"')+f'<label>Prompt<textarea name="body" maxlength="480" required>{esc(body)}</textarea></label>'+button("Update"))+form(csrf,"delete_favorite",f'<input type="hidden" name="id" value="{fid}">'+check("Confirm deletion","confirm")+button("Delete"))+'</section>'
            return b+paging("favorites",page,more)
        if path=="providers":
            selected=args.get("provider",p.provider)
            if selected not in providers.IDS:raise ValueError("Invalid provider.")
            b='<section><h2>Select AI provider</h2><div class="row">'+''.join(f'<a class="btn" href="/providers?provider={i}">{esc(providers.LABELS[i])}{" (active)" if i==p.provider else ""}</a>' for i in providers.IDS)+'</div></section>'
            entry=providers.profile(self.cfg,selected)
            options=args.get("models",list(preferred_models(selected)))
            opts=''.join(f'<option value="{esc(m)}"></option>' for m in options)
            body=f'<input type="hidden" name="provider" value="{selected}">'+(field("API base URL","base",entry.base,extra='maxlength="240" required') if selected=="compatible" else f'<p>{esc(entry.base)}</p>')+field("Model ID","model",entry.model,extra='maxlength="120" list="models" required')+f'<datalist id="models">{opts}</datalist>'+field("API key (blank keeps saved key)","key",typ="password",extra='maxlength="400" autocomplete="new-password"')+(check("Forget saved key","clear_key") if selected=="compatible" else "")+(check("This model supports image inputs","vision",entry.vision) if selected!="groq" else "<small>Qwen supports photos; GPT-OSS is text only.</small>")+button("Save and select","primary")
            b+=f'<section><h2>{esc(entry.label)}</h2>'+form(csrf,"provider",body)+form(csrf,"models",f'<input type="hidden" name="provider" value="{selected}">'+button("Load available model IDs"))+'<small>For a compatible server on your own LAN, an HTTP private IP can be used without a secret. Internet endpoints require HTTPS. Provider terms and billing apply. Photos are sent only when submitted.</small></section>'
            return b
        if path=="apps":
            return official_page(self.cfg.path.parent,csrf)
        if path=="storage":
            return storage_page(self.cfg.path.parent,page)
        if path=="help":
            return help_page()
        if path=="appearance":
            return appearance_page(self.cfg.path.parent,csrf)
        if path=="preferences":
            options=''.join(f'<option value="{n}" {"selected" if v.get("context_chars")==n else ""}>{n} characters</option>' for n in (2500,4500,8000,12000))
            return '<section><h2>Personalize AI</h2>'+form(csrf,"preferences",f'<label>Custom instructions<textarea name="instructions" maxlength="480">{esc(v.get("instructions",""))}</textarea></label>'+check("Automatic local conversation titles","titles",v.get("auto_titles"))+check("Smart context (local older-turn excerpts)","smart",v.get("smart_context"))+f'<label>Context character budget<select name="budget">{options}</select></label><p class="muted">Larger context consumes more tokens. Older conversations remain stored even if omitted from a request.</p>'+button("Save settings","primary"))+'</section>'
        if path=="wifi":
            rows=self.network.wifi_info(False)
            b='<section><h2>Nearby Wi-Fi</h2><small>Cached NetworkManager scan · use calculator Wi-Fi menu for fresh scan or setup.</small>'
            for active,name,signal,security in rows:b+=f'<p>{esc(name)} · {signal}% · {esc(security or "Open")}{" · Connected" if active else ""}</p>'
            b+='</section><section><h2>Saved networks</h2>'
            for uuid,name in self.network.saved_wifi():b+=form(csrf,"wifi",f'<input type="hidden" name="uuid" value="{esc(uuid)}"><strong>{esc(name)}</strong>'+check("Confirm switch (disconnects dashboard)","confirm")+button("Connect"))
            return b+'</section>'
        raise ValueError("Unknown dashboard page.")

def app_icon(row):
    colors=("#142331","#34495e","#74a8c4","#38a1e0","#8b9ac5","#edb15c","#eef4fa","#354451")
    return '<span class="pixelicon" aria-hidden="true">'+''.join(f'<b style="background:{colors[int(c)]}"></b>' for c in "".join(row["icon"]))+'</span>'

def storage_page(root,page):
    store=community.Store(root)
    total,*values=community.storage_summary(store)
    colors=("#d79e55","#4aa7e0","#55c69a","#43576b")
    labels=("Linux and other","App packages","App data","Available")
    bar='<div class="storagebar" aria-label="Storage use">'+''.join(f'<span style="width:{x/max(1,total)*100:.4f}%;background:{c}"></span>' for x,c in zip(values,colors))+'</div>'
    legend=''.join(f'<p><span class="swatch" style="background:{c}"></span>{esc(label)}: {x/1048576:.1f} MiB</p>' for x,c,label in zip(values,colors,labels))
    rows=sorted(store.all_installed().values(),key=lambda r:(-community.size_of(r),r["name"]))
    cards=''.join(f'<article>{app_icon(row)}<h3>{esc(row["name"])}</h3><p>{community.size_of(row)/1024:.1f} KiB package</p><small>{esc(row.get("source","SDK 1"))} · v{row["version"]}</small></article>' for row in rows[page*20:(page+1)*20])
    return f'<section><h2>Storage</h2><p class="value">{values[-1]/1048576:.0f} MiB free</p>{bar}{legend}<small>Pi84 reserves 500 MB for Linux and updates. System/other includes non-Pi84 files; sizes represent allocated disk blocks.</small></section><h2>Installed apps ({len(rows)})</h2><div class="appgrid">{cards or "<p>No installed apps.</p>"}</div>'+paging("storage",page,(page+1)*20<len(rows))+'<p>Use calculator Apps or Settings / Storage to remove apps and optionally retain their saved data.</p>'

def official_page(root,csrf):
    def saved(app):
        try:return app_setup.read(root,app)
        except (OSError,ValueError):return {}
    email,home,chess,phone=(saved(x) for x in ("email","home","chess","phone"))
    def hidden(app):return f'<input name="app" type="hidden" value="{app}">'
    def remove(app):return form(csrf,"app_forget",hidden(app)+check("Confirm removal of credentials","confirm")+button("Forget"))
    options="".join(f'<option value="{key}" {"selected" if email.get("provider","other")==key else ""}>{esc(v[0])}</option>' for key,v in app_setup.EMAIL_PROVIDERS.items())
    mail=hidden("email")+f'<label>Provider<select name="provider">{options}</select></label>'+field("Email address","username",email.get("username",""),extra='maxlength="256" required')+field("App-specific password (blank keeps same account secret)","password",typ="password",extra='autocomplete="new-password" maxlength="512"')+field("Custom IMAP host (Other only)","host",email.get("host",""),extra='maxlength="253"')+field("Custom SMTP host (Other only)","smtp",email.get("smtp",""),extra='maxlength="253"')+field("Custom SMTP TLS port (Other only)","port",email.get("port",587),extra='maxlength="3"')+button("Save email setup","primary")
    h=hidden("home")+field("Trusted HTTPS origin","url",home.get("url",""),extra='maxlength="240" required')+field("Access token (blank keeps saved token at same origin)","token",typ="password",extra='autocomplete="new-password" maxlength="4096"')+field("Allowed light/switch entity IDs","entities",", ".join(home.get("entities",[])),extra='maxlength="1000" required')+button("Save Home Assistant","primary")
    ch=hidden("chess")+field("Lichess personal access token (board:play)","token",typ="password",extra='autocomplete="new-password" maxlength="256"')+button("Save Lichess","primary")
    return '<section><h2>Official app setup</h2><p>Configure credentials here rather than typing them on the calculator. Secrets remain on this Pi, never appear in SDK apps or Cloudflare and are never echoed in this dashboard.</p><small>Account credentials are saved in owner-only files, not encrypted at rest. Use only a private, verified HTTPS session. Close it from the calculator when finished.</small></section><div class="setup-grid">'+f'<section><h2>Email</h2><p>{"Account configured" if email else "Not configured"}. Use an app-specific password from your provider. Gmail availability depends on account policy; Outlook OAuth is not implemented.</p><p><a href="https://support.apple.com/en-us/102525">iCloud setup instructions</a> · <a href="https://support.google.com/accounts/answer/185833">Google app passwords</a> · <a href="https://help.yahoo.com/kb/imap-settings-sln4075.html">Yahoo settings</a></p>'+form(csrf,"app_setup",mail)+(remove("email") if email else "")+'</section>'+f'<section><h2>Smart Home</h2><p>{"Configured" if home else "Not configured"}. Only listed switch and light entities are permitted.</p>'+form(csrf,"app_setup",h)+(remove("home") if home else "")+'</section>'+f'<section><h2>Online Chess</h2><p>{"Configured" if chess else "Not configured"}. Start a compatible game on Lichess first. No engine assistance.</p><p><a href="https://lichess.org/account/oauth/token">Create a token</a></p>'+form(csrf,"app_setup",ch)+(remove("chess") if chess else "")+'</section>'+f'<section><h2>Messages and Contacts</h2><p>{"Paired phone selected" if phone else "No phone selected"}. Use calculator Bluetooth settings to choose a paired device.</p><p>Enable Show Notifications, Sync Contacts and Retry as SMS Text Message on iPhone. RCS and Android remain unverified.</p><a class="btn" href="/help">Setup guide</a>'+(remove("phone") if phone else "")+'</section></div>'

def help_page():
    return '<section><h2>Help &amp; setup</h2><p>These guides are available on the calculator offline as well. See the <a href="https://pi84-website.pages.dev/">full product guide</a>.</p></section>'+''.join(f'<section><h2>{esc(title)}</h2><p>{esc(body)}</p></section>' for title,body in app_setup.GUIDES.values())+'<section><h2>Apps and storage</h2><p>Home / Apps opens installed apps from local storage, independent of the online catalog. App Store browses, installs and updates apps. Settings / Storage shows usage; keep at least 500 MB free. App updates preserve data.</p><h2>Developer testing</h2><p>Use the online Developer Studio to sign your development package, then follow its SCP and local installation instructions. Developer apps cannot publish to other devices or alter official OTA trust.</p></section>'

def preferred_models(provider):
    if provider=="groq":return (providers.preferences.GPT,providers.preferences.QWEN)
    return ()

def appearance_page(directory,csrf):
    a=appearance
    b=a.load(directory)
    def select(label,field,choices,active):
        opts="".join(f'<option value="{i}" {"selected" if i==active else ""}>{esc(n)}</option>' for i,n in choices)
        return f'<label>{esc(label)}<select name="{field}">{opts}</select></label>'
    def preview(cols):
        bg,user,ai,fg,accent,bar,focus=map(a.hexcolor,cols)
        radius=("12px","0","0")[b[7]]
        width="100%" if b[8] else "75%"
        size=(12,15,21)[b[5]]
        gap=(4,8,14)[b[6]]
        style=f"max-width:340px;background:{bg};color:{fg};padding:10px;font-size:{size}px"
        def msg(who,col,align):
            fill=bg if b[7]==2 else col
            return f'<div style="width:{width};background:{fill};border-radius:{radius};border-{align}:3px solid {accent};padding:8px;margin-{ "left" if align=="right" else "right"}:auto;margin-top:{gap}px">{who}</div>'
        return f'<div style="{style}"><div style="background:{bar};padding:6px">Pi84 · Ready</div>'+msg("Hello!",ai,"left")+msg("Hi there!",user,"right")+f'<div style="margin-top:8px;border:1px solid {focus};padding:5px">Type a message...</div></div>'
    options=[(i,a.name(b,i)) for i in range(a.FIRST+a.CUSTOM) if a.name(b,i)]
    body=select("Active theme","active",options,b[4])
    for i,(label,opts) in enumerate(a.FIELDS):
        body+=select(label,f"v{i}",enumerate(opts),b[5+i])
    out='<section><h2>Calculator appearance</h2><p>Changes are stored on your Pi. First send your current calculator library with + twice in Themes; after editing, press - twice in Themes to load this library. Sync replaces the destination library.</p>'+preview(a.colors(b,b[4]))+form(csrf,"appearance",body+button("Save appearance","primary"))+'</section>'
    for i in range(a.CUSTOM):
        title=a.name(b,a.FIRST+i)
        cols=a.colors(b,a.FIRST+i) if title else a.PRESETS[0]
        body=f'<input type="hidden" name="slot" value="{i}">'+field("Theme name","name",title or f"Custom {i+1}",extra='maxlength="12" required')
        body+='<div class="grid">'+''.join(field(label,f"c{j}",a.hexcolor(col),"color") for j,(label,col) in enumerate(zip(a.LABELS,cols)))+'</div>'
        body+=check("Make active","activate")+button("Save theme","primary")
        out+=f'<section><h2>{esc(title or f"Custom slot {i+1}")}</h2>'+preview(cols)+form(csrf,"theme_save",body)
        if title:
            out+=form(csrf,"theme_delete",f'<input type="hidden" name="slot" value="{i}">'+check("Confirm removal","confirm")+button("Remove theme"))
        out+='</section>'
    return out
