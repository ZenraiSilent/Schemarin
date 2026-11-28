"""Shared pytest fixtures ensuring test isolation from user home configs."""
from __future__ import annotations

from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def _isolate_schemarin_profiles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Redirect ~/.schemarin/ configs and sandboxes to isolated per-test paths."""
    home_dir = tmp_path / ".schemarin"
    fake_profiles = home_dir / "profiles.json"
    fake_vaults = home_dir / "vaults.json"
    fake_guide = home_dir / "guide_vault"
    fake_diary = home_dir / "diary_vault"
    import schemarin.ai as ai_mod
    import schemarin.model as model_mod

    monkeypatch.setattr(ai_mod, "DEFAULT_PROFILES_PATH", fake_profiles)
    monkeypatch.setattr(model_mod, "DEFAULT_VAULTS_PATH", fake_vaults)
    monkeypatch.setattr(model_mod, "DEFAULT_GUIDE_VAULT_DIR", fake_guide)
    monkeypatch.setattr(model_mod, "DEFAULT_DIARY_VAULT_DIR", fake_diary)
    monkeypatch.setenv("SCHEMARIN_PROFILES_PATH", str(fake_profiles))
    monkeypatch.setenv("SCHEMARIN_VAULTS_PATH", str(fake_vaults))
    monkeypatch.setenv("SCHEMARIN_GUIDE_VAULT_PATH", str(fake_guide))
    monkeypatch.setenv("SCHEMARIN_DIARY_VAULT_PATH", str(fake_diary))
    try:
        import ai as root_ai_mod

        monkeypatch.setattr(root_ai_mod, "DEFAULT_PROFILES_PATH", fake_profiles)
    except ImportError:
        pass
    return fake_profiles
