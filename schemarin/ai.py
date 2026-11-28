"""
schemarin.ai — OpenAI-Compatible AI Assistant for Epistemic Note Management.

Features:
- Configurable credentials & endpoints via 5-tier resolution (CLI > Env > Config > Defaults).
- Zero-dependency HTTP transport using Python standard library `urllib.request`.
- Resilient structured JSON parser (`parse_ai_json`) supporting markdown fences and LLM chatter.
- Epistemic note summarization (`summarize_note`) capturing empirical claims, hypotheses, and status.
- Epistemic note organization & tagging (`organize_note`) with 9 typologies and vocabulary conditioning.
- Graceful offline & error degradation via `LocalHeuristicAssistant`.
- CLI subcommand handlers: `run_ai_summarize`, `run_ai_organize`, `run_ai_config`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import difflib
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any
import time
import urllib.error
from urllib.parse import urlparse
import urllib.request

try:
    import yaml
except ImportError:
    yaml = None  # Fallback regex parser implemented below

try:
    from schemarin.history import _atomic_write_text
    from schemarin.model import (
        CLAIM_LINE,
        TAG,
        Claim,
        Note,
        Vault,
        _managed_frontmatter_fields,
        _stat_created_ts,
        _strip_markdown_code,
        load_vault,
        normalize_nfc,
        parse_note_content,
        render_note_markdown,
    )
except ImportError:
    from history import _atomic_write_text
    from model import (
        CLAIM_LINE,
        TAG,
        Claim,
        Note,
        Vault,
        _managed_frontmatter_fields,
        _stat_created_ts,
        _strip_markdown_code,
        load_vault,
        normalize_nfc,
        parse_note_content,
        render_note_markdown,
    )


# ==============================================================================
# 1. Configuration & Security (API Key Masking & 5-Tier Precedence)
# ==============================================================================

def mask_api_key(key: str | None) -> str:
    """Mask an API key for safe display and logging (e.g. sk-...7766 or ***)."""
    if not key:
        return ""
    k = str(key).strip()
    if not k:
        return ""
    if k.startswith("sk-"):
        if len(k) >= 12:
            return f"sk-***{k[-4:]}"
        return "sk-***"
    if len(k) > 6:
        return f"***{k[-4:]}"
    return "***"


def _extract_http_error_detail(exc: urllib.error.HTTPError) -> str:
    """Read a concise error detail from an HTTP error payload without failing."""
    cached = getattr(exc, "_schemarin_detail", None)
    if isinstance(cached, str) and cached:
        return cached
    fallback = f"HTTP {exc.code}: {exc.reason}"
    try:
        raw_bytes = exc.read(2048) if hasattr(exc, "read") else b""
        raw = raw_bytes.decode("utf-8", errors="replace").strip() if raw_bytes else ""
        if not raw:
            setattr(exc, "_schemarin_detail", fallback)
            return fallback
        try:
            payload = json.loads(raw)
        except Exception:
            snippet = re.sub(r"\s+", " ", raw)[:160]
            detail_str = f"HTTP {exc.code}: {snippet}"
            setattr(exc, "_schemarin_detail", detail_str)
            return detail_str
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            payload = payload[0]
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict) and err.get("message"):
                detail_str = f"HTTP {exc.code}: {str(err['message']).strip()[:200]}"
                setattr(exc, "_schemarin_detail", detail_str)
                return detail_str
            if isinstance(err, str) and err.strip():
                detail_str = f"HTTP {exc.code}: {err.strip()[:200]}"
                setattr(exc, "_schemarin_detail", detail_str)
                return detail_str
            for k in ("message", "detail"):
                if payload.get(k):
                    detail_str = f"HTTP {exc.code}: {str(payload[k]).strip()[:200]}"
                    setattr(exc, "_schemarin_detail", detail_str)
                    return detail_str
    except Exception:
        pass
    setattr(exc, "_schemarin_detail", fallback)
    return fallback


def _is_local_ai_url(base_url: str) -> bool:
    """Return True if base_url targets a loopback/local AI server."""
    raw = (base_url or "").strip()
    if not raw:
        return False
    try:
        from urllib.parse import urlparse

        host = (urlparse(raw).hostname or "").strip().lower()
    except Exception:
        host = ""
    return host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def _resolve_provider_env_key(
    base_url: str,
    provider: str = "",
    *,
    allow_generic_fallback: bool = True,
) -> str:
    """Resolve provider-specific API key environment variable when profile key is omitted."""
    low_url = (base_url or "").lower()
    low_prov = (provider or "").strip().lower()
    if "generativelanguage.googleapis.com" in low_url or low_prov == "gemini":
        return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if "anthropic.com" in low_url or low_prov == "anthropic":
        return os.environ.get("ANTHROPIC_API_KEY") or ""
    if "openrouter.ai" in low_url or low_prov == "openrouter":
        return os.environ.get("OPENROUTER_API_KEY") or ""
    if "deepseek.com" in low_url or low_prov == "deepseek":
        return os.environ.get("DEEPSEEK_API_KEY") or ""
    if "groq.com" in low_url or low_prov == "groq":
        return os.environ.get("GROQ_API_KEY") or ""
    if "openai.com" in low_url or low_prov == "openai":
        return os.environ.get("OPENAI_API_KEY") or os.environ.get("SCHEMARIN_AI_KEY") or ""
    if low_prov in ("ollama", "lmstudio") or _is_local_ai_url(low_url):
        if allow_generic_fallback:
            return os.environ.get("OPENAI_API_KEY") or os.environ.get("SCHEMARIN_AI_KEY") or ""
        return ""
    if allow_generic_fallback:
        return os.environ.get("OPENAI_API_KEY") or os.environ.get("SCHEMARIN_AI_KEY") or ""
    return ""


REASONING_EFFORT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("", "Default (Provider)"),
    ("none", "Off (No Reasoning)"),
    ("low", "Low"),
    ("medium", "Medium"),
    ("high", "High"),
)


def normalize_reasoning_effort(raw: Any) -> str:
    """Normalize reasoning / thinking effort selector values."""
    text = "" if raw is None else str(raw)
    val = text.strip().lower()
    if val in ("off", "false", "disabled", "0"):
        return "none"
    return val if val in ("none", "low", "medium", "high") else ""


@dataclass
class AIConfig:
    """Configuration for OpenAI-compatible LLM endpoints."""
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    timeout: float = 30.0
    max_retries: int = 2
    fallback_to_heuristic: bool = True
    temperature: float | None = None
    max_tokens: int | None = None
    embedding_model: str = ""
    embedding_base_url: str = ""
    reasoning_effort: str = ""

    def __repr__(self) -> str:
        masked = mask_api_key(self.api_key)
        return (
            f"AIConfig(api_key={masked!r}, base_url={self.base_url!r}, "
            f"model={self.model!r}, timeout={self.timeout}, "
            f"max_retries={self.max_retries}, fallback_to_heuristic={self.fallback_to_heuristic}, "
            f"temperature={self.temperature}, max_tokens={self.max_tokens}, "
            f"reasoning_effort={self.reasoning_effort!r}, "
            f"embedding_model={self.embedding_model!r})"
        )


# Ordered: Cloud/Remote presets A-Z (requires_key=True) -> Local presets A-Z -> Custom
PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "anthropic": {
        "label": "Anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "",
        "requires_key": True,
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "",
        "requires_key": True,
    },
    "gemini": {
        "label": "Gemini (Google AI)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "",
        "requires_key": True,
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "",
        "requires_key": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "",
        "requires_key": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "",
        "requires_key": True,
    },
    "lmstudio": {
        "label": "LM Studio (Local)",
        "base_url": "http://localhost:1234/v1",
        "default_model": "",
        "requires_key": False,
    },
    "ollama": {
        "label": "Ollama (Local)",
        "base_url": "http://localhost:11434/v1",
        "default_model": "",
        "requires_key": False,
    },
    "custom": {
        "label": "Custom OpenAI-Compatible",
        "base_url": "https://api.openai.com/v1",
        "default_model": "",
        "requires_key": True,
    },
}

DEFAULT_PROFILES_PATH = Path.home() / ".schemarin" / "profiles.json"


def _get_profiles_path(profiles_path: str | Path | None = None) -> Path:
    if profiles_path is not None:
        return Path(profiles_path)
    env_p = os.environ.get("SCHEMARIN_PROFILES_PATH")
    if env_p:
        return Path(env_p)
    return DEFAULT_PROFILES_PATH


def _is_local_endpoint(base_url: str | None) -> bool:
    """Return True when base_url targets a local loopback LLM server (Ollama/LM Studio/vLLM)."""
    if not base_url:
        return False
    raw = base_url.strip()
    if "://" not in raw:
        raw = f"http://{raw}"
    try:
        host = (urlparse(raw).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local")


def slugify_profile_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "profile"


@dataclass
class AIProfile:
    """Named provider configuration profile stored outside vault git repos (~/.schemarin/profiles.json)."""
    id: str
    name: str
    provider: str = "openai"
    base_url: str = "https://api.openai.com/v1"
    model: str = ""
    api_key: str = ""
    timeout: float = 30.0
    max_retries: int = 2
    fallback_to_heuristic: bool = False
    temperature: float = 0.2
    max_tokens: int = 4096
    embedding_model: str = ""
    embedding_base_url: str = ""
    reasoning_effort: str = ""

    def __repr__(self) -> str:
        return (
            f"AIProfile(id={self.id!r}, name={self.name!r}, provider={self.provider!r}, "
            f"base_url={self.base_url!r}, model={self.model!r}, api_key={mask_api_key(self.api_key)!r}, "
            f"temperature={self.temperature}, max_tokens={self.max_tokens}, "
            f"reasoning_effort={self.reasoning_effort!r}, "
            f"embedding_model={self.embedding_model!r})"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "base_url": self.base_url,
            "model": self.model,
            "api_key": self.api_key,
            "timeout": self.timeout,
            "max_retries": self.max_retries,
            "fallback_to_heuristic": self.fallback_to_heuristic,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "reasoning_effort": self.reasoning_effort,
            "embedding_model": self.embedding_model,
            "embedding_base_url": self.embedding_base_url,
        }

    @classmethod
    def from_dict(cls, pid: str, data: dict[str, Any]) -> "AIProfile":
        def _safe_float(val: Any, default: float) -> float:
            try:
                return default if val is None or val == "" else float(val)
            except (TypeError, ValueError):
                return default

        def _safe_int(val: Any, default: int) -> int:
            try:
                return default if val is None or val == "" else int(val)
            except (TypeError, ValueError):
                return default

        return cls(
            id=str(data.get("id") or pid),
            name=str(data.get("name") or pid),
            provider=str(data.get("provider") or "custom"),
            base_url=str(data.get("base_url") or "https://api.openai.com/v1"),
            model=str(data.get("model") or ""),
            api_key=str(data.get("api_key") or ""),
            timeout=_safe_float(data.get("timeout"), 30.0),
            max_retries=_safe_int(data.get("max_retries"), 2),
            fallback_to_heuristic=bool(data.get("fallback_to_heuristic", False)),
            temperature=_safe_float(data.get("temperature"), 0.2),
            max_tokens=_safe_int(data.get("max_tokens"), 4096),
            embedding_model=str(data.get("embedding_model") or ""),
            embedding_base_url=str(data.get("embedding_base_url") or ""),
            reasoning_effort=normalize_reasoning_effort(data.get("reasoning_effort", "")),
        )


def load_profiles_store(profiles_path: str | Path | None = None) -> tuple[str, dict[str, AIProfile]]:
    """Load `(active_profile_id, profiles_dict)` from disk without mutating or crashing on errors."""
    path = _get_profiles_path(profiles_path)
    if not path.exists() or not path.is_file():
        return "auto", {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return "auto", {}
        active = str(raw.get("active_profile") or "auto")
        profs_raw = raw.get("profiles") or {}
        profiles: dict[str, AIProfile] = {}
        if isinstance(profs_raw, dict):
            for pid, pdata in profs_raw.items():
                if isinstance(pdata, dict):
                    try:
                        profiles[str(pid)] = AIProfile.from_dict(str(pid), pdata)
                    except Exception:
                        continue
        if active != "auto" and active not in profiles:
            active = "auto"
        return active, profiles
    except Exception:
        return "auto", {}


def save_profiles_store(
    active_profile: str,
    profiles: dict[str, AIProfile],
    profiles_path: str | Path | None = None,
) -> Path:
    """Persist user AI profiles cleanly in home config with restrictive permissions on POSIX."""
    path = _get_profiles_path(profiles_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(existing, dict):
                raise ValueError("profiles store root must be JSON object")
        except Exception:
            backup = path.with_name(f"{path.name}.bak")
            try:
                backup.write_bytes(path.read_bytes())
            except OSError:
                pass
    payload = {
        "active_profile": active_profile,
        "profiles": {pid: prof.to_dict() for pid, prof in profiles.items()},
    }
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def upsert_profile(
    profile: AIProfile,
    activate: bool = True,
    profiles_path: str | Path | None = None,
) -> Path:
    active, profiles = load_profiles_store(profiles_path)
    profiles[profile.id] = profile
    if activate:
        active = profile.id
    return save_profiles_store(active, profiles, profiles_path)


def set_active_profile(profile_id: str, profiles_path: str | Path | None = None) -> Path:
    _, profiles = load_profiles_store(profiles_path)
    active = profile_id if (profile_id == "auto" or profile_id in profiles) else "auto"
    return save_profiles_store(active, profiles, profiles_path)


def delete_profile(profile_id: str, profiles_path: str | Path | None = None) -> Path:
    active, profiles = load_profiles_store(profiles_path)
    profiles.pop(profile_id, None)
    if active == profile_id:
        active = "auto"
    return save_profiles_store(active, profiles, profiles_path)


def _load_vault_ai_config(vault_path: Path) -> dict[str, Any]:
    """Extract `ai:` section from .schemarin/config.yaml or .vault/config.yaml."""
    cfg_candidates = [
        vault_path / ".schemarin" / "config.yaml",
        vault_path / ".vault" / "config.yaml",
        vault_path / "config.yaml",
    ]
    for p in cfg_candidates:
        if p.exists() and p.is_file():
            try:
                content = p.read_text(encoding="utf-8")
                if yaml is not None:
                    parsed = yaml.safe_load(content)
                    if isinstance(parsed, dict) and "ai" in parsed and isinstance(parsed["ai"], dict):
                        return parsed["ai"]
                # Fallback parser if PyYAML is not present or returns None
                ai_block: dict[str, Any] = {}
                in_ai = False
                for line in content.splitlines():
                    if re.match(r"^ai\s*:", line):
                        in_ai = True
                        continue
                    if in_ai:
                        if re.match(r"^[^\s#]", line):  # Unindented line ends block
                            break
                        m = re.match(r"^\s+([a-zA-Z0-9_]+)\s*:\s*(.*)$", line)
                        if m:
                            k, v = m.group(1), m.group(2).strip()
                            v_clean = v.strip("\"'")
                            if v_clean.lower() == "true":
                                ai_block[k] = True
                            elif v_clean.lower() == "false":
                                ai_block[k] = False
                            else:
                                try:
                                    if "." in v_clean:
                                        ai_block[k] = float(v_clean)
                                    else:
                                        ai_block[k] = int(v_clean)
                                except ValueError:
                                    ai_block[k] = v_clean
                if ai_block:
                    return ai_block
            except Exception:
                continue
    return {}


def resolve_ai_config(
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    fallback_to_heuristic: bool | None = None,
    vault_path: str | Path | None = None,
    profile_id: str | None = None,
    profiles_path: str | Path | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    embedding_model: str | None = None,
    embedding_base_url: str | None = None,
    reasoning_effort: str | None = None,
) -> AIConfig:
    """Resolve AI configuration following 6-tier precedence:

    1. Explicit function arguments (CLI flags).
    2. Selected named profile (`~/.schemarin/profiles.json`, unless active == 'auto').
    3. Environment variables (OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL).
    4. Vault configuration file (.schemarin/config.yaml under `ai:`).
    5. Default values (https://api.openai.com/v1, gpt-4o-mini, 30.0s).
    """
    cfg, _, _ = resolve_active_profile_info(
        api_key=api_key,
        base_url=base_url,
        model=model,
        timeout=timeout,
        max_retries=max_retries,
        fallback_to_heuristic=fallback_to_heuristic,
        vault_path=vault_path,
        profile_id=profile_id,
        profiles_path=profiles_path,
        temperature=temperature,
        max_tokens=max_tokens,
        embedding_model=embedding_model,
        embedding_base_url=embedding_base_url,
        reasoning_effort=reasoning_effort,
    )
    return cfg


def resolve_active_profile_info(
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    fallback_to_heuristic: bool | None = None,
    vault_path: str | Path | None = None,
    profile_id: str | None = None,
    profiles_path: str | Path | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    embedding_model: str | None = None,
    embedding_base_url: str | None = None,
    reasoning_effort: str | None = None,
) -> tuple[AIConfig, str, str]:
    """Resolve `(AIConfig, active_profile_id, active_profile_name)` cleanly."""
    # Base defaults
    resolved_key = ""
    resolved_url = "https://api.openai.com/v1"
    resolved_model = "gpt-4o-mini"
    resolved_timeout = 30.0
    resolved_retries = 2
    resolved_fallback = True
    resolved_temp: float | None = None
    resolved_max_tokens: int | None = None
    resolved_embed_model = ""
    resolved_embed_url = ""
    resolved_reasoning = ""
    resolved_prof_id = "auto"
    resolved_prof_name = "Auto (Env / Vault)"
    resolved_provider = ""

    # 4. Load from vault config.yaml if present
    v_path = Path(vault_path) if vault_path else None
    if v_path is not None:
        ai_cfg = _load_vault_ai_config(v_path)
        if "api_key" in ai_cfg and ai_cfg["api_key"] is not None:
            resolved_key = str(ai_cfg["api_key"])
        if "base_url" in ai_cfg and ai_cfg["base_url"]:
            resolved_url = str(ai_cfg["base_url"])
        if "model" in ai_cfg and ai_cfg["model"]:
            resolved_model = str(ai_cfg["model"])
        if "timeout" in ai_cfg and ai_cfg["timeout"] is not None:
            resolved_timeout = float(ai_cfg["timeout"])
        if "max_retries" in ai_cfg and ai_cfg["max_retries"] is not None:
            resolved_retries = int(ai_cfg["max_retries"])
        if "fallback_to_heuristic" in ai_cfg and ai_cfg["fallback_to_heuristic"] is not None:
            resolved_fallback = bool(ai_cfg["fallback_to_heuristic"])
        if "temperature" in ai_cfg and ai_cfg["temperature"] is not None:
            resolved_temp = float(ai_cfg["temperature"])
        if "max_tokens" in ai_cfg and ai_cfg["max_tokens"] is not None:
            resolved_max_tokens = int(ai_cfg["max_tokens"])
        if "embedding_model" in ai_cfg and ai_cfg["embedding_model"] is not None:
            resolved_embed_model = str(ai_cfg["embedding_model"]).strip()
        if "embedding_base_url" in ai_cfg and ai_cfg["embedding_base_url"] is not None:
            resolved_embed_url = str(ai_cfg["embedding_base_url"]).strip()
        if "reasoning_effort" in ai_cfg and ai_cfg["reasoning_effort"] is not None:
            resolved_reasoning = normalize_reasoning_effort(ai_cfg["reasoning_effort"])

    # 3. Environment variables override config file
    env_url = os.environ.get("OPENAI_BASE_URL") or os.environ.get("SCHEMARIN_AI_BASE_URL")
    if env_url is not None and env_url.strip():
        resolved_url = env_url.strip()

    prov_env_key = _resolve_provider_env_key(resolved_url, resolved_provider, allow_generic_fallback=False)
    if prov_env_key:
        resolved_key = prov_env_key
    elif env_url is not None or not _is_local_ai_url(resolved_url):
        generic_env_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("SCHEMARIN_AI_KEY")
        if generic_env_key:
            resolved_key = generic_env_key
    elif os.environ.get("SCHEMARIN_AI_KEY"):
        resolved_key = os.environ["SCHEMARIN_AI_KEY"]

    env_model = os.environ.get("OPENAI_MODEL") or os.environ.get("SCHEMARIN_AI_MODEL")
    if env_model is not None:
        resolved_model = env_model

    env_embed_model = os.environ.get("SCHEMARIN_EMBED_MODEL")
    if env_embed_model is not None:
        resolved_embed_model = env_embed_model.strip()

    env_embed_url = os.environ.get("SCHEMARIN_EMBED_URL")
    if env_embed_url is not None:
        resolved_embed_url = env_embed_url.strip()

    env_reasoning = os.environ.get("SCHEMARIN_AI_REASONING") or os.environ.get("OPENAI_REASONING_EFFORT")
    if env_reasoning is not None:
        resolved_reasoning = normalize_reasoning_effort(env_reasoning)

    # 2. Active saved user profile (when explicitly selected, not 'auto')
    store_active, profiles = load_profiles_store(profiles_path)
    chosen_id = profile_id if profile_id is not None else store_active
    if chosen_id != "auto" and chosen_id in profiles:
        prof = profiles[chosen_id]
        resolved_prof_id = prof.id
        resolved_prof_name = prof.name
        resolved_provider = getattr(prof, "provider", "") or ""
        resolved_key = prof.api_key
        resolved_url = prof.base_url or "https://api.openai.com/v1"
        resolved_model = prof.model
        resolved_timeout = prof.timeout
        resolved_retries = prof.max_retries
        resolved_fallback = prof.fallback_to_heuristic
        resolved_temp = prof.temperature
        resolved_max_tokens = prof.max_tokens
        resolved_embed_model = (getattr(prof, "embedding_model", "") or "").strip()
        resolved_embed_url = (getattr(prof, "embedding_base_url", "") or "").strip()
        resolved_reasoning = normalize_reasoning_effort(getattr(prof, "reasoning_effort", ""))
        if not resolved_key:
            resolved_key = _resolve_provider_env_key(
                resolved_url,
                resolved_provider,
                allow_generic_fallback=False,
            )

    # 1. Explicit arguments override everything
    prev_url = resolved_url
    if base_url is not None:
        resolved_url = base_url
        resolved_provider = ""
        if api_key is None and chosen_id != "auto" and base_url != prev_url:
            resolved_key = ""
    if api_key is not None:
        resolved_key = api_key
    if model is not None:
        resolved_model = model
    if timeout is not None:
        resolved_timeout = timeout
    if max_retries is not None:
        resolved_retries = max_retries
    if fallback_to_heuristic is not None:
        resolved_fallback = fallback_to_heuristic
    if temperature is not None:
        resolved_temp = temperature
    if max_tokens is not None:
        resolved_max_tokens = max_tokens
    if embedding_model is not None:
        resolved_embed_model = embedding_model.strip()
    if embedding_base_url is not None:
        resolved_embed_url = embedding_base_url.strip()
    if reasoning_effort is not None:
        resolved_reasoning = normalize_reasoning_effort(reasoning_effort)

    if api_key is None and not resolved_key:
        allow_gen = (chosen_id == "auto" or base_url is not None) and not _is_local_ai_url(resolved_url)
        resolved_key = _resolve_provider_env_key(
            resolved_url,
            resolved_provider,
            allow_generic_fallback=allow_gen,
        )

    cfg = AIConfig(
        api_key=resolved_key,
        base_url=resolved_url,
        model=resolved_model,
        timeout=resolved_timeout,
        max_retries=resolved_retries,
        fallback_to_heuristic=resolved_fallback,
        temperature=resolved_temp,
        max_tokens=resolved_max_tokens,
        embedding_model=resolved_embed_model,
        embedding_base_url=resolved_embed_url,
        reasoning_effort=resolved_reasoning,
    )
    return cfg, resolved_prof_id, resolved_prof_name


_MODEL_TOKEN_MAP: dict[str, str] = {
    "gpt": "GPT",
    "llm": "LLM",
    "vl": "VL",
    "ai": "AI",
    "openai": "OpenAI",
    "deepseek": "DeepSeek",
    "qwen": "Qwen",
    "llama": "Llama",
    "gemini": "Gemini",
    "claude": "Claude",
    "mistral": "Mistral",
    "mixtral": "Mixtral",
    "gemma": "Gemma",
    "phi": "Phi",
    "grok": "Grok",
    "o1": "o1",
    "o3": "o3",
    "o4": "o4",
    "r1": "R1",
    "v2": "v2",
    "v3": "v3",
}


def format_model_display_name(model_id: str | None) -> str:
    """Convert raw model codename IDs into clean human-readable display names."""
    raw = (model_id or "").strip()
    if not raw:
        return "no model"
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1].strip()
    if not raw:
        return "no model"

    # Separate model name and trailing version when glued (e.g. llama3.2 -> llama 3.2, qwen2.5 -> qwen 2.5)
    normalized = re.sub(r"([a-zA-Z]{3,})(\d+(?:\.\d+)?)", r"\1 \2", raw)
    parts = [p for p in re.split(r"[-_:\s]+", normalized) if p]
    if not parts:
        return "no model"

    out: list[str] = []
    for tok in parts:
        low = tok.lower()
        if low in _MODEL_TOKEN_MAP:
            out.append(_MODEL_TOKEN_MAP[low])
        elif re.fullmatch(r"\d+(?:\.\d+)?[bm]", low):
            out.append(tok.upper())
        elif re.fullmatch(r"\d+[ox]", low):
            out.append(low)
        elif re.fullmatch(r"\d+(?:\.\d+)*", tok):
            out.append(tok)
        else:
            out.append(tok[:1].upper() + tok[1:].lower())
    return " ".join(out)


def describe_ai_mode(
    config: AIConfig,
    active_profile_name: str = "",
) -> tuple[str, str]:
    """Return `(mode, short_label)` where mode in {'cloud', 'local', 'offline'}."""
    model_raw = (config.model or "").strip()
    if not model_raw:
        return "offline", "no model"
    if _is_local_endpoint(config.base_url):
        return "local", format_model_display_name(model_raw)
    if config.api_key and config.api_key.strip():
        return "cloud", format_model_display_name(model_raw)
    return "offline", "no model"


def _extract_choice_content(resp: dict[str, Any]) -> str:
    """Extract assistant text from choices[0], falling back to reasoning fields when content is empty."""
    choices = resp.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    msg = choices[0].get("message")
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if isinstance(blk, dict) and blk.get("text"):
                parts.append(str(blk["text"]))
            elif isinstance(blk, str):
                parts.append(blk)
        content = "".join(parts)
    text = str(content or "").strip()
    if text:
        return text
    for key in ("reasoning_content", "reasoning"):
        alt = str(msg.get(key) or "").strip()
        if alt:
            return alt
    return ""


def test_ai_connection(config: AIConfig) -> tuple[bool, str]:
    """Perform a minimal non-destructive connection test against an OpenAI-compatible endpoint."""
    if not (config.model or "").strip():
        return False, "Model ID is required."
    if not config.api_key and not _is_local_endpoint(config.base_url):
        return False, "No API key set for remote endpoint."
    client = OpenAICompatibleClient(config)
    try:
        test_max = min(config.max_tokens, 512) if (config.max_tokens and config.max_tokens > 0) else 512
        resp = client.chat_completion(
            [{"role": "user", "content": "Reply with OK"}],
            temperature=0.0,
            json_mode=False,
            max_tokens=test_max,
        )
        choices = resp.get("choices") or []
        if not choices:
            return False, "Connected, but endpoint returned empty choices."
        first = choices[0] if isinstance(choices[0], dict) else {}
        content = _extract_choice_content(resp)
        if not content and first.get("finish_reason") == "length":
            return True, (
                f"Connected ({config.model}), but reply hit token limit — raise Max Tokens or set Reasoning to Low/Off."
            )
        return True, f"Connected cleanly ({config.model})"
    except urllib.error.HTTPError as exc:
        return False, _extract_http_error_detail(exc)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
        return False, f"Connection failed: {exc}"


def fetch_provider_models(config: AIConfig) -> tuple[bool, list[str], str]:
    """Query live model IDs from an OpenAI-compatible, Gemini, Ollama, or Anthropic endpoint."""
    base = (config.base_url or "").strip()
    if not base:
        return False, [], "Base URL is required to fetch models."
    if not config.api_key and not _is_local_endpoint(base):
        return False, [], "No API key set for remote endpoint."
    client = OpenAICompatibleClient(config)
    try:
        models = client.list_models()
        if not models:
            return False, [], "Endpoint returned an empty model list."
        return True, models, f"Fetched {len(models)} live model(s)."
    except urllib.error.HTTPError as exc:
        return False, [], _extract_http_error_detail(exc)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
        return False, [], f"Fetch failed: {exc}"


# ==============================================================================
# 2. Defensive JSON Parser (`parse_ai_json`)
# ==============================================================================

def parse_ai_json(raw_text: str) -> dict[str, Any]:
    """Robustly parse JSON from LLM output handling fences, embedded markdown code blocks, and trailing commas."""
    if not raw_text or not isinstance(raw_text, str):
        return {"error": "Empty or non-string response", "raw_content": str(raw_text)}

    text = raw_text.strip()
    stripped_think = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    if stripped_think:
        text = stripped_think

    # Strategy 1: Direct JSON parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
        return {"result": parsed, "raw_content": text}
    except Exception:
        pass

    decoder = json.JSONDecoder()

    def _scan_raw_decode(snippet: str) -> dict[str, Any] | None:
        for m in re.finditer(r"\{", snippet):
            try:
                obj, _ = decoder.raw_decode(snippet, m.start())
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
        return None

    # Strategy 2: Prefer JSON inside line-anchored markdown code fence (ignores ``` inside JSON strings)
    fence_open = re.search(r"(?m)^[ \t]*```(?:json)?[ \t]*\r?\n", text, re.IGNORECASE)
    if fence_open:
        rest = text[fence_open.end():]
        parsed_obj = _scan_raw_decode(rest)
        if parsed_obj is not None:
            return parsed_obj
        # Greedy match to the LAST standalone closing fence in rest, then clean trailing commas
        fence_close = None
        for fc in re.finditer(r"(?m)^[ \t]*```[ \t]*$", rest):
            fence_close = fc
        fenced_body = rest[:fence_close.start()].strip() if fence_close else rest.strip()
        cleaned_fenced = re.sub(r",\s*([\]}])", r"\1", fenced_body)
        parsed_obj = _scan_raw_decode(cleaned_fenced)
        if parsed_obj is not None:
            return parsed_obj

    # Strategy 3: Scan all '{' positions anywhere in text via raw_decode
    parsed_obj = _scan_raw_decode(text)
    if parsed_obj is not None:
        return parsed_obj

    # Strategy 3b: Outermost '{' ... '}' with trailing-comma cleanup
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidate = text[first_brace : last_brace + 1]
        cleaned = re.sub(r",\s*([\]}])", r"\1", candidate)
        parsed_obj = _scan_raw_decode(cleaned)
        if parsed_obj is not None:
            return parsed_obj

    # Strategy 4: Fallback to structured error representation
    return {
        "error": "Failed to parse structured JSON from LLM output",
        "raw_content": raw_text,
    }


# ==============================================================================
# 3. Data Structures for AI Responses
# ==============================================================================

@dataclass
class AISummary:
    """Structured epistemic summary of note content."""
    note_id: str
    summary: str
    key_points: list[str] = field(default_factory=list)
    epistemic_status: str = "hypothesis"
    confidence_assessment: float | None = None
    is_fallback: bool = False
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass
class SuggestedLink:
    """Recommended graph link with relation verb and edge weight."""
    target: str
    relation: str = "relates"
    weight: float = 0.8


@dataclass
class AIOrganization:
    """Structured typology, tagging, claims, and link recommendations."""
    note_id: str
    recommended_type: str = "note"
    recommended_id: str = ""
    reasoning: str = ""
    recommended_tags: list[str] = field(default_factory=list)
    extracted_claims: list[Claim] = field(default_factory=list)
    suggested_links: list[SuggestedLink] = field(default_factory=list)
    is_fallback: bool = False
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass
class CrossVaultAudit:
    """Local + AI audit of broken links, tensions, and staging readiness."""
    note_id: str
    broken_links: dict[str, str] = field(default_factory=dict)
    potential_conflicts: list[str] = field(default_factory=list)
    readiness_checks: list[tuple[bool, str]] = field(default_factory=list)
    suggested_links: list[SuggestedLink] = field(default_factory=list)


@dataclass
class AIAnalysisResult:
    """Unified single-call analysis combining summary, organization, and cross-vault audit."""
    note_id: str
    summary: AISummary
    organization: AIOrganization
    cross_vault: CrossVaultAudit
    from_cache: bool = False
    is_fallback: bool = False


@dataclass
class AINoteDraft:
    """In-memory AI Q&A response or proposed note markdown edit pending user approval."""
    note_id: str
    mode: str = "edit"
    instruction: str = ""
    answer: str = ""
    proposed_markdown: str = ""
    rationale: str = ""
    is_fallback: bool = False
    raw_response: dict[str, Any] = field(default_factory=dict)


_ANALYSIS_CACHE: dict[tuple[str, str, str], AIAnalysisResult] = {}


def clear_analysis_cache(note_id: str | None = None) -> None:
    """Clear cached AIAnalysisResult entries globally or for a specific note_id."""
    if note_id is None:
        _ANALYSIS_CACHE.clear()
        return
    for key in [k for k in _ANALYSIS_CACHE if k[0] == note_id]:
        _ANALYSIS_CACHE.pop(key, None)


def _analysis_cache_key(note: Note | str, config: AIConfig | None, force_heuristic: bool) -> tuple[str, str, str] | None:
    if not isinstance(note, Note):
        return None
    snap_hash = hashlib.sha256(render_note_markdown(note).encode("utf-8")).hexdigest()[:16]
    if force_heuristic or config is None:
        cfg_sig = "heuristic"
    else:
        cfg_sig = (
            f"{config.base_url}|{config.model}|{bool(config.api_key)}"
            f"|{config.reasoning_effort}|{config.temperature}|{config.max_tokens}"
        )
    return (note.id, snap_hash, cfg_sig)


def _closest_vault_note_id(target: str, vault: Vault | None) -> str:
    if not vault or not vault.notes:
        return ""
    candidates = [nid for nid in vault.notes if nid != target]
    if not candidates:
        return ""
    matches = difflib.get_close_matches(target, candidates, n=1, cutoff=0.35)
    if matches:
        return matches[0]
    tokens = [tok for tok in re.split(r"[_\-\s]+", target.lower()) if len(tok) > 2]
    best_id, best_hits = "", 0
    for cid in candidates:
        low = cid.lower()
        hits = sum(1 for tok in tokens if tok in low)
        if hits > best_hits:
            best_hits = hits
            best_id = cid
    return best_id


def compute_local_cross_vault_audit(
    note: Note | str,
    vault: Vault | None = None,
    candidate_links: list[SuggestedLink] | None = None,
) -> CrossVaultAudit:
    """Compute instant local cross-vault diagnostics without any network call."""
    if not isinstance(note, Note):
        return CrossVaultAudit(note_id="note")

    broken: dict[str, str] = {}
    conflicts: list[str] = []
    readiness: list[tuple[bool, str]] = []

    if vault is not None:
        for btarget in vault.broken_links(note.id):
            broken[btarget] = _closest_vault_note_id(btarget, vault)
        for src_nid, _itype, desc in vault.detect_conflicts():
            if src_nid == note.id or f"[[{note.id}]]" in desc:
                conflicts.append(desc)

        valid_links = [t for t in note.links if t in vault.notes]
    else:
        valid_links = list(note.links)

    eff = note.effective_confidence()
    has_claim = bool(note.claims)
    has_source = any(bool(c.source) for c in note.claims)
    readiness.append((has_claim, f"{len(note.claims)} claim(s) recorded" if has_claim else "No claims extracted yet"))
    if has_claim:
        readiness.append((has_source, "Evidence source present" if has_source else "Claims lack source attribution"))
    readiness.append((bool(valid_links), f"{len(valid_links)} valid outgoing link(s)" if valid_links else "No valid vault links"))
    if eff is not None:
        readiness.append((eff >= 0.30, f"Eff. confidence {eff:.2f} (floor 0.30)"))
    readiness.append((len(broken) == 0, "Zero broken links" if not broken else f"{len(broken)} unresolved broken link(s)"))

    existing_targets = set(note.links.keys())
    extra_suggestions = [
        sl for sl in (candidate_links or [])
        if sl.target and sl.target != note.id and sl.target not in existing_targets
    ]
    seen_targets = {sl.target for sl in extra_suggestions}
    if vault is not None and vault.root is not None:
        try:
            from schemarin.embeddings import similar_notes

            for sim_nid, sim_score in similar_notes(vault, note.id, limit=5, min_score=0.40):
                if sim_nid != note.id and sim_nid not in existing_targets and sim_nid not in seen_targets:
                    seen_targets.add(sim_nid)
                    extra_suggestions.append(
                        SuggestedLink(
                            target=sim_nid,
                            relation="related",
                            weight=round(max(0.10, min(0.99, float(sim_score))), 2),
                        )
                    )
        except Exception:
            pass
    return CrossVaultAudit(
        note_id=note.id,
        broken_links=broken,
        potential_conflicts=conflicts,
        readiness_checks=readiness,
        suggested_links=extra_suggestions,
    )


# ==============================================================================
# 4. Zero-Dependency HTTP Client Transport (`urllib.request`)
# ==============================================================================

class OpenAICompatibleClient:
    """Zero-dependency HTTP client transport for OpenAI-compatible and Anthropic endpoints."""

    def __init__(self, config: AIConfig) -> None:
        self.config = config

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        temperature: float | None = None,
        json_mode: bool = True,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any]:
        """Send chat completion POST request to OpenAI-compatible or Anthropic endpoint."""
        is_anthropic = "api.anthropic.com" in (self.config.base_url or "").lower()
        eff_temp = temperature if temperature is not None else (
            self.config.temperature if self.config.temperature is not None else 0.2
        )
        eff_max = max_tokens if max_tokens is not None else getattr(self.config, "max_tokens", None)
        raw_reasoning = reasoning_effort if reasoning_effort is not None else getattr(self.config, "reasoning_effort", "")
        eff_reasoning = normalize_reasoning_effort(raw_reasoning)

        if is_anthropic:
            if self.config.base_url.rstrip("/").endswith("/messages"):
                url = self.config.base_url.rstrip("/")
            else:
                url = f"{self.config.base_url.rstrip('/')}/messages"
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "Schemarin-AI/1.0",
                "x-api-key": self.config.api_key or "",
                "anthropic-version": "2023-06-01",
            }
            system_prompt = ""
            anthropic_msgs: list[dict[str, str]] = []
            for m in messages:
                role = m.get("role", "user")
                content = m.get("content", "")
                if role == "system":
                    system_prompt = f"{system_prompt}\n{content}".strip() if system_prompt else content
                else:
                    mapped_role = "user" if role not in ("user", "assistant") else role
                    if anthropic_msgs and anthropic_msgs[-1]["role"] == mapped_role:
                        if content:
                            prev = anthropic_msgs[-1]["content"]
                            anthropic_msgs[-1]["content"] = (
                                f"{prev}\n\n{content}".strip() if prev else content
                            )
                    else:
                        anthropic_msgs.append({"role": mapped_role, "content": content})
            if not anthropic_msgs:
                anthropic_msgs.append({"role": "user", "content": "Please proceed."})
            elif anthropic_msgs[0]["role"] != "user":
                anthropic_msgs.insert(0, {"role": "user", "content": "(context)"})

            payload: dict[str, Any] = {
                "model": self.config.model,
                "messages": anthropic_msgs,
                "max_tokens": eff_max if (eff_max is not None and eff_max > 0) else 4096,
                "temperature": eff_temp,
            }
            if eff_reasoning in ("low", "medium", "high"):
                budget = {"low": 1024, "medium": 4096, "high": 8192}[eff_reasoning]
                payload["thinking"] = {"type": "enabled", "budget_tokens": budget}
                payload["temperature"] = 1.0
                payload["max_tokens"] = max(int(payload["max_tokens"]), budget + 1024)
            if system_prompt:
                payload["system"] = system_prompt
        else:
            base_clean = (self.config.base_url or "").rstrip("/")
            url = base_clean if base_clean.endswith("/chat/completions") else f"{base_clean}/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "Schemarin-AI/1.0",
            }
            if self.config.api_key:
                headers["Authorization"] = f"Bearer {self.config.api_key}"

            payload = {
                "model": self.config.model,
                "messages": messages,
                "temperature": eff_temp,
            }
            if eff_max is not None and eff_max > 0:
                payload["max_tokens"] = int(eff_max)
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            if eff_reasoning in ("none", "low", "medium", "high"):
                payload["reasoning_effort"] = eff_reasoning

        retries = max(0, int(getattr(self.config, "max_retries", 2) or 0))
        attempt = 0
        json_mode_stripped = False
        while True:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                    resp_body = resp.read().decode("utf-8")
                    raw_json = json.loads(resp_body)
                    if is_anthropic:
                        text_content = ""
                        thinking_content = ""
                        for block in raw_json.get("content", []):
                            if isinstance(block, dict):
                                btype = block.get("type")
                                if btype == "text":
                                    text_content += block.get("text", "")
                                elif btype == "thinking":
                                    thinking_content += block.get("thinking", "")
                            elif isinstance(block, str):
                                text_content += block
                        msg_dict: dict[str, Any] = {
                            "role": "assistant",
                            "content": text_content,
                        }
                        if thinking_content:
                            msg_dict["reasoning_content"] = thinking_content
                        return {
                            "id": raw_json.get("id", ""),
                            "model": raw_json.get("model", self.config.model),
                            "choices": [
                                {
                                    "index": 0,
                                    "message": msg_dict,
                                    "finish_reason": raw_json.get("stop_reason", "stop"),
                                }
                            ],
                            "raw_response": raw_json,
                        }
                    return raw_json
            except urllib.error.HTTPError as exc:
                if (
                    exc.code in (400, 422)
                    and "response_format" in payload
                    and not json_mode_stripped
                ):
                    payload.pop("response_format", None)
                    json_mode_stripped = True
                    continue
                if exc.code in (429, 500, 503) and attempt < retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        sleep_time = float(retry_after) if retry_after else (0.5 * (2 ** attempt))
                    except (ValueError, TypeError):
                        sleep_time = 0.5 * (2 ** attempt)
                    time.sleep(min(max(0.05, sleep_time), 5.0))
                    attempt += 1
                    continue
                raise

    @staticmethod
    def _extract_model_ids(raw_json: Any, base_url: str) -> list[str]:
        if not isinstance(raw_json, dict):
            return []
        is_gemini = "generativelanguage.googleapis.com" in (base_url or "").lower()
        found: list[str] = []
        for key in ("data", "models"):
            entries = raw_json.get(key)
            if not isinstance(entries, list):
                continue
            for item in entries:
                if isinstance(item, str):
                    mid = item
                elif isinstance(item, dict):
                    mid = str(item.get("id") or item.get("model") or item.get("name") or "")
                else:
                    mid = ""
                mid = mid.strip()
                if is_gemini and mid.startswith("models/"):
                    mid = mid[len("models/"):]
                if mid:
                    found.append(mid)
        return sorted(set(found))

    def list_models(self) -> list[str]:
        """Fetch available model IDs from OpenAI-compatible, Gemini, Ollama, or Anthropic endpoints."""
        base = (self.config.base_url or "").strip().rstrip("/")
        is_anthropic = "api.anthropic.com" in base.lower()
        if is_anthropic:
            if not self.config.api_key:
                return []
            anth_base = base[:-len("/messages")] if base.endswith("/messages") else base
            url = f"{anth_base}/models"
            headers = {
                "Accept": "application/json",
                "User-Agent": "Schemarin-AI/1.0",
                "x-api-key": self.config.api_key,
                "anthropic-version": "2023-06-01",
            }
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                raw_json = json.loads(resp.read().decode("utf-8"))
            return self._extract_model_ids(raw_json, base)

        url = base if base.endswith("/models") else f"{base}/models"
        headers = {
            "Accept": "application/json",
            "User-Agent": "Schemarin-AI/1.0",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                raw_json = json.loads(resp.read().decode("utf-8"))
            models = self._extract_model_ids(raw_json, base)
            if models:
                return models
        except urllib.error.HTTPError as exc:
            if not (_is_local_endpoint(base) and exc.code == 404):
                raise

        if _is_local_endpoint(base):
            root_base = base[:-len("/v1")] if base.endswith("/v1") else base
            tags_req = urllib.request.Request(
                f"{root_base}/api/tags",
                headers={"Accept": "application/json", "User-Agent": "Schemarin-AI/1.0"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(tags_req, timeout=self.config.timeout) as resp:
                    tags_json = json.loads(resp.read().decode("utf-8"))
                return self._extract_model_ids(tags_json, base)
            except urllib.error.HTTPError:
                return []
        return []


def _resolve_note_base_text(
    note: Note | str,
    vault: Vault | None = None,
    base_text: str | None = None,
) -> str | None:
    if base_text is not None:
        return base_text
    if isinstance(note, Note) and vault and vault.root and note.file:
        p = Path(note.file)
        if not p.is_absolute():
            p = vault.root / p
        if p.exists() and p.is_file():
            try:
                return p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None
    return None


def _enforce_frontmatter_id(
    markdown: str,
    note_id: str,
    fallback_note: Note | None = None,
) -> str:
    """Enforce immutable `id:` strictly inside the opening YAML frontmatter block."""
    m = re.match(r"^(---[ \t]*\r?\n)([\s\S]*?)(^---[ \t]*(?:\r?\n|\Z))", markdown, re.M)
    if not m:
        if fallback_note is not None:
            fm_lines = ["---"]
            stub = Note(
                id=note_id,
                title=fallback_note.title,
                body="",
                tags=set(fallback_note.tags),
                type=fallback_note.type,
                confidence=fallback_note.confidence,
                valence=fallback_note.valence,
                half_life=fallback_note.half_life,
                governance=fallback_note.governance,
                pinned=fallback_note.pinned,
            )
            for val in _managed_frontmatter_fields(stub).values():
                if val is not None:
                    fm_lines.append(val)
            if fallback_note.created_explicit and fallback_note.created > 0:
                fm_lines.append(f"created: {datetime.fromtimestamp(fallback_note.created).strftime('%Y-%m-%d')}")
            fm_lines.append("---")
            eol = "\r\n" if "\r\n" in markdown else "\n"
            body_part = markdown.lstrip("\r\n")
            return f"{eol.join(fm_lines)}{eol}{body_part}"
        return markdown
    fm = m.group(2)
    if re.search(r"(?m)^id:[ \t]*", fm):
        fm = re.sub(r"(?m)^id:[ \t]*.*(?=\r?$)", f"id: {note_id}", fm, count=1)
        return f"{m.group(1)}{fm}{m.group(3)}{markdown[m.end():]}"
    eol = "\r\n" if "\r\n" in m.group(1) else "\n"
    sep = "" if (not fm or fm.endswith(("\n", "\r\n"))) else eol
    return f"{m.group(1)}id: {note_id}{eol}{fm}{sep}{m.group(3)}{markdown[m.end():]}"


# ==============================================================================
# 5. Local Rule-Based Heuristic Assistant (Offline Fallback Engine)
# ==============================================================================

class LocalHeuristicAssistant:
    """Offline rule-based fallback assistant when network is unreachable or API key is absent."""

    def summarize_note(self, note: Note | str) -> AISummary:
        """Produce an extractive summary and claim extraction using local heuristics."""
        nid, title, body, claims, note_type, confidence = self._unpack_note(note)

        # 1. Clean markdown body: strip YAML frontmatter, headings, wikilink syntax
        clean_text = re.sub(r"^---[\s\S]*?---\s*", "", body)
        lines = [line.strip() for line in clean_text.splitlines() if line.strip()]
        paragraphs: list[str] = []
        cur_para: list[str] = []

        for line in lines:
            if line.startswith("#") or line.startswith("- [") or re.match(r"^\|?[\s:\-|]+\|?$", line):
                if cur_para:
                    paragraphs.append(" ".join(cur_para))
                    cur_para = []
                continue
            cleaned_line = re.sub(r"\*\*([^\*]+)\*\*|`([^`]+)`", r"\1\2", line)
            if cleaned_line.startswith("|") and cleaned_line.endswith("|"):
                cells = [c.strip() for c in cleaned_line.strip("|").split("|") if c.strip()]
                if cells:
                    cur_para.append(" · ".join(cells))
                continue
            cur_para.append(cleaned_line)
        if cur_para:
            paragraphs.append(" ".join(cur_para))

        # Extractive lead summary
        lead_summary = ""
        if paragraphs:
            lead_summary = paragraphs[0]
            if len(paragraphs) > 1 and len(lead_summary) < 120:
                lead_summary = f"{lead_summary} {paragraphs[1]}"
        elif title:
            lead_summary = f"{title}. Epistemic note documenting core hypotheses and findings."
        else:
            lead_summary = "Note summary generated via local heuristics."

        # Strip wikilinks [[target|label]] -> label, [[target]] -> target
        lead_summary = re.sub(r"\[\[(?:[^|\]]+\|)?([^\]]+)\]\]", r"\1", lead_summary)

        # 2. Extract key points from claims or sentences
        key_points: list[str] = []
        if claims:
            key_points = [c.text for c in claims[:4]]
        else:
            # Sentence splitting heuristic
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", lead_summary) if s.strip()]
            key_points = sentences[:3] if sentences else [lead_summary]

        # 3. Epistemic status heuristic
        lower_body = (title + " " + body).lower()
        if "theoretical_framework" in lower_body or note_type == "concept":
            ep_status = "theoretical_framework"
        elif "empirical_fact" in lower_body or "experiment" in lower_body or "observed" in lower_body:
            ep_status = "empirical_fact"
        elif "hypothesis" in lower_body or "conjecture" in lower_body or note_type == "claim":
            ep_status = "hypothesis"
        elif "protocol" in lower_body or "algorithm" in lower_body or note_type == "procedure":
            ep_status = "protocol"
        elif "personal_thought" in lower_body or "reflection" in lower_body:
            ep_status = "personal_thought"
        else:
            ep_status = "concept" if note_type == "concept" else "hypothesis"

        return AISummary(
            note_id=nid,
            summary=lead_summary,
            key_points=key_points,
            epistemic_status=ep_status,
            confidence_assessment=confidence if confidence is not None else 0.85,
            is_fallback=True,
            raw_response={"engine": "LocalHeuristicAssistant"},
        )

    def organize_note(self, note: Note | str, vault: Vault | None = None) -> AIOrganization:
        """Classify note typology, recommend tags, extract claims and candidate links."""
        nid, title, body, claims, note_type, confidence = self._unpack_note(note)

        # 1. Typology Recommendation
        prefix_map = {
            "con_": "concept",
            "ent_": "entity",
            "plc_": "place",
            "prc_": "procedure",
            "evt_": "event",
            "clm_": "claim",
            "src_": "source",
            "qst_": "question",
            "not_": "note",
        }
        rec_type = "note"
        for pfx, tname in prefix_map.items():
            if nid.startswith(pfx):
                rec_type = tname
                break
        else:
            if note_type in prefix_map.values():
                rec_type = note_type
            else:
                lower = (title + " " + body).lower()
                if any(w in lower for w in ("hypothesis", "claim", "we assert", "conjecture")):
                    rec_type = "claim"
                elif any(w in lower for w in ("protocol", "procedure", "steps", "algorithm")):
                    rec_type = "procedure"
                elif any(w in lower for w in ("concept", "definition", "theory", "framework", "optimization")):
                    rec_type = "concept"
                elif any(w in lower for w in ("facility", "laboratory", "chamber", "site")):
                    rec_type = "place"
                elif any(w in lower for w in ("incident", "conference", "meeting", "event")):
                    rec_type = "event"
                elif any(w in lower for w in ("organization", "person", "agent", "hardware")):
                    rec_type = "entity"
                elif any(w in lower for w in ("reference", "citation", "bibliography", "paper", "dataset", "source")):
                    rec_type = "source"
                elif title.strip().endswith("?") or any(w in lower for w in ("open question", "research question", "question:")):
                    rec_type = "question"

        # 2. Recommended ID
        type_prefix = {
            "concept": "con_",
            "entity": "ent_",
            "place": "plc_",
            "procedure": "prc_",
            "event": "evt_",
            "claim": "clm_",
            "source": "src_",
            "question": "qst_",
            "note": "not_",
        }.get(rec_type, "not_")

        if nid and any(nid.startswith(p) for p in prefix_map):
            rec_id = nid
        else:
            slug = re.sub(r"[^a-z0-9_-]+", "_", (title or nid).lower()).strip("_")
            rec_id = f"{type_prefix}{slug}" if slug else f"{type_prefix}note"

        # 3. Recommended Tags (ignore fenced/inline code blocks; support Unicode TAG & word boundaries)
        clean_body = _strip_markdown_code(body)
        tags: set[str] = set()
        if isinstance(note, Note) and note.tags:
            tags.update(normalize_nfc(t) for t in note.tags)

        # Extract inline #tags outside code blocks
        for tag_tok in TAG.findall(clean_body):
            tags.add(normalize_nfc(tag_tok).lower())

        # Match against vault existing tags or domain keywords (word-boundary safe)
        domain_keywords = (
            "quantum", "physics", "optimization", "machine-learning", "ai",
            "epistemic", "graph", "neural", "computation", "algorithm",
        )
        lower_full = (title + " " + clean_body).lower()
        for kw in domain_keywords:
            if re.search(rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_])", lower_full):
                tags.add(kw)

        if vault:
            all_vtags: set[str] = set()
            for vn in vault.notes.values():
                all_vtags.update(vn.tags)
            for vtag in all_vtags:
                if len(vtag) > 3 and vtag.lower() in lower_full:
                    tags.add(vtag.lower())

        # 4. Extracted Claims
        extracted_claims = list(claims)

        # 5. Suggested Links
        suggested_links: list[SuggestedLink] = []
        _asset_exts = (".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".bmp", ".ico", ".mp3", ".mp4")
        # Wikilinks from non-code body (excluding ![[embeds]] and asset filenames)
        for m in re.finditer(r"(?<!!)\[\[([^\]|#\r\n]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]", clean_body):
            target = m.group(1).strip().lower()
            if (
                target
                and not target.endswith(_asset_exts)
                and target != nid
                and not any(l.target == target for l in suggested_links)
            ):
                suggested_links.append(SuggestedLink(target=target, relation="relates", weight=0.85))

        # Check vault note mentions
        if vault:
            for vn_id, vn in vault.notes.items():
                if vn_id == nid or any(l.target == vn_id for l in suggested_links):
                    continue
                if (vn_id in clean_body) or (vn.title and len(vn.title) > 4 and vn.title.lower() in lower_full):
                    suggested_links.append(SuggestedLink(target=vn_id, relation="relates", weight=0.75))
                    if len(suggested_links) >= 5:
                        break

        return AIOrganization(
            note_id=nid,
            recommended_type=rec_type,
            recommended_id=rec_id,
            reasoning=f"Classified as '{rec_type}' based on note ID prefix and structural semantic cues.",
            recommended_tags=sorted(tags),
            extracted_claims=extracted_claims,
            suggested_links=suggested_links,
            is_fallback=True,
            raw_response={"engine": "LocalHeuristicAssistant"},
        )

    def _unpack_note(self, note: Note | str) -> tuple[str, str, str, list[Claim], str, float | None]:
        if isinstance(note, Note):
            claims = list(note.claims)
            if not claims:
                claims = self._extract_claims_from_text(note.body)
            return note.id, note.title, note.body, claims, note.type, note.confidence

        text = str(note)
        claims = self._extract_claims_from_text(text)
        return "note", "", text, claims, "note", None

    def _extract_claims_from_text(self, text: str) -> list[Claim]:
        claims: list[Claim] = []
        clean_text = _strip_markdown_code(text.replace("\r\n", "\n").replace("\r", "\n"))
        for m in CLAIM_LINE.finditer(clean_text):
            cid = m.group(1)
            ctext = m.group(2).strip()
            parens = m.group(3)
            status = "active"
            conf = 0.8
            if parens:
                parts = [p.strip() for p in parens.split(",")]
                for p in parts:
                    if p in ("active", "disputed", "pending", "deprecated"):
                        status = p
                    elif p.startswith("conf:") or p.startswith("confidence:"):
                        try:
                            conf = float(p.split(":", 1)[1])
                        except ValueError:
                            pass
            claims.append(Claim(id=cid, text=ctext, status=status, confidence=conf))
        return claims

    def audit_cross_vault(self, note: Note | str, vault: Vault | None = None) -> CrossVaultAudit:
        """Compute cross-vault conflicts, broken link matches, and candidate connections offline."""
        org = self.organize_note(note, vault)
        return compute_local_cross_vault_audit(note, vault, candidate_links=org.suggested_links)

    def analyze_note(self, note: Note | str, vault: Vault | None = None) -> AIAnalysisResult:
        """Run combined local heuristic summary, organization, and cross-vault audit."""
        summary = self.summarize_note(note)
        org = self.organize_note(note, vault)
        audit = compute_local_cross_vault_audit(note, vault, candidate_links=org.suggested_links)
        return AIAnalysisResult(
            note_id=summary.note_id,
            summary=summary,
            organization=org,
            cross_vault=audit,
            from_cache=False,
            is_fallback=True,
        )

    def draft_note_edit(
        self,
        note: Note | str,
        instruction: str,
        vault: Vault | None = None,
        mode: str = "edit",
        history: list[tuple[str, str]] | None = None,
        base_text: str | None = None,
    ) -> AINoteDraft:
        """Generate an offline Q&A answer or conservative proposed markdown edit without mutating disk."""
        nid, title, body, claims, note_type, _conf = self._unpack_note(note)
        inst = instruction.strip()
        if mode == "qa":
            summary = self.summarize_note(note)
            lines = [f"**{title or nid}** ({note_type})", f"- {summary.summary}"]
            if claims:
                lines.append("\n**Recorded claims:**")
                for c in claims[:4]:
                    lines.append(f"- [{c.id}] {c.text} ({c.status})")
            if vault and isinstance(note, Note):
                broken = vault.broken_links(note.id)
                if broken:
                    lines.append("\n**Broken links detected:** " + ", ".join(f"[[{b}]]" for b in broken))
            if inst:
                lines.insert(1, f"_Question:_ {inst}")
            if history:
                lines.append(f"\n_Prior Q&A turns in session: {len(history)}_")
            return AINoteDraft(
                note_id=nid,
                mode="qa",
                instruction=inst,
                answer="\n".join(lines),
                proposed_markdown="",
                rationale="Offline Q&A summary generated from note content & vault structure.",
                is_fallback=True,
            )

        eff_base = _resolve_note_base_text(note, vault, base_text)
        base_md = render_note_markdown(note, base_text=eff_base) if isinstance(note, Note) else str(note)
        if not inst:
            return AINoteDraft(
                note_id=nid,
                mode="edit",
                instruction="",
                answer="",
                proposed_markdown=base_md,
                rationale="No edit instruction supplied.",
                is_fallback=True,
            )

        # Extract any explicitly requested [[wikilinks]] and integrate cleanly without mutating ID
        mentioned_links = re.findall(r"\[\[([a-zA-Z0-9_-]+)(?:\|[^\]]+)?\]\]", inst)
        additions: list[str] = ["", "## Draft Notes", f"- Requested refinement: {inst}"]
        for target in mentioned_links:
            if target != nid and f"[[{target}" not in base_md:
                additions.append(f"- [[{target}]] (related, 0.75)")
        proposed = base_md.rstrip() + "\n" + "\n".join(additions).rstrip() + "\n"
        return AINoteDraft(
            note_id=nid,
            mode="edit",
            instruction=inst,
            answer="",
            proposed_markdown=proposed,
            rationale="Offline draft prepared for review. Approve to save (auto-snapshots original).",
            is_fallback=True,
        )


# ==============================================================================
# 6. Core AI Assistant Service (`AIAssistant` / `AIService`)
# ==============================================================================

class AIAssistant:
    """OpenAI-compatible AI Assistant service for epistemic summarization and organization."""

    def __init__(self, config: AIConfig | None = None) -> None:
        self.config = config or resolve_ai_config()
        self.client = OpenAICompatibleClient(self.config)
        self.heuristic = LocalHeuristicAssistant()

    def summarize_note(self, note: Note | str) -> AISummary:
        """Summarize note content, preserving epistemic stance and empirical claims."""
        if not self.config.api_key and not _is_local_endpoint(self.config.base_url):
            if self.config.fallback_to_heuristic:
                return self.heuristic.summarize_note(note)
            raise ValueError("No OpenAI API key configured (set OPENAI_API_KEY or .schemarin/config.yaml)")

        nid, title, body, claims = self._prepare_note_content(note)

        system_prompt = (
            "You are Schemarin's Epistemic Assistant. Summarize notes with high epistemic precision.\n"
            "Return a JSON object conforming strictly to this schema:\n"
            "{\n"
            '  "summary": "Concise 2-3 sentence abstract synthesizing core argument.",\n'
            '  "key_points": ["First atomic insight", "Second deduction"],\n'
            '  "epistemic_status": "hypothesis|empirical_fact|theoretical_framework|protocol|personal_thought",\n'
            '  "confidence_assessment": 0.90\n'
            "}"
        )

        user_content = f"Note ID: {nid}\nTitle: {title}\n\nContent:\n{body}\n"
        if claims:
            user_content += "\nExisting Claims:\n" + "\n".join(f"- [{c.id}] {c.text}" for c in claims)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

        try:
            resp = self.client.chat_completion(messages, temperature=self.config.temperature, json_mode=True)
            choices = resp.get("choices") or []
            if not choices:
                raise ValueError("OpenAI API returned empty choices list")
            raw_content = _extract_choice_content(resp)
            data = parse_ai_json(raw_content)

            if "error" in data:
                if self.config.fallback_to_heuristic:
                    res = self.heuristic.summarize_note(note)
                    res.raw_response = data
                    return res
                raise ValueError(f"AI response JSON parse error: {data.get('error')}")

            summary_text = data.get("summary") or "Note summary."
            key_points = data.get("key_points") or data.get("key_claims") or []
            if isinstance(key_points, str):
                key_points = [key_points]

            ep_status = data.get("epistemic_status") or "hypothesis"
            conf = data.get("confidence_assessment")
            if conf is not None:
                try:
                    cval = float(conf)
                    conf = max(0.0, min(1.0, cval)) if math.isfinite(cval) else None
                except (TypeError, ValueError):
                    conf = None

            return AISummary(
                note_id=nid,
                summary=summary_text,
                key_points=key_points,
                epistemic_status=ep_status,
                confidence_assessment=conf,
                is_fallback=False,
                raw_response=data,
            )

        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
            if self.config.fallback_to_heuristic:
                res = self.heuristic.summarize_note(note)
                res.raw_response = {"error": str(exc)}
                return res
            raise

    def organize_note(self, note: Note | str, vault: Vault | None = None) -> AIOrganization:
        """Classify into Schemarin typologies, recommend vocabulary tags, claims, and links."""
        if not self.config.api_key and not _is_local_endpoint(self.config.base_url):
            if self.config.fallback_to_heuristic:
                return self.heuristic.organize_note(note, vault)
            raise ValueError("No OpenAI API key configured (set OPENAI_API_KEY or .schemarin/config.yaml)")

        nid, title, body, claims = self._prepare_note_content(note)

        if vault:
            all_vtags: set[str] = set()
            for vn in vault.notes.values():
                all_vtags.update(vn.tags)
            vault_tags = sorted(all_vtags)[:30]
        else:
            vault_tags = []
        vault_notes = [n.id for n in sorted(vault.notes.values(), key=lambda x: -x.mtime)[:20]] if vault else []

        system_prompt = (
            "You are Schemarin's Epistemic Classifier. Analyze note typology and graph connections.\n"
            "Schemarin recognizes 9 canonical note typologies:\n"
            "- concept (prefix 'con_'): abstract theories, models, definitions\n"
            "- entity (prefix 'ent_'): agents, persons, hardware, organizations\n"
            "- place (prefix 'plc_'): physical locations, labs, chambers\n"
            "- procedure (prefix 'prc_'): protocols, algorithms, steps\n"
            "- event (prefix 'evt_'): historical milestones, incidents\n"
            "- claim (prefix 'clm_'): hypotheses, empirical assertions\n"
            "- source (prefix 'src_'): citations, bibliographic papers, datasets\n"
            "- question (prefix 'qst_'): open questions, hypotheses to investigate\n"
            "- note (prefix 'not_'): fleeting drafts, general thoughts\n\n"
            "Return a JSON object conforming strictly to this schema:\n"
            "{\n"
            '  "recommended_type": "concept",\n'
            '  "recommended_id": "con_...",\n'
            '  "reasoning": "Rationale for classification",\n'
            '  "recommended_tags": ["tag1", "tag2"],\n'
            '  "extracted_claims": [{"id": "c1", "text": "...", "status": "active", "confidence": 0.95}],\n'
            '  "suggested_links": [{"target": "note_id", "relation": "relates", "weight": 0.85}]\n'
            "}"
        )

        user_content = (
            f"Note ID: {nid}\nTitle: {title}\nContent:\n{body}\n\n"
            f"Vault Existing Tags: {vault_tags}\n"
            f"Vault Candidate Note IDs: {vault_notes}\n"
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

        try:
            resp = self.client.chat_completion(messages, temperature=self.config.temperature, json_mode=True)
            choices = resp.get("choices") or []
            if not choices:
                raise ValueError("OpenAI API returned empty choices list")
            raw_content = _extract_choice_content(resp)
            data = parse_ai_json(raw_content)

            if "error" in data:
                if self.config.fallback_to_heuristic:
                    res = self.heuristic.organize_note(note, vault)
                    res.raw_response = data
                    return res
                raise ValueError(f"AI response JSON parse error: {data.get('error')}")

            rec_type = data.get("recommended_type") or "concept"
            rec_id = data.get("recommended_id") or nid
            reasoning = data.get("reasoning") or ""
            rec_tags = data.get("recommended_tags") or []
            if isinstance(rec_tags, str):
                rec_tags = [t.strip() for t in rec_tags.split(",") if t.strip()]

            extracted_claims = self._parse_extracted_claims(data.get("extracted_claims", []))
            suggested_links = self._parse_suggested_links(data.get("suggested_links", []))

            return AIOrganization(
                note_id=nid,
                recommended_type=rec_type,
                recommended_id=rec_id,
                reasoning=reasoning,
                recommended_tags=rec_tags,
                extracted_claims=extracted_claims,
                suggested_links=suggested_links,
                is_fallback=False,
                raw_response=data,
            )

        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
            if self.config.fallback_to_heuristic:
                res = self.heuristic.organize_note(note, vault)
                res.raw_response = {"error": str(exc)}
                return res
            raise

    def _parse_extracted_claims(self, items: Any) -> list[Claim]:
        claims: list[Claim] = []
        if not isinstance(items, list):
            return claims
        for item in items:
            if isinstance(item, dict):
                raw_conf = item.get("confidence", 0.9)
                if raw_conf is None or raw_conf == "":
                    conf_val: float | None = None
                else:
                    try:
                        cval = float(raw_conf)
                        conf_val = max(0.0, min(1.0, cval)) if math.isfinite(cval) else 0.9
                    except (TypeError, ValueError):
                        conf_val = 0.9
                claims.append(
                    Claim(
                        id=str(item.get("id", f"c{len(claims)+1}")),
                        text=str(item.get("text", "")),
                        status=str(item.get("status", "active")),
                        confidence=conf_val,
                    )
                )
        return claims

    def _parse_suggested_links(self, items: Any) -> list[SuggestedLink]:
        links: list[SuggestedLink] = []
        if not isinstance(items, list):
            return links
        for item in items:
            if isinstance(item, dict) and item.get("target"):
                raw_tgt = str(item.get("target", "")).strip()
                target = re.sub(r"^\[\[|\]\]$", "", raw_tgt).split("|", 1)[0].split("#", 1)[0].strip().lower()
                if not target:
                    continue
                try:
                    wval = float(item.get("weight", 0.8))
                    weight = max(0.0, min(1.0, wval)) if math.isfinite(wval) else 0.8
                except (TypeError, ValueError):
                    weight = 0.8
                links.append(
                    SuggestedLink(
                        target=target,
                        relation=str(item.get("relation", "relates")),
                        weight=weight,
                    )
                )
        return links

    def _vault_prompt_context(self, note: Note | str, vault: Vault | None) -> tuple[list[str], list[str]]:
        if not vault:
            return [], []
        all_vtags: set[str] = set()
        for vn in vault.notes.values():
            all_vtags.update(vn.tags)
        nid = note.id if isinstance(note, Note) else "note"
        note_summaries = [
            f"{n.id} ({n.title})"
            for n in sorted(vault.notes.values(), key=lambda x: -x.mtime)
            if n.id != nid
        ][:25]
        return sorted(all_vtags)[:30], note_summaries

    def analyze_note(
        self,
        note: Note | str,
        vault: Vault | None = None,
        force_heuristic: bool = False,
        force_refresh: bool = False,
    ) -> AIAnalysisResult:
        """Analyze note in a single LLM request (summary + typology/tags/claims + vault audit) with caching."""
        ckey = _analysis_cache_key(note, self.config, force_heuristic)
        if not force_refresh and ckey and ckey in _ANALYSIS_CACHE:
            cached = _ANALYSIS_CACHE[ckey]
            if vault is not None:
                fresh_audit = compute_local_cross_vault_audit(
                    note,
                    vault,
                    candidate_links=cached.organization.suggested_links,
                )
                cross_vault = CrossVaultAudit(
                    note_id=fresh_audit.note_id,
                    broken_links=fresh_audit.broken_links,
                    potential_conflicts=list(cached.cross_vault.potential_conflicts),
                    readiness_checks=fresh_audit.readiness_checks,
                    suggested_links=fresh_audit.suggested_links,
                )
            else:
                cross_vault = cached.cross_vault
            return AIAnalysisResult(
                note_id=cached.note_id,
                summary=cached.summary,
                organization=cached.organization,
                cross_vault=cross_vault,
                from_cache=True,
                is_fallback=cached.is_fallback,
            )

        if force_heuristic or (not self.config.api_key and not _is_local_endpoint(self.config.base_url)):
            if force_heuristic or self.config.fallback_to_heuristic:
                res = self.heuristic.analyze_note(note, vault)
                if ckey and not force_heuristic:
                    _ANALYSIS_CACHE[ckey] = res
                return res
            raise ValueError("No OpenAI API key configured (set OPENAI_API_KEY or .schemarin/config.yaml)")

        nid, title, body, claims = self._prepare_note_content(note)
        vault_tags, note_refs = self._vault_prompt_context(note, vault)
        local_audit = compute_local_cross_vault_audit(note, vault)

        system_prompt = (
            "You are Schemarin's Epistemic Workbench Assistant.\n"
            "Match the language of the note content for 'summary', 'key_points', 'reasoning', and 'tensions' "
            "(e.g., respond in Thai if the note is in Thai; English if in English), while keeping IDs, "
            "typology names (concept|entity|place|procedure|event|claim|source|question|note), and tag slugs ASCII lowercase.\n"
            "Return a single JSON object with schema:\n"
            "{\n"
            '  "summary": "2-3 sentence abstract",\n'
            '  "key_points": ["point 1", "point 2"],\n'
            '  "epistemic_status": "hypothesis|empirical_fact|theoretical_framework|protocol|personal_thought",\n'
            '  "confidence_assessment": 0.75,\n'
            '  "recommended_type": "concept|entity|place|procedure|event|claim|source|question|note",\n'
            '  "reasoning": "Why this typology fits",\n'
            '  "recommended_tags": ["tag1", "tag2"],\n'
            '  "extracted_claims": [{"id": "c2", "text": "...", "status": "pending", "confidence": 0.7}],\n'
            '  "suggested_links": [{"target": "existing_note_id", "relation": "related", "weight": 0.8}],\n'
            '  "tensions": ["Optional contradiction or epistemic gap across linked notes"]\n'
            "}"
        )

        cur_tags = sorted(note.tags) if isinstance(note, Note) else []
        user_content = (
            f"Note ID: {nid}\nTitle: {title}\nCurrent Type: {note.type if isinstance(note, Note) else 'note'}\n"
            f"Current Tags: {cur_tags}\nBroken Links Detected Locally: {list(local_audit.broken_links.keys())}\n"
            f"Content:\n{body}\n\n"
            + (f"Existing Claims:\n" + "\n".join(f"- [{c.id}] {c.text}" for c in claims) + "\n\n" if claims else "")
            + f"Vault Existing Tags: {vault_tags}\nVault Candidate Notes: {note_refs}\n"
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

        try:
            resp = self.client.chat_completion(messages, temperature=self.config.temperature, json_mode=True)
            choices = resp.get("choices") or []
            if not choices:
                raise ValueError("OpenAI API returned empty choices list")
            data = parse_ai_json(_extract_choice_content(resp))
            if "error" in data:
                raise ValueError(f"AI response JSON parse error: {data.get('error')}")

            key_points = data.get("key_points") or []
            if isinstance(key_points, str):
                key_points = [key_points]
            conf = data.get("confidence_assessment")
            try:
                if conf is not None:
                    fval = float(conf)
                    conf_val = max(0.0, min(1.0, fval)) if math.isfinite(fval) else 0.5
                else:
                    conf_val = None
            except (TypeError, ValueError):
                conf_val = None

            summary = AISummary(
                note_id=nid,
                summary=str(data.get("summary") or "Note summary."),
                key_points=[str(x) for x in key_points],
                epistemic_status=str(data.get("epistemic_status") or "hypothesis"),
                confidence_assessment=conf_val,
                is_fallback=False,
                raw_response=data,
            )

            rec_tags = data.get("recommended_tags") or []
            if isinstance(rec_tags, str):
                rec_tags = [t.strip() for t in rec_tags.split(",") if t.strip()]
            rec_tags = [normalize_nfc(str(t)).lstrip("#").strip().lower() for t in rec_tags if str(t).strip()]

            suggested_links = self._parse_suggested_links(data.get("suggested_links", []))
            org = AIOrganization(
                note_id=nid,
                recommended_type=str(data.get("recommended_type") or (note.type if isinstance(note, Note) else "note")).lower(),
                recommended_id=nid,
                reasoning=str(data.get("reasoning") or ""),
                recommended_tags=rec_tags,
                extracted_claims=self._parse_extracted_claims(data.get("extracted_claims", [])),
                suggested_links=suggested_links,
                is_fallback=False,
                raw_response=data,
            )

            ai_tensions = data.get("tensions") or []
            if isinstance(ai_tensions, str):
                ai_tensions = [ai_tensions]
            merged_audit = compute_local_cross_vault_audit(note, vault, candidate_links=suggested_links)
            for ten in ai_tensions:
                t_str = str(ten).strip()
                if t_str and t_str not in merged_audit.potential_conflicts:
                    merged_audit.potential_conflicts.append(t_str)

            res = AIAnalysisResult(
                note_id=nid,
                summary=summary,
                organization=org,
                cross_vault=merged_audit,
                from_cache=False,
                is_fallback=False,
            )
            if ckey:
                _ANALYSIS_CACHE[ckey] = res
            return res

        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
            err_detail = _extract_http_error_detail(exc) if isinstance(exc, urllib.error.HTTPError) else str(exc)
            if self.config.fallback_to_heuristic:
                res = self.heuristic.analyze_note(note, vault)
                res.summary.raw_response = {"error": err_detail}
                return res
            raise

    def draft_note_edit(
        self,
        note: Note | str,
        instruction: str,
        vault: Vault | None = None,
        mode: str = "edit",
        force_heuristic: bool = False,
        history: list[tuple[str, str]] | None = None,
        base_text: str | None = None,
    ) -> AINoteDraft:
        """
        Ask a question about a note ('qa') or draft a full proposed markdown edit ('edit').

        Never mutates `note` or disk files directly.
        """
        eff_base = _resolve_note_base_text(note, vault, base_text)
        if force_heuristic or (not self.config.api_key and not _is_local_endpoint(self.config.base_url)):
            if force_heuristic or self.config.fallback_to_heuristic:
                return self.heuristic.draft_note_edit(
                    note, instruction, vault, mode=mode, history=history, base_text=eff_base
                )
            raise ValueError("No API key configured for remote endpoint.")

        nid = note.id if isinstance(note, Note) else "note"
        inst = instruction.strip()
        base_md = render_note_markdown(note, base_text=eff_base) if isinstance(note, Note) else str(note)
        if not inst:
            return self.heuristic.draft_note_edit(
                note, inst, vault, mode=mode, history=history, base_text=eff_base
            )

        vault_tags, note_refs = self._vault_prompt_context(note, vault)
        draft_temp = self.config.temperature if self.config.temperature is not None else 0.25

        if mode == "qa":
            system_prompt = (
                "You are Schemarin's Knowledge Assistant. Answer questions concisely grounded in the note and vault.\n"
                "Respond in the same language as the user's question.\n"
                'Return JSON: {"answer": "...", "rationale": "..."}\n\n'
                f"Reference Note Markdown:\n{base_md}\n\nVault Notes: {note_refs}"
            )
            qa_msgs: list[dict[str, str]] = [
                {"role": "system", "content": system_prompt},
            ]
            if history:
                for prev_q, prev_a in history[-6:]:
                    if prev_q and prev_q.strip():
                        qa_msgs.append({"role": "user", "content": prev_q.strip()})
                    if prev_a and prev_a.strip():
                        qa_msgs.append({"role": "assistant", "content": json.dumps({"answer": prev_a.strip()})})
            qa_msgs.append({"role": "user", "content": f"Question: {inst}"})
            try:
                resp = self.client.chat_completion(
                    qa_msgs,
                    temperature=draft_temp,
                    json_mode=True,
                )
                raw = _extract_choice_content(resp)
                data = parse_ai_json(raw)
                ans = str(data.get("answer") or "").strip()
                rat = str(data.get("rationale") or "").strip()
                if ans and len(ans) <= 12 and len(rat) > 12 and rat.lower() != "live llm answer" and rat not in ans:
                    ans = f"{ans} — {rat}"
                if not ans:
                    cleaned_raw = re.sub(r"<think>[\s\S]*?</think>", "", raw, flags=re.IGNORECASE).strip() or raw.strip()
                    ans = rat or cleaned_raw
                if not ans:
                    raise ValueError("AI model returned an empty answer (check Max Tokens or Reasoning setting).")
                return AINoteDraft(
                    note_id=nid,
                    mode="qa",
                    instruction=inst,
                    answer=ans,
                    proposed_markdown="",
                    rationale=rat or "Live LLM answer",
                    is_fallback=False,
                    raw_response=data,
                )
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
                err_detail = _extract_http_error_detail(exc) if isinstance(exc, urllib.error.HTTPError) else str(exc)
                if self.config.fallback_to_heuristic:
                    fb = self.heuristic.draft_note_edit(note, inst, vault, mode="qa", history=history)
                    fb.raw_response = {"error": err_detail}
                    fb.rationale = f"Fallback to local heuristics ({err_detail})"
                    return fb
                raise

        system_prompt = (
            "You are Schemarin's Epistemic Note Editor. Propose clean edits to the Markdown note.\n"
            "Rules:\n"
            f"- MUST keep YAML frontmatter `id: {nid}` unchanged.\n"
            "- Match the language of the user's instruction/note when editing prose.\n"
            "- Reference existing vault notes using Schemarin's canonical syntax: [[note_id]] (relation, 0.85) "
            "— e.g. [[con_topic]] (supports, 0.80) — never [[note_id|relation|weight]].\n"
            "- Preserve inline claim syntax: - [c1] statement (active, conf: 0.85, src: ep_01).\n"
            'Return JSON: {"rationale": "1-sentence summary of changes", "proposed_markdown": "full updated markdown including --- frontmatter ---"}'
        )
        user_content = (
            f"Edit Instruction: {inst}\n\nCurrent Note Markdown:\n{base_md}\n\n"
            f"Vault Tags: {vault_tags}\nVault Notes: {note_refs}\n"
        )
        try:
            resp = self.client.chat_completion(
                [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_content}],
                temperature=draft_temp,
                json_mode=True,
            )
            raw = _extract_choice_content(resp)
            data = parse_ai_json(raw)
            proposed = str(data.get("proposed_markdown") or "").strip()
            if not proposed:
                raise ValueError("AI draft returned empty proposed_markdown")
            # Enforce immutable note ID strictly inside YAML frontmatter (never altering body lines)
            if isinstance(note, Note):
                proposed = _enforce_frontmatter_id(proposed, note.id)
            return AINoteDraft(
                note_id=nid,
                mode="edit",
                instruction=inst,
                answer="",
                proposed_markdown=proposed.rstrip() + "\n",
                rationale=str(data.get("rationale") or "AI draft ready for Diff Review."),
                is_fallback=False,
                raw_response=data,
            )
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
            err_detail = _extract_http_error_detail(exc) if isinstance(exc, urllib.error.HTTPError) else str(exc)
            if self.config.fallback_to_heuristic:
                fb = self.heuristic.draft_note_edit(
                    note, inst, vault, mode="edit", history=history, base_text=eff_base
                )
                fb.raw_response = {"error": err_detail}
                fb.rationale = f"Fallback to local heuristics ({err_detail})"
                return fb
            raise

    def audit_cross_vault(self, note: Note | str, vault: Vault | None = None) -> CrossVaultAudit:
        """Compute cross-vault audit report using local diagnostics + candidate suggestions."""
        return compute_local_cross_vault_audit(note, vault)

    def _prepare_note_content(self, note: Note | str) -> tuple[str, str, str, list[Claim]]:
        if isinstance(note, Note):
            claims = list(note.claims)
            if not claims:
                claims = self.heuristic._extract_claims_from_text(note.body)
            return note.id, note.title, note.body, claims
        text = str(note)
        claims = self.heuristic._extract_claims_from_text(text)
        return "note", "", text, claims


# Alias for backward-compatibility with RFC and survey
AIService = AIAssistant


# ==============================================================================
# 7. CLI Subcommand Handlers
# ==============================================================================

def _resolve_active_vault_fallback() -> Vault | None:
    try:
        from schemarin.cli import _resolve_vault

        return _resolve_vault(None)
    except Exception:
        return None


def _resolve_cli_note_and_vault(
    note_arg: str | None, vault_arg: str | None = None
) -> tuple[Note, Vault | None]:
    """Helper to locate note by path or ID and load active vault."""
    vault: Vault | None = None
    if vault_arg:
        vp = Path(vault_arg).expanduser().resolve()
        if vp.exists():
            vault = load_vault(vp)

    # Direct file path
    if note_arg:
        np = Path(note_arg).expanduser()
        if np.exists() and np.is_file():
            content = np.read_text(encoding="utf-8")
            st = np.stat()
            note = parse_note_content(
                content,
                np.stem,
                file_rel=str(np),
                mtime=st.st_mtime,
                created=_stat_created_ts(st),
            )
            return note, vault

    if vault is None and not vault_arg:
        vault = _resolve_active_vault_fallback()

    if not note_arg:
        if vault and vault.notes:
            first_id = next(iter(vault.notes))
            return vault.notes[first_id], vault
        raise ValueError("A note path or note ID must be specified")

    # Inside vault
    if vault and note_arg in vault.notes:
        return vault.notes[note_arg], vault

    if vault and vault.root:
        for cand in (vault.root / note_arg, vault.root / f"{note_arg}.md"):
            if cand.exists() and cand.is_file():
                content = cand.read_text(encoding="utf-8")
                st = cand.stat()
                try:
                    rel = cand.resolve().relative_to(vault.root.resolve()).as_posix()
                except ValueError:
                    rel = str(cand)
                note = parse_note_content(
                    content,
                    cand.stem,
                    file_rel=rel,
                    mtime=st.st_mtime,
                    created=_stat_created_ts(st),
                )
                return note, vault

    raise FileNotFoundError(f"Note not found: {note_arg}")


def run_ai_summarize(args: Any) -> int:
    """CLI handler: `schemarin ai summarize <note>`."""
    try:
        note, resolved_vault = _resolve_cli_note_and_vault(getattr(args, "note_path", None), getattr(args, "vault", None))
    except Exception as e:
        sys.stderr.write(f"Error: {e}\n")
        return 1

    eff_vault = getattr(args, "vault", None) or (str(resolved_vault.root) if resolved_vault and resolved_vault.root else None)
    force_fallback = getattr(args, "fallback", False)
    if force_fallback:
        assistant: AIAssistant | LocalHeuristicAssistant = LocalHeuristicAssistant()
        summary = assistant.summarize_note(note)
    else:
        cfg = resolve_ai_config(
            model=getattr(args, "model", None),
            vault_path=eff_vault,
        )
        assistant = AIAssistant(cfg)
        try:
            summary = assistant.summarize_note(note)
        except Exception as e:
            sys.stderr.write(f"Error during AI summarization: {e}\n")
            return 1

    if getattr(args, "json", False):
        payload = {
            "note_id": summary.note_id,
            "summary": summary.summary,
            "key_points": summary.key_points,
            "epistemic_status": summary.epistemic_status,
            "confidence_assessment": summary.confidence_assessment,
            "is_fallback": summary.is_fallback,
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0

    # Human-readable formatted text
    fallback_note = " [Local Heuristics]" if summary.is_fallback else ""
    sys.stdout.write(f"Summary for {summary.note_id} ({summary.epistemic_status}){fallback_note}:\n")
    sys.stdout.write(f"  {summary.summary}\n\n")
    if summary.key_points:
        sys.stdout.write("Key Epistemic Points:\n")
        for pt in summary.key_points:
            sys.stdout.write(f"  - {pt}\n")
    return 0


def run_ai_organize(args: Any) -> int:
    """CLI handler: `schemarin ai organize <note>`."""
    try:
        note, vault = _resolve_cli_note_and_vault(getattr(args, "note_path", None), getattr(args, "vault", None))
    except Exception as e:
        sys.stderr.write(f"Error: {e}\n")
        return 1

    eff_vault = getattr(args, "vault", None) or (str(vault.root) if vault and vault.root else None)
    force_fallback = getattr(args, "fallback", False)
    if force_fallback:
        assistant: AIAssistant | LocalHeuristicAssistant = LocalHeuristicAssistant()
        org = assistant.organize_note(note, vault)
    else:
        cfg = resolve_ai_config(
            model=getattr(args, "model", None),
            vault_path=eff_vault,
        )
        assistant = AIAssistant(cfg)
        try:
            org = assistant.organize_note(note, vault)
        except Exception as e:
            sys.stderr.write(f"Error during AI organization: {e}\n")
            return 1

    # Apply changes if --apply was passed and note file is available
    if getattr(args, "apply", False) and note.file:
        note_p = Path(note.file)
        if not note_p.is_absolute() and vault and vault.root:
            note_p = vault.root / note_p
        if note_p.exists():
            raw_disk_text = note_p.read_text(encoding="utf-8", errors="replace")
            if vault is not None:
                try:
                    from schemarin.history import snapshot_note

                    snapshot_note(vault, note, reason="pre_ai_cli_organize", content_override=raw_disk_text)
                except Exception:
                    pass
            note.type = org.recommended_type
            note.tags.update(org.recommended_tags)
            for c in org.extracted_claims:
                if not any(ec.id == c.id for ec in note.claims):
                    note.claims.append(c)
            _atomic_write_text(note_p, render_note_markdown(note, base_text=raw_disk_text))
            sys.stderr.write(f"[OK] Applied organization recommendations to {note_p}\n")

    if getattr(args, "json", False):
        payload = {
            "note_id": org.note_id,
            "recommended_type": org.recommended_type,
            "recommended_id": org.recommended_id,
            "reasoning": org.reasoning,
            "recommended_tags": org.recommended_tags,
            "extracted_claims": [
                {
                    "id": c.id,
                    "text": c.text,
                    "status": c.status,
                    "confidence": c.confidence,
                }
                for c in org.extracted_claims
            ],
            "suggested_links": [
                {
                    "target": l.target,
                    "relation": l.relation,
                    "weight": l.weight,
                }
                for l in org.suggested_links
            ],
            "is_fallback": org.is_fallback,
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0

    # Human-readable formatted text
    fallback_note = " [Local Heuristics]" if org.is_fallback else ""
    sys.stdout.write(f"Organization Recommendation for {org.note_id}{fallback_note}:\n")
    sys.stdout.write(f"  Recommended Typology: {org.recommended_type} ({org.recommended_id})\n")
    if org.reasoning:
        sys.stdout.write(f"  Reasoning:            {org.reasoning}\n")
    sys.stdout.write(f"  Recommended Tags:     #{' #'.join(org.recommended_tags)}\n")
    if org.extracted_claims:
        sys.stdout.write("  Extracted Claims:\n")
        for c in org.extracted_claims:
            conf_str = f", conf: {c.confidence}" if c.confidence is not None else ""
            sys.stdout.write(f"    - [{c.id}] {c.text} ({c.status}{conf_str})\n")
    if org.suggested_links:
        sys.stdout.write("  Suggested Links:\n")
        for l in org.suggested_links:
            sys.stdout.write(f"    - [[{l.target}]] ({l.relation}, weight={l.weight})\n")
    return 0


def run_ai_config(args: Any) -> int:
    """CLI handler: `schemarin ai config`."""
    raw_vault = getattr(args, "vault", None)
    eff_vault = raw_vault
    if eff_vault is None:
        v = _resolve_active_vault_fallback()
        if v is not None and v.root is not None:
            eff_vault = str(v.root)
    cfg, prof_id, prof_name = resolve_active_profile_info(vault_path=eff_vault)

    if getattr(args, "json", False):
        payload = {
            "active_profile": prof_id,
            "profile_name": prof_name,
            "api_key": mask_api_key(cfg.api_key),
            "base_url": cfg.base_url,
            "model": cfg.model,
            "timeout": cfg.timeout,
            "max_retries": cfg.max_retries,
            "fallback_to_heuristic": cfg.fallback_to_heuristic,
            "temperature": cfg.temperature,
            "max_tokens": cfg.max_tokens,
            "reasoning_effort": cfg.reasoning_effort,
            "embedding_model": cfg.embedding_model,
            "embedding_base_url": cfg.embedding_base_url,
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0

    sys.stdout.write("Schemarin AI Configuration:\n")
    sys.stdout.write(f"  Active Profile:        {prof_name} ({prof_id})\n")
    sys.stdout.write(f"  Base URL:              {cfg.base_url}\n")
    sys.stdout.write(f"  Model:                 {cfg.model}\n")
    sys.stdout.write(f"  API Key:               {mask_api_key(cfg.api_key) or '(not set)'}\n")
    sys.stdout.write(f"  Timeout:               {cfg.timeout}s\n")
    sys.stdout.write(f"  Max Retries:           {cfg.max_retries}\n")
    if cfg.temperature is not None:
        sys.stdout.write(f"  Temperature:           {cfg.temperature}\n")
    if cfg.max_tokens is not None:
        sys.stdout.write(f"  Max Tokens:            {cfg.max_tokens}\n")
    if cfg.reasoning_effort:
        sys.stdout.write(f"  Reasoning Effort:      {cfg.reasoning_effort}\n")
    if cfg.embedding_model:
        sys.stdout.write(f"  Embedding Model:       {cfg.embedding_model}\n")
    if cfg.embedding_base_url:
        sys.stdout.write(f"  Embedding Base URL:    {cfg.embedding_base_url}\n")
    sys.stdout.write(f"  Fallback to Heuristic: {cfg.fallback_to_heuristic}\n")
    return 0
