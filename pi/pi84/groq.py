"""Small HTTPS/SSE client; no OpenAI SDK required."""
import base64
import json
import unicodedata
import requests

BASE = "https://api.groq.com/openai/v1"
MAX_REPLY = 3000
SYSTEM = ("You are Pi84, a helpful study and general-purpose assistant on a small"
          " calculator display. Explain clearly and concisely. Use plain text,"
          " short paragraphs, ASCII math notation, and no Markdown tables."
          " For math questions, show the essential steps. Do not invent facts.")


class APIError(Exception):
    pass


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
                          timeout=timeout) as res:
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


def stream(key, model, history, prompt, image, cancel):
    """Yield ASCII deltas. Never include secrets or provider error bodies."""
    user = prompt or "Describe this image and answer any visible question."
    if image is not None:
        user = [{"type": "text", "text": user},
                {"type": "image_url", "image_url": {
                    "url": "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")}}]
    body = {"model": model, "messages": [{"role": "system", "content": SYSTEM}]
            + history + [{"role": "user", "content": user}],
            "stream": True, "max_completion_tokens": 1200}
    limit = MAX_REPLY - len("\n[Reply shortened]")
    sent = 0
    completed = False
    try:
        with requests.post(BASE + "/chat/completions",
                           headers={"Authorization": "Bearer " + key},
                           json=body, stream=True, timeout=(8, 35)) as res:
            if not res.ok:
                raise APIError(_error(res.status_code))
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
                        raise APIError("Groq returned an error during the response.")
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    text = ascii_text(delta.get("content") or "")
                except (ValueError, TypeError, AttributeError):
                    raise APIError("Invalid response from Groq.") from None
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
                raise APIError("Groq connection ended early.")
            if not sent and not cancel.is_set():
                raise APIError("The model returned no visible answer. Try again.")
    except requests.RequestException:
        raise APIError("Groq connection failed or timed out.") from None
