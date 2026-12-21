"""Small HTTPS/SSE client; no OpenAI SDK required."""
import base64
import json
import unicodedata
import math
import time
from email.utils import parsedate_to_datetime
from .preferences import GPT, QWEN, DEFAULT
import requests

BASE = "https://api.groq.com/openai/v1"
MAX_REPLY = 20000
SYSTEM = ("You are Pi84, a helpful study and general-purpose assistant on a small"
          " calculator display. Explain clearly and concisely. Use plain text,"
          " short paragraphs, ASCII math notation, and no Markdown tables."
          " For math questions, show the essential steps. Do not invent facts.")


class APIError(Exception):
    def __init__(self, message, retry=0):
        super().__init__(message)
        self.retry = retry


def retry_seconds(headers):
    value=headers.get("retry-after") or headers.get("Retry-After")
    if not value:return 0
    try:
        try:seconds=float(value)
        except (TypeError,ValueError):seconds=parsedate_to_datetime(value).timestamp()-time.time()
        return min(86400,max(1,math.ceil(seconds)))
    except (TypeError,ValueError,OverflowError,AttributeError):return 0


def quota_headers(headers):
    """Last-provider snapshot; windows differ by provider, absent values stay unknown."""
    names=("x-ratelimit-remaining-requests","x-ratelimit-limit-requests",
           "x-ratelimit-remaining-tokens","x-ratelimit-limit-tokens")
    fields={str(k).lower():v for k,v in headers.items()}
    result=[]
    for name in names:
        try:
            n=int(fields.get(name))
            result.append(n if 0<=n<0xffffffff else None)
        except (ValueError,TypeError):result.append(None)
    return result if any(x is not None for x in result) else None

def estimated_tokens(history, prompt, image, instructions=""):
    # Approximate English text; reserve image token cost for Qwen.
    text = SYSTEM + instructions + prompt + "".join(x["content"] for x in history)
    return (len(text)+3)//4 + 2048*bool(image) + 24


def ascii_text(text):
    table = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                           "—": "-", "…": "...", "×": "*", "÷": "/", "−": "-",
                           "≤": "<=", "≥": ">=", "≠": "!=", "π": "pi",
                           "√": "sqrt", "²": "^2", "³": "^3", "°": " deg",
                           "→": "->", "∞": "infinity", "•": "-"})
    text = unicodedata.normalize("NFKD", text.translate(table))
    return "".join(c if c == "\n" or 32 <= ord(c) <= 126 else
                   (" " if c in "\r\t" else "?" if not unicodedata.combining(c) else "")
                   for c in text)


def verify(key, model, timeout=7):
    """Return ready, key, model, or offline (transient, including rate limiting)."""
    if not key:
        return "key"
    try:
        with requests.get(BASE + "/models", headers={"Authorization": "Bearer " + key},
                          timeout=timeout,allow_redirects=False) as res:
            if res.status_code in (401, 403):
                return "key"
            if res.status_code != 200:
                return "offline"
            ids = {item["id"] for item in res.json().get("data", [])}
            return "ready" if model in ids else "model"
    except (requests.RequestException, ValueError, KeyError):
        return "offline"


def _error(code):
    return {
        400: "Groq rejected the request. Check model and image support.",
        401: "Invalid Groq API key. Open Wi-Fi setup to replace it.",
        403: "Groq denied access. Check your API key and model.",
        404: "Groq model not found. Choose a supported model in setup.",
        413: "Image or request too large. Reduce camera resolution.",
        429: "Groq rate limit reached. Wait and try again.",
    }.get(code, f"Groq returned HTTP {code}. Try again later.")


def stream(key, model, history, prompt, image, cancel, settings=None, usage=None, *, base=BASE, label="Groq", compatible=False):
    """Yield ASCII deltas. Never include secrets or provider error bodies."""
    settings = settings or DEFAULT
    if not compatible and model == GPT and image is not None:
        raise APIError("GPT-OSS is text only. Choose Qwen to use photos.")
    user = prompt or "Describe this image and answer any visible question."
    if image is not None:
        user = [{"type": "text", "text": user},
                {"type": "image_url", "image_url": {
                    "url": "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")}}]
    length = {"concise":"Keep the final answer brief, ideally a few sentences.",
              "balanced":"Give a balanced answer with key details.",
              "detailed":"Give a thorough answer, using short paragraphs and clear steps."}[settings["response_length"]]
    body = {"model": model, "messages": [{"role": "system", "content": SYSTEM + " " + length + ("\nUser preferences: " + settings["instructions"] if settings.get("instructions") else "")}]
            + history + [{"role": "user", "content": user}],
            "stream": True, "max_completion_tokens": settings["max_completion_tokens"]}
    if compatible:
        if label=="OpenAI":body["stream_options"]={"include_usage":True}
        else:body["max_tokens"]=body.pop("max_completion_tokens")
    if not compatible and model in (GPT,QWEN):
        body["reasoning_effort"] = settings["reasoning_effort"]
        if model == GPT:
            body["include_reasoning"] = False
        else:
            body["reasoning_format"] = "hidden"
    limit = MAX_REPLY - len("\n[Reply shortened]")
    sent = 0
    completed = False
    try:
        with requests.post(base + "/chat/completions",
                           headers={"Authorization": "Bearer " + key} if key else {},
                           json=body, stream=True, timeout=(8, 35), allow_redirects=False) as res:
            if usage is not None:
                quota=quota_headers(getattr(res,"headers",{}))
                if quota is not None:usage["quota"]=quota
            if not res.ok:
                retry = (retry_seconds(getattr(res, "headers", {})) or 15) if res.status_code == 429 else 0
                raise APIError(_error(res.status_code).replace("Groq",label) + (f" Retry in {retry}s." if retry else ""), retry)
            for line in res.iter_lines(chunk_size=128):
                if cancel.is_set():
                    return
                if not line.startswith(b"data:"):
                    continue
                event = line[5:].strip()
                if event == b"[DONE]":
                    completed = True
                    break
                try:
                    data = json.loads(event)
                    if data.get("error"):
                        raise APIError(label+" returned an error during the response.")
                    reported = data.get("usage") or (data.get("x_groq") or {}).get("usage")
                    if usage is not None and isinstance(reported, dict):
                        inp, out = reported.get("prompt_tokens"), reported.get("completion_tokens")
                        if type(inp) is int and type(out) is int and inp>=0 and out>=0:
                            usage.update(input=inp, output=out, exact=True)
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    text = ascii_text(delta.get("content") or "")
                except (ValueError, TypeError, AttributeError):
                    raise APIError("Invalid response from "+label+".") from None
                if choices[0].get("finish_reason") == "length" and sent:
                    yield "\n[Token limit reached]"
                if not text:
                    continue
                room = limit - sent
                if len(text) > room:
                    if room:
                        yield text[:room]
                    yield "\n[Reply shortened]"
                    return
                sent += len(text)
                yield text
            if not completed and not cancel.is_set():
                raise APIError(label+" connection ended early.")
            if not sent and not cancel.is_set():
                raise APIError("The model returned no visible answer. Try again.")
    except requests.RequestException:
        raise APIError(label+" connection failed or timed out.") from None
