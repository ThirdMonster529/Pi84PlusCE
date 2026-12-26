"""Fixed public HTTPS endpoints. Apps never choose a URL or headers."""
import json
import re
import time
import html
from urllib.parse import quote

def get_json(url,params):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        with session.get(url,params=params,headers={"User-Agent":"Pi84/0.7 (https://github.com/ThirdMonster529/Pi84PlusCE)","Accept":"application/json"},stream=True,timeout=(3,5),allow_redirects=False) as r:
            if r.status_code!=200:raise ValueError("Online service unavailable")
            raw=bytearray();start=time.monotonic()
            for chunk in r.iter_content(8192):
                raw.extend(chunk)
                if len(raw)>256000 or time.monotonic()-start>12:raise ValueError("Online response too large or slow")
            return json.loads(raw)

def clean(text):
    return html.unescape(re.sub(r"<[^>]*>","",str(text))).encode("ascii","replace").decode()[:3000]

def query(op,text):
    if not 1<=len(text)<=100:raise ValueError("Enter up to 100 characters")
    if op=="wikipedia":
        data=get_json("https://en.wikipedia.org/w/rest.php/v1/search/page",{"q":text,"limit":5})
        return "\n\n".join(clean(p["title"])+": "+clean(p.get("excerpt") or p.get("description") or "") for p in data.get("pages",[])[:5])[:3000] or "No articles found."
    if op=="weather":
        geo=get_json("https://geocoding-api.open-meteo.com/v1/search",{"name":text,"count":1,"language":"en","format":"json"}).get("results",[])
        if not geo:return "No matching city. Include a more specific city name."
        city=geo[0];data=get_json("https://api.open-meteo.com/v1/forecast",{"latitude":float(city["latitude"]),"longitude":float(city["longitude"]),"current":"temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code","temperature_unit":"fahrenheit","wind_speed_unit":"mph","timezone":"auto","daily":"temperature_2m_max,temperature_2m_min","forecast_days":7})
        c=data["current"];daily=data.get("daily",{})
        rows=[clean(city["name"])+", "+clean(city.get("country","")),f"Now: {c['temperature_2m']} F | feels {c['apparent_temperature']} F",f"Humidity {c['relative_humidity_2m']}% | wind {c['wind_speed_10m']} mph"]
        rows += [f"{d}: {hi} / {lo} F" for d,hi,lo in zip(daily.get("time",[]),daily.get("temperature_2m_max",[]),daily.get("temperature_2m_min",[]))]
        return "\n".join(rows)+"\nData: Open-Meteo"
    raise ValueError("Operation not available")
