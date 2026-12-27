"""Worker subprocess for paired-phone commands. JSON I/O, no message logging."""
import sys,json
from .phone_bluez import Bluez
from .phone_format import MAC,safe_text
def main():
    try:
        req=json.loads(sys.stdin.buffer.read(4097))
        if not isinstance(req,dict):raise ValueError()
        link=Bluez();op=req["operation"]
        rows=link.devices()
        if op=="devices":
            result=[{"address":d[1],"name":safe_text(d[2],40)} for d in rows if (any(str(u).lower().startswith(("00001132","0000112f")) for u in d[5]) or { "0000110a", "0000110c" } <= {str(u).lower()[:8] for u in d[5]})][:20]
        else:
            addr=req["phone"]
            if not MAC.fullmatch(addr):raise ValueError()
            row=next((d for d in rows if d[1]==addr),None)
            if row is None:
                print(json.dumps({"error":"not-paired"}));return
            link.choose(row)
            if op=="send":link.send(req["to"],req["text"]);result=True
            elif op in ("inbox","read","inbox_rows","read_handle"):
                with link.map_session() as path:
                    messages=link.messages(path,count=10)
                    if op=="read_handle":
                        dest,meta=next(((d,m) for d,m in messages if d.rsplit("/",1)[-1]==req["handle"]),(None,None))
                        if dest is None:raise ValueError()
                        result={"sender":safe_text(meta.get("SenderAddress") or meta.get("Sender") or "",100),"text":safe_text(link.read(path,dest),2000)}
                    elif op=="inbox_rows":
                        result=[{"handle":d.rsplit("/",1)[-1],"sender":safe_text(m.get("SenderAddress") or m.get("Sender") or "Unknown",60),"preview":safe_text(m.get("Subject") or "(no preview)",80)} for d,m in messages]
                    elif op=="read":
                        i=req["index"]
                        if type(i) is not int or not 1<=i<=len(messages):raise ValueError()
                        dest,meta=messages[i-1]
                        result=safe_text(meta.get("SenderAddress") or meta.get("Sender") or "Unknown",60)+": "+safe_text(link.read(path,dest),2000)
                    else:result="\n\n".join(str(i+1)+". "+safe_text(str(d.get("SenderAddress") or d.get("Sender") or "Unknown"),50)+": "+safe_text(str(d.get("Subject") or "(no preview)"),160) for i,(_,d) in enumerate(messages)) or "No visible inbox entries."
            elif op in ("contacts","contact","contact_rows","contact_handle"):
                offset=req["offset"]
                if type(offset) is not int or not 0<=offset<=990:raise ValueError()
                with link.phonebook() as path:
                    items=link.contacts(path,offset)[:10]
                    if op=="contact_rows":
                        result=[{"handle":str(h),"name":safe_text(name,60)} for h,name in items]
                    elif op=="contact_handle":
                        match=next((h for h,name in items if str(h)==req["handle"]),None)
                        if match is None:raise ValueError()
                        name,numbers=link.contact(path,match)
                        result={"name":safe_text(name,60),"numbers":numbers[:5]}
                    elif op=="contact":
                        i=req["index"]
                        if type(i) is not int or not 1<=i<=len(items):raise ValueError()
                        name,numbers=link.contact(path,items[i-1][0])
                        result=safe_text(name,60)+"\n"+"\n".join(numbers)
                    else:result="\n".join(str(i+1)+". "+safe_text(name,60) for i,(_,name) in enumerate(items)) or "No contacts on this page."
            else:raise ValueError()
        print(json.dumps({"result":result}))
    except ImportError:
        print(json.dumps({"error":"dependencies"}))
    except Exception:
        print(json.dumps({"error":"failed"}))
if __name__=="__main__":main()
