"""A gépen futó, OpenAI-kompatibilis helyi AI-szerverek felderítése (csak 127.0.0.1)."""
from __future__ import annotations

import json
import urllib.request

from .config import Config, Provider

LOCAL_SERVERS = (
    ("local-ollama", "Ollama (helyi)", "http://127.0.0.1:11434/v1"),
    ("local-lmstudio", "LM Studio (helyi)", "http://127.0.0.1:1234/v1"),
    ("local-llamacpp", "llama.cpp (helyi)", "http://127.0.0.1:8080/v1"),
    ("local-jan", "Jan (helyi)", "http://127.0.0.1:1337/v1"),
)
MAX_BYTES = 1_000_000


def list_models(base_url: str, timeout: float = 0.5) -> list[str]:
    """A /models végpont modellazonosítói; hiba esetén üres lista."""
    # proxy nélkül: a helyi kérés ne menjen ki a gépről
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(base_url.rstrip("/") + "/models", timeout=timeout) as resp:
            data = json.loads(resp.read(MAX_BYTES).decode("utf-8"))
        return [str(m["id"]) for m in data["data"] if isinstance(m, dict) and m.get("id")]
    except Exception:
        return []


def detect(servers=LOCAL_SERVERS) -> list[Provider]:
    found = []
    for name, label, base_url in servers:
        models = list_models(base_url)
        if not models:
            continue
        chat = [m for m in models if "embed" not in m.lower()]
        found.append(Provider(
            name=name, label=label, base_url=base_url, model=(chat or models)[0],
            models=models, keyless=True, tier="local", note="A saját gépeden fut.",
        ))
    return found


def refresh(cfg: Config, servers=LOCAL_SERVERS) -> int:
    """A config helyi szolgáltatóit a most futókra cseréli; visszaadja a darabszámot."""
    found = detect(servers)
    cfg.providers = [p for p in cfg.providers if not p.name.startswith("local-")] + found
    return len(found)
