"""Music Remote. Standalone official-native app; runs in the isolated app worker."""
HELP = ("Pair and select your phone in Bluetooth settings. Start Spotify or another media app on the phone. "
        "Press Refresh or Connect media. Controls use Bluetooth AVRCP; audio routing and metadata depend on the phone. "
        "Pi84 needs no Spotify account or subscription. Cover art lookup optionally sends album and artist to "
        "MusicBrainz and Cover Art Archive; it is approximate and held only for this session.")

def clock(value):
    if value is None:
        return "--:--"
    sec = value // 1000
    return "%d:%02d" % (sec // 60, sec % 60)

def screen(s):
    if s.get("confirm"):
        return {"title":"Artwork lookup","body":"Send album and artist to MusicBrainz / Cover Art Archive? Artwork may differ from the playing edition.",
                "buttons":["Allow lookup","Cancel"],"nested":True}
    if s.get("help") is not None:
        offset=s["help"]
        return {"title":"Music Remote help","body":HELP[offset:offset+220],"buttons":["Back"]+
                (["Next page"] if offset+220<len(HELP) else [])+(["Previous page"] if offset else []),"nested":True}
    t=s.get("track",{})
    warning=s.get("warning","")
    if not t:
        return {"title":"Music Remote","body":warning or "Start music on your paired phone.",
                "buttons":["Refresh","Connect media","Help & Setup"],"media":True}
    body=(t.get("title") or "No track title")+"\n"+(t.get("artist") or "Unknown artist")
    if t.get("album"):body+="\n"+t["album"]
    body+="\n"+clock(t.get("position"))+" / "+clock(t.get("duration"))+" | "+t["status"]
    if warning:body=warning+"\n"+body
    options=["Pause" if t["status"]=="playing" else "Play","Previous","Next","Refresh"]
    if t["status"]=="unknown":options.insert(1,"Pause")
    elif t.get("artist") and t.get("album"):
        options.append("Reload cover art" if s.get("art") else "Get cover art")
    options.append("Help & Setup")
    view={"title":"Music Remote","body":body,"buttons":options,"media":True,"poll":not bool(warning)}
    if s.get("art"):view["art"]=s["art"]
    return view

def call(s,op):
    return {"state":s,"call":op}

def handle(request):
    s=request.get("state",{}).copy()
    event=request["event"]
    if event=="result":
        response=request["result"]
        if response.get("error"):
            s["warning"]=response["error"]
            if response.get("clear"):
                s["track"]={};s.pop("art",None)
        else:
            t=response["track"]
            old=s.get("track",{})
            if (old.get("artist"),old.get("album"))!=(t.get("artist"),t.get("album")):
                s.pop("art",None)
            s["track"]=t;s["warning"]=response.get("warning","")
            if response.get("art"):s["art"]=response["art"]
    elif event in ("open","poll"):
        return call(s,"media.refresh")
    elif event=="back":
        s.pop("confirm",None);s.pop("help",None)
    elif event=="select":
        choice=screen(s)["buttons"][request["index"]]
        if s.pop("confirm",False):
            if choice=="Allow lookup":return call(s,"media.artwork")
        elif s.get("help") is not None:
            if choice=="Back":s.pop("help")
            else:s["help"]+=220 if choice=="Next page" else -220
        elif choice=="Help & Setup":
            s["help"]=0
        elif choice.endswith("cover art"):
            s["confirm"]=True
        else:
            return call(s,"media."+("connect" if choice=="Connect media" else choice.lower()))
    return {"state":s,"view":screen(s)}
