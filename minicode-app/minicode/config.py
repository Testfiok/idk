"""Konfiguráció: szolgáltatói presetek, betöltés/mentés.

A presetek az awesome-free-ai-apis repó adataiból készültek (base URL, ingyenes
modellek, kulcs oldalak). A kulcsokat nem tároljuk a repóban: alapból
környezeti változókból olvassuk (pl. GROQ_API_KEY), de a config.json-ban
közvetlenül is megadhatók.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APP_DIR_NAME = ".minicode"

# Sorrend = failover sorrend. Az első olyan szolgáltatót használjuk, amelyiknek
# van kulcsa; ha 429/5xx/hálózati hiba jön, a következőre lépünk.
PRESETS: list[dict[str, Any]] = [
    {
        "name": "groq",
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "api_key_env": "GROQ_API_KEY",
        "model": "openai/gpt-oss-120b",
        "models": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
        "key_url": "https://console.groq.com/keys",
        "note": "Nagyon gyors, ingyenes, kártya nélkül",
    },
    {
        "name": "google",
        "label": "Google AI Studio",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "api_key_env": "GEMINI_API_KEY",
        "model": "gemini-3.8-flash",
        "models": ["gemini-3.8-flash", "gemini-3-flash-preview", "gemini-3.1-flash-lite"],
        "key_url": "https://aistudio.google.com/",
        "note": "Hosszú kontextus, képértés, kártya nélkül",
    },
    {
        "name": "openrouter",
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_env": "OPENROUTER_API_KEY",
        "model": "cohere/north-mini-code:free",
        "models": [
            "cohere/north-mini-code:free",
            "google/gemma-4-31b-it:free",
            "nvidia/nemotron-3.5-super-vl:free",
        ],
        "key_url": "https://openrouter.ai/settings/keys",
        "note": "Sok :free modell egy kulcs mögött (napi limit)",
    },
    {
        "name": "zai",
        "label": "Z.AI (GLM)",
        "base_url": "https://api.z.ai/api/paas/v4",
        "api_key_env": "ZAI_API_KEY",
        "model": "glm-4.7-flash",
        "models": ["glm-4.7-flash", "glm-4.5-flash", "glm-4.6v-flash"],
        "key_url": "https://z.ai/",
        "note": "GLM Flash modellek ingyen",
    },
    {
        "name": "nvidia",
        "label": "NVIDIA NIM",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "api_key_env": "NVIDIA_API_KEY",
        "model": "z-ai/glm-5.3-flash",
        "models": ["z-ai/glm-5.3-flash", "google/gemma-4-31b-it", "minimaxai/minimax-m3.1-flash"],
        "key_url": "https://build.nvidia.com/explore/discover",
        "note": "Nagy nyílt modellek, telefonos regisztráció",
    },
    {
        "name": "ovh",
        "label": "OVH AI Endpoints",
        "base_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
        "api_key_env": "OVH_AI_API_KEY",
        "model": "gpt-oss-120b",
        "models": ["gpt-oss-120b", "Qwen3.8-27B", "DeepSeek-V4.1-Flash-1017"],
        "key_url": "https://endpoints.ai.cloud.ovh.net/",
        "note": "EU-s hoszting, e-mailes regisztráció",
    },
]

APPROVAL_MODES = ("ask", "auto", "readonly")


@dataclass
class Provider:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    api_key: str = ""
    label: str = ""
    models: list[str] = field(default_factory=list)
    key_url: str = ""
    note: str = ""
    extra_headers: dict[str, str] = field(default_factory=dict)

    def key(self) -> str:
        """A használandó API-kulcs (környezeti változó vagy közvetlen érték)."""
        if self.api_key:
            return self.api_key
        if self.api_key_env:
            return os.environ.get(self.api_key_env, "")
        return ""

    def has_key(self) -> bool:
        return bool(self.key())

    def display(self) -> str:
        return self.label or self.name


@dataclass
class Config:
    providers: list[Provider] = field(default_factory=list)
    max_steps: int = 25
    approval: str = "ask"

    def available(self) -> list[Provider]:
        return [p for p in self.providers if p.has_key()]


def config_dir() -> Path:
    home = os.environ.get("MINICODE_HOME")
    if home:
        return Path(home)
    return Path.home() / APP_DIR_NAME


def config_path() -> Path:
    override = os.environ.get("MINICODE_CONFIG")
    if override:
        return Path(override)
    return config_dir() / "config.json"


def default_config() -> Config:
    providers = [
        Provider(
            name=preset["name"],
            label=preset["label"],
            base_url=preset["base_url"],
            api_key_env=preset["api_key_env"],
            model=preset["model"],
            models=list(preset["models"]),
            key_url=preset["key_url"],
            note=preset["note"],
        )
        for preset in PRESETS
    ]
    return Config(providers=providers)


def _provider_from_dict(data: dict[str, Any]) -> Provider:
    known = {f for f in Provider.__dataclass_fields__}
    return Provider(**{k: v for k, v in data.items() if k in known})


def load_config(path: Path | None = None) -> tuple[Config, bool]:
    """Betölti a configot. Ha nincs, létrehozza az alapértelmezettet.

    Visszatérés: (config, most_hoztuk_letre).
    """
    path = path or config_path()
    if not path.exists():
        cfg = default_config()
        save_config(cfg, path)
        return cfg, True
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Nem tudom olvasni a configot ({path}): {exc}")
    providers = [_provider_from_dict(p) for p in raw.get("providers", [])]
    cfg = Config(
        providers=providers,
        max_steps=int(raw.get("max_steps", 25)),
        approval=raw.get("approval", "ask"),
    )
    if cfg.approval not in APPROVAL_MODES:
        cfg.approval = "ask"
    return cfg, False


def save_config(cfg: Config, path: Path | None = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "providers": [asdict(p) for p in cfg.providers],
        "max_steps": cfg.max_steps,
        "approval": cfg.approval,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path
