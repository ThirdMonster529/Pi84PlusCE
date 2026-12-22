"""Bounded native tools-panel protocol, shared data with the local dashboard."""
import struct
from . import protocol as p, providers, groq, web_search

WIFI, SAVED_WIFI, FAVORITES, SEARCH, GALLERY, DASHBOARD, PROVIDERS, INSTRUCTIONS = range(8)
WEB_SEARCH=9
WEB_DETAIL=9
CONNECT, FAVORITE_GET, FAVORITE_SAVE, FAVORITE_DELETE, PHOTO, PROVIDER_SELECT, INSTRUCTIONS_SAVE, DASHBOARD_CLOSE = range(1,9)

def panel(session,frame,cancel):
    raw=frame.payload
    if len(raw)<3:raise ValueError("Invalid panel request.")
    kind,page=struct.unpack_from("<BH",raw)
    query=raw[3:].decode("ascii","replace")
    if kind not in (SEARCH,WEB_SEARCH) and query:raise ValueError("Unexpected search text.")
    if len(query)>100:raise ValueError("Search too long.")
    req=frame.request
    rows=[];more=False
    if kind==WIFI:
        all_rows=session.network.wifi_info(scan=page==0)
        session.wifi_cache=all_rows
        rows=[(0,signal,name,("Connected · " if active else "")+(security or "Open")+f" · {signal}%")
              for active,name,signal,security in all_rows[page*6:(page+1)*6]]
        more=(page+1)*6<len(all_rows)
    elif kind==SAVED_WIFI:
        all_rows=session.network.saved_wifi()
        session.saved_cache=all_rows
        rows=[(i+1,0,name,"ENTER: connect") for i,(_,name) in enumerate(all_rows)][page*6:(page+1)*6]
        more=(page+1)*6<len(all_rows)
    elif kind==FAVORITES:
        items,more=session.store.favorites(page)
        rows=[(fid,0,title,body[:78]) for fid,title,body in items]
    elif kind==SEARCH:
        items,more=session.store.search(query,page)
        rows=[(cid,count,title,f"{count} messages") for cid,title,count in items]
    elif kind==WEB_SEARCH:
        if page:raise ValueError("Invalid web page.")
        session.web_results=web_search.search(session.cfg.path.parent,query,cancel)
        rows=[(i+1,0,title,desc) for i,(title,url,desc) in enumerate(session.web_results)]
    elif kind==GALLERY:
        items,more=session.store.photos(page)
        rows=[(cid,mid,title,body) for cid,mid,title,body in items]
    elif kind==PROVIDERS:
        items=[(1,0,"Groq: GPT-OSS 120B","Text only"),(2,0,"Groq: Qwen 3.8 27B","Text and photos")]
        for n,key in ((3,"openai"),(4,"compatible")):
            profile=providers.profile(session.cfg,key)
            items.append((n,0,profile.label,profile.model or "Configure in dashboard"))
        p0=providers.profile(session.cfg,"groq")
        if p0.model not in providers.preferences.MODELS:
            items.append((5,0,"Groq custom model",p0.model))
        rows=items
    elif kind in (DASHBOARD, INSTRUCTIONS):
        if page:raise ValueError("Invalid panel page.")
        text=session.network.open_dashboard() if kind==DASHBOARD else session.cfg.snapshot().get("instructions","")
        session.emit(p.TOOL_TEXT,req,groq.ascii_text(text)[:480],cancel)
        return
    else:raise ValueError("Unknown tools panel.")
    session.emit(p.TOOL_BEGIN,req,struct.pack("<BHB",kind,page,int(more)),cancel)
    for identifier,aux,title,detail in rows:
        label=groq.ascii_text(str(title)).replace("\n"," ")[:40]
        description=groq.ascii_text(str(detail)).replace("\n"," ")[:78]
        session.emit(p.TOOL_ROW,req,struct.pack("<II",identifier,aux)+(label+"\n"+description).encode("ascii"),cancel)

def action(session,frame,cancel):
    raw=frame.payload
    if not raw:raise ValueError("Invalid panel action.")
    kind,data=raw[0],raw[1:]
    if kind in (CONNECT,FAVORITE_GET,FAVORITE_DELETE):
        if len(data)!=4:raise ValueError("Invalid row ID.")
        identifier=struct.unpack("<I",data)[0]
        if kind==CONNECT:
            cache=getattr(session,"saved_cache",[])
            if not 1<=identifier<=len(cache):raise ValueError("Refresh saved Wi-Fi profiles.")
            session.network.request_saved(cache[identifier-1][0])
        elif kind==FAVORITE_GET:
            _,body=session.store.favorite(identifier)
            session.emit(p.TOOL_TEXT,frame.request,groq.ascii_text(body)[:480],cancel)
        else:session.store.delete_favorite(identifier)
    elif kind==FAVORITE_SAVE:
        body=data.decode("ascii","replace")
        session.store.save_favorite("",body)
    elif kind==PHOTO:
        if len(data)!=8:raise ValueError("Invalid saved photo ID.")
        from . import camera
        jpeg=session.store.photo(*struct.unpack("<II",data))
        if jpeg is None:raise groq.APIError("Saved photo not found.")
        session.send_preview(frame.request,camera.preview(jpeg),cancel)
        return True
    elif kind==PROVIDER_SELECT:
        if len(data)!=1 or data[0] not in range(1,6):raise ValueError("Invalid provider selection.")
        if session.image is not None:raise groq.APIError("Discard attached photo before switching providers.")
        session.close_live()
        kind=data[0]
        if kind<=2:
            providers.choose(session.cfg,"groq",providers.preferences.MODELS[kind-1])
        else:providers.choose(session.cfg,{3:"openai",4:"compatible",5:"groq"}[kind])
        notify=getattr(session.network,"settings_changed",None)
        if notify:notify()
        session.prefs(frame.request)
        session.usage(frame.request,cancel)
    elif kind==INSTRUCTIONS_SAVE:
        if len(data)>480:raise ValueError("Instructions too long.")
        session.cfg.update(instructions=data.decode("ascii","replace").strip())
    elif kind==WEB_DETAIL:
        if len(data)!=4:raise ValueError("Invalid search result.")
        n=struct.unpack("<I",data)[0]
        rows=getattr(session,"web_results",[])
        if not 1<=n<=len(rows):raise ValueError("Search again first.")
        title,url,desc=rows[n-1]
        text=(url+"\n\n"+title+"\n\n"+desc)[:480]
        session.emit(p.TOOL_TEXT,frame.request,text,cancel)
    elif kind==DASHBOARD_CLOSE:
        if data:raise ValueError("Invalid dashboard action.")
        session.network.close_dashboard()
    else:raise ValueError("Unknown panel action.")
    return False
