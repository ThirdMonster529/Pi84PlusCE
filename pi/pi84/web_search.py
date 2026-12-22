"""Bounded Brave API client. Never retrieves or executes result URLs."""
import html
import json
import re
import time
from urllib.parse import urlsplit
import requests
from .platform_apps import secret
from .groq import APIError,ascii_text

URL="https://api.search.brave.com/res/v1/web/search"
def clean(value,limit):
    return ascii_text(html.unescape(re.sub(r"<[^>]{0,256}>"," ",str(value)[:3000]))).replace("\n"," ").strip()[:limit]

def parse(raw):
    if not isinstance(raw,dict):raise ValueError("Invalid search response.")
    web=raw.get("web") or {}
    if not isinstance(web,dict) or not isinstance(web.get("results",[]),list):raise ValueError("Invalid search results.")
    rows=[]
    for item in web.get("results",[])[:6]:
        if not isinstance(item,dict):continue
        url=item.get("url","")
        if not isinstance(url,str) or len(url)>250 or any(ord(c)<33 or ord(c)>126 for c in url):continue
        try:
            p=urlsplit(url)
            if p.scheme not in ("http","https") or not p.hostname or p.username or p.password:continue
        except ValueError:continue
        title=clean(item.get("title",""),100)
        if title:rows.append((title,url,clean(item.get("description",""),230)))
    return rows

def search(folder,query,cancel):
    token=secret(folder/"search-token")
    if not token:raise APIError("Set up Brave Search on Pi first.")
    if not query.strip() or len(query)>100:raise ValueError("Invalid search.")
    try:
        with requests.Session() as client:
            client.trust_env=False
            deadline=time.monotonic()+18
            with client.get(URL,params={"q":query,"count":6,"safesearch":"moderate"},
                    headers={"Accept":"application/json","X-Subscription-Token":token},
                    stream=True,allow_redirects=False,timeout=(5,5)) as resp:
                if resp.status_code!=200:raise APIError("Search unavailable (check key/quota).")
                buf=bytearray()
                for chunk in resp.iter_content(8192):
                    if cancel.is_set():return []
                    if time.monotonic()>deadline or len(buf)+len(chunk)>262144:raise APIError("Search response too large or slow.")
                    buf.extend(chunk)
            return parse(json.loads(buf))
    except (requests.RequestException,ValueError,UnicodeError) as exc:
        raise APIError("Search request failed.") from exc
