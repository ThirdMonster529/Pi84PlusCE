"""Shared model capabilities and bounded calculator preferences."""
import struct

GPT = "openai/gpt-oss-120b"
QWEN = "qwen/qwen3.8-27b"
MODELS = (GPT, QWEN)
EFFORTS = ("none", "low", "medium", "high")
LIMITS = (512, 1024, 1536, 2048, 3072, 4096)
LENGTHS = ("concise", "balanced", "detailed")
DEFAULT = dict(model=GPT, reasoning_effort="low", max_completion_tokens=1024, response_length="balanced")
WIRE = struct.Struct("<BBHB")


def read(cfg):
    values = cfg.snapshot()
    model = values["model"] if values.get("provider","groq")=="groq" else values.get("provider_profiles",{}).get(values["provider"],{}).get("model","")
    effort = values.get("reasoning_effort", "low")
    if effort not in EFFORTS or (model != QWEN and effort == "none"):
        effort = "low"
    limit = values.get("max_completion_tokens", 1024)
    length = values.get("response_length", "balanced")
    return dict(model=model, reasoning_effort=effort,
                max_completion_tokens=limit if limit in LIMITS else 1024,
                response_length=length if length in LENGTHS else "balanced")


def encode(cfg):
    s = read(cfg)
    return WIRE.pack(MODELS.index(s["model"]) if s["model"] in MODELS and cfg.snapshot().get("provider","groq")=="groq" else 2,
                     EFFORTS.index(s["reasoning_effort"]), s["max_completion_tokens"],
                     LENGTHS.index(s["response_length"]))


def decode(payload):
    if len(payload) != WIRE.size:
        raise ValueError("Invalid preferences.")
    m, e, n, l = WIRE.unpack(payload)
    if m >= len(MODELS) or e >= len(EFFORTS) or n not in LIMITS or l >= len(LENGTHS) or (m == 0 and e == 0):
        raise ValueError("Invalid model or token setting.")
    return dict(model=MODELS[m], reasoning_effort=EFFORTS[e], max_completion_tokens=n, response_length=LENGTHS[l])
