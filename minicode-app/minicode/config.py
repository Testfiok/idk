"""Konfiguráció: szolgáltatói katalógus, beállítások betöltése/mentése.

A szolgáltatók a `catalog.json` fájlból jönnek, amely az awesome-free-ai-apis repó
adataiból készült (base URL, ingyenes modellek, kulcs oldalak). Mind a 89 listázott
szolgáltató bekerül a configba; az OpenAI-kompatibilis base URL-lel rendelkezők
(82 db) használhatók közvetlenül, a maradék a listában tájékoztatásul szerepel.

A kulcsokat nem tároljuk a repóban: alapból környezeti változókból olvassuk
(pl. GROQ_API_KEY), de a config.json-ban közvetlenül is megadhatók
(az asztali app ezt teszi, amikor a beállításokban megadod a kulcsot).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APP_DIR_NAME = ".minicode"
CATALOG_PATH = Path(__file__).with_name("catalog.json")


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
    tier: str = ""
    keyless: bool = False  # kulcs (és regisztráció) nélkül is használható

    def key(self) -> str:
        """A használandó API-kulcs (közvetlen érték vagy környezeti változó)."""
        if self.api_key:
            return self.api_key
        if self.api_key_env:
            return os.environ.get(self.api_key_env, "")
        return ""

    def has_key(self) -> bool:
        """Van-e beállított API-kulcsa."""
        return bool(self.key())

    def display(self) -> str:
        return self.label or self.name


@dataclass
class Config:
    providers: list[Provider] = field(default_factory=list)
    max_steps: int = 25
    approval: str = "ask"
    # Az asztali appban utoljára választott munkakönyvtár (a következő indításkor ezt nyitja meg).
    last_root: str = ""
    # Saját utasítások, a rendszerprompt végére kerülnek.
    extra_instructions: str = ""
    # Képgenerálás (OpenAI-kompatibilis /images/generations): szolgáltató azonosító + modell.
    image_provider: str = ""
    image_model: str = ""

    def available(self) -> list[Provider]:
        return [p for p in self.providers if p.has_key()]


def load_catalog() -> list[dict[str, Any]]:
    """A catalog.json szolgáltatói (ha valamiért hiányzik, üres lista)."""
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    providers = data.get("providers")
    return providers if isinstance(providers, list) else []


def _note_for(entry: dict[str, Any]) -> str:
    if entry.get("default_note"):
        return str(entry["default_note"])
    parts = []
    if entry.get("tier_label"):
        parts.append(str(entry["tier_label"]))
    for key in ("free_offer", "quota"):
        value = str(entry.get(key) or "").strip()
        if value:
            parts.append(value)
            break
    return " · ".join(parts)[:160]


def _presets_from_catalog() -> list[dict[str, Any]]:
    presets: list[dict[str, Any]] = []
    for entry in load_catalog():
        if not entry.get("usable") or not entry.get("base_url"):
            continue
        models = list(entry.get("models") or [])
        presets.append(
            {
                "name": entry["id"],
                "label": entry.get("label") or entry["id"],
                "base_url": entry["base_url"],
                "api_key_env": entry.get("env") or "",
                "model": entry.get("default_model") or (models[0] if models else ""),
                "models": models,
                "key_url": entry.get("key_url") or "",
                "note": _note_for(entry),
                "tier": entry.get("tier") or "",
                "keyless": bool(entry.get("keyless")),
            }
        )
    return presets


# Sorrend = failover sorrend. Az első olyan szolgáltatót használjuk, amelyiknek
# van kulcsa (vagy kulcs nélkül használható); ha 429/5xx/hálózati hiba jön, a következőre lépünk.
# A katalógus az awesome-free-ai-apis repóból generálódik (build/gen_catalog.py).
PRESETS: list[dict[str, Any]] = _presets_from_catalog()

APPROVAL_MODES = ("ask", "auto", "readonly")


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


def _provider_from_preset(preset: dict[str, Any]) -> Provider:
    return Provider(
        name=preset["name"],
        label=preset.get("label") or preset["name"],
        base_url=preset["base_url"],
        api_key_env=preset.get("api_key_env") or "",
        model=preset.get("model") or "",
        models=list(preset.get("models") or []),
        key_url=preset.get("key_url") or "",
        note=preset.get("note") or "",
        tier=preset.get("tier") or "",
        keyless=bool(preset.get("keyless")),
    )


def default_config() -> Config:
    return Config(providers=[_provider_from_preset(preset) for preset in PRESETS])


def _provider_from_dict(data: dict[str, Any]) -> Provider:
    known = {f for f in Provider.__dataclass_fields__}
    return Provider(**{k: v for k, v in data.items() if k in known})


def _merge_catalog(cfg: Config) -> bool:
    """A régebbi configokból hiányzó új szolgáltatók felvétele. Visszaadja: változott-e."""
    have = {p.name for p in cfg.providers}
    changed = False
    for preset in PRESETS:
        if preset["name"] in have:
            continue
        cfg.providers.append(_provider_from_preset(preset))
        changed = True
    return changed


def load_config(path: Path | None = None) -> tuple[Config, bool]:
    """Betölti a configot. Ha nincs, létrehozza az alapértelmezettet.

    Visszatérés: (config, most hoztuk létre).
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
        last_root=str(raw.get("last_root") or ""),
        extra_instructions=str(raw.get("extra_instructions") or ""),
        image_provider=str(raw.get("image_provider") or ""),
        image_model=str(raw.get("image_model") or ""),
    )
    if cfg.approval not in APPROVAL_MODES:
        cfg.approval = "ask"
    if _merge_catalog(cfg):
        try:
            save_config(cfg, path)
        except OSError:
            pass
    return cfg, False


def save_config(cfg: Config, path: Path | None = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        # a helyben felismert szerverek minden induláskor újra felderítődnek, nem mentjük őket
        "providers": [asdict(p) for p in cfg.providers if not p.name.startswith("local-")],
        "max_steps": cfg.max_steps,
        "approval": cfg.approval,
        "last_root": cfg.last_root,
        "extra_instructions": cfg.extra_instructions,
        "image_provider": cfg.image_provider,
        "image_model": cfg.image_model,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path
