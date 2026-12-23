"""Képgenerálás OpenAI-kompatibilis /images/generations végponton."""
from __future__ import annotations

import base64
import json
import urllib.request

from .config import Provider

MAX_IMAGE_BYTES = 20_000_000
SIGNATURES = (b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"GIF8")


def generate_image(provider: Provider, model: str, prompt: str, timeout: float = 180.0) -> bytes:
    headers = {"Content-Type": "application/json", "User-Agent": "minicode/0.4"}
    if provider.key():
        headers["Authorization"] = f"Bearer {provider.key()}"
    headers.update(provider.extra_headers or {})
    req = urllib.request.Request(
        provider.base_url.rstrip("/") + "/images/generations",
        data=json.dumps({"model": model, "prompt": prompt, "n": 1}).encode("utf-8"),
        headers=headers, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        item = json.loads(resp.read(MAX_IMAGE_BYTES * 2).decode("utf-8"))["data"][0]
    if item.get("b64_json"):
        image = base64.b64decode(item["b64_json"])
    else:
        url = str(item.get("url") or "")
        if not url.startswith("https://"):
            raise ValueError("a válaszban nincs b64_json vagy https kép-URL")
        # a kulcsot a letöltéshez nem küldjük tovább
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            image = resp.read(MAX_IMAGE_BYTES + 1)
    if len(image) > MAX_IMAGE_BYTES or not image.startswith(SIGNATURES):
        raise ValueError("a válasz nem kép, vagy túl nagy")
    return image
