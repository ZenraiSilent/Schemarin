"""Unit and End-to-End tests for schemarin.ai (OpenAI-compatible AI Assistant).

Test Areas:
1. Configuration resolution (env vars, vault config.yaml, defaults, precedence, secret masking).
2. Resilient JSON parsing (parse_ai_json with markdown fences, chatter, trailing commas).
3. Mocked offline API transport (request construction, summarize_note, organize_note).
4. Graceful offline degradation and LocalHeuristicAssistant fallback (missing keys, URLError, HTTPError).
5. CLI AI subcommands (schemarin ai summarize, schemarin ai organize, schemarin ai config).
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
import unittest.mock
import urllib.error

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _get_ai_module():
    """Import schemarin.ai or skip if Milestone 2 is not yet completed."""
    try:
        import schemarin.ai as ai

        return ai
    except ImportError:
        # Also check root ai.py if present
        try:
            import ai

            return ai
        except ImportError:
            return None


def _get_cli_module():
    """Import schemarin.cli or return None."""
    try:
        import schemarin.cli as cli

        return cli
    except ImportError:
        return None


# ==============================================================================
# Fixtures
# ==============================================================================


@pytest.fixture
def sample_note():
    """Create a mock Note object or load one from model.py for testing."""
    ai = _get_ai_module()
    if ai is None:
        pytest.skip("schemarin.ai not yet available (Milestone 2 in progress)")

    from model import Note

    return Note(
        id="con_quantum_annealing",
        title="Quantum Annealing and Optimization",
        type="concept",
        confidence=0.92,
        tags={"quantum", "physics", "optimization"},
        body="Quantum annealing is a metaheuristic for finding the global minimum of a given objective function over a given set of candidate solutions.\n\n"
        "It uses quantum fluctuations to explore complex energy landscapes.\n\n"
        "- [c_ising] The problem is mapped to an Ising spin glass Hamiltonian (empirical_fact, conf: 0.98)\n"
        "- [c_tunnel] Quantum tunneling allows traversing tall, narrow energy barriers (theoretical_framework, conf: 0.90)\n",
        links={},
        claims=[],
        governance="active",
    )


@pytest.fixture
def temp_ai_vault():
    """Create a temporary vault with .schemarin/config.yaml and sample notes."""
    temp_dir = Path(tempfile.mkdtemp(prefix="schemarin_ai_vault_"))
    try:
        schemarin_cfg_dir = temp_dir / ".schemarin"
        schemarin_cfg_dir.mkdir(parents=True, exist_ok=True)
        (schemarin_cfg_dir / "config.yaml").write_text(
            """git_autocommit: true
ai:
  api_key: "sk-yaml-vault-secret"
  base_url: "https://api.openai.com/v1"
  model: "gpt-4o-mini"
  timeout: 15.0
  fallback_to_heuristic: true
""",
            encoding="utf-8",
        )

        note_file = temp_dir / "con_quantum_annealing.md"
        note_file.write_text(
            """---
id: con_quantum_annealing
title: Quantum Annealing
type: concept
status: active
confidence: 0.90
tags:
  - quantum
  - physics
---

Quantum annealing solves optimization problems using quantum fluctuations.
Reference to [[con_thermodynamics]].
""",
            encoding="utf-8",
        )

        yield temp_dir
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ==============================================================================
# 1. Configuration Resolution Tests
# ==============================================================================


class TestAIConfigurationResolution:
    """Validate 5-tier configuration resolution precedence and secret handling."""

    def test_default_config_resolution(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available (Milestone 2 in progress)")

        # Clear environment variables
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            cfg = ai.resolve_ai_config()
            assert cfg.base_url.rstrip("/") == "https://api.openai.com/v1"
            assert cfg.model == "gpt-4o-mini"
            assert cfg.timeout >= 10.0
            assert cfg.fallback_to_heuristic is True

    def test_environment_variable_precedence(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        env_patch = {
            "OPENAI_API_KEY": "sk-env-test-key-12345",
            "OPENAI_BASE_URL": "http://localhost:11434/v1",
            "OPENAI_MODEL": "llama3.2:latest",
        }
        with unittest.mock.patch.dict(os.environ, env_patch, clear=True):
            cfg = ai.resolve_ai_config()
            assert cfg.api_key == "sk-env-test-key-12345"
            assert cfg.base_url == "http://localhost:11434/v1"
            assert cfg.model == "llama3.2:latest"

    def test_vault_config_yaml_loading(self, temp_ai_vault):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            cfg = ai.resolve_ai_config(vault_path=temp_ai_vault)
            assert cfg.api_key == "sk-yaml-vault-secret"
            assert cfg.timeout == 15.0

    def test_cli_explicit_arg_overrides_everything(self, temp_ai_vault):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        env_patch = {"OPENAI_API_KEY": "sk-env-key", "OPENAI_MODEL": "gpt-env"}
        with unittest.mock.patch.dict(os.environ, env_patch):
            cfg = ai.resolve_ai_config(
                api_key="sk-explicit-cli-key",
                model="deepseek-r1",
                vault_path=temp_ai_vault,
            )
            assert cfg.api_key == "sk-explicit-cli-key", "Explicit argument must override environment and config"
            assert cfg.model == "deepseek-r1"

    def test_api_key_masking_security(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        cfg = ai.AIConfig(api_key="sk-live-super-secret-key-99887766")
        repr_str = repr(cfg)
        assert "super-secret" not in repr_str, "Plaintext API key must not be exposed in AIConfig repr"
        if hasattr(ai, "mask_api_key"):
            masked = ai.mask_api_key("sk-live-super-secret-key-99887766")
            assert "super-secret" not in masked
            assert masked.startswith("sk-") or "***" in masked


# ==============================================================================
# 2. Resilient JSON Parsing Tests (parse_ai_json)
# ==============================================================================


class TestDefensiveJSONParser:
    """Validate parse_ai_json against clean JSON, markdown fences, and LLM chatter."""

    def test_parse_clean_json(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        raw = '{"summary": "A clean abstract", "confidence_assessment": 0.85}'
        data = ai.parse_ai_json(raw)
        assert data["summary"] == "A clean abstract"
        assert data["confidence_assessment"] == 0.85

    def test_parse_markdown_fenced_json(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        raw = """```json
{
  "summary": "Fenced summary content",
  "epistemic_status": "hypothesis"
}
```"""
        data = ai.parse_ai_json(raw)
        assert data["summary"] == "Fenced summary content"
        assert data["epistemic_status"] == "hypothesis"

    def test_parse_json_with_conversational_chatter(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        raw = """Sure, here is the structured analysis of the note:
{
  "recommended_type": "concept",
  "recommended_id": "con_entropy"
}
I hope this helps your vault organization!"""
        data = ai.parse_ai_json(raw)
        assert data["recommended_type"] == "concept"
        assert data["recommended_id"] == "con_entropy"

    def test_parse_json_with_trailing_commas(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        raw = """{
  "tags": ["physics", "entropy",],
  "reasoning": "Valid with trailing comma",
}"""
        data = ai.parse_ai_json(raw)
        assert "physics" in data.get("tags", [])
        assert data.get("reasoning") == "Valid with trailing comma"

    def test_parse_invalid_text_returns_safe_error_dict(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        raw = "I am unable to analyze this document as an AI language model."
        data = ai.parse_ai_json(raw)
        assert isinstance(data, dict)
        assert "error" in data or "raw_content" in data


# ==============================================================================
# 3. Mocked Offline API Transport Tests
# ==============================================================================


class TestMockedOpenAIClientTransport:
    """Validate HTTP client request formation and response deserialization using urllib mock."""

    def test_openai_client_request_construction(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        cfg = ai.AIConfig(
            api_key="sk-test-token-xyz",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
        )
        client = ai.OpenAICompatibleClient(cfg)

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": '{"result": "ok"}'}}]}
        ).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
            resp = client.chat_completion(
                messages=[{"role": "user", "content": "Analyze this note"}],
                json_mode=True,
            )
            assert mock_urlopen.called
            req = mock_urlopen.call_args[0][0]

            assert req.full_url == "https://api.openai.com/v1/chat/completions"
            assert req.get_header("Authorization") == "Bearer sk-test-token-xyz"
            assert req.get_header("Content-type") == "application/json"

            body = json.loads(req.data.decode("utf-8"))
            assert body["model"] == "gpt-4o-mini"
            assert body.get("response_format") == {"type": "json_object"}
            assert resp["choices"][0]["message"]["content"] == '{"result": "ok"}'

    def test_summarize_note_mocked_success(self, sample_note):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        cfg = ai.AIConfig(api_key="sk-test-token")
        assistant = ai.AIAssistant(cfg) if hasattr(ai, "AIAssistant") else ai.AIService(cfg)

        mock_llm_json = {
            "summary": "Quantum annealing finds global optima using quantum fluctuations.",
            "key_points": [
                "Maps optimization problems to Ising spin glass Hamiltonian",
                "Tunneling overcomes tall narrow energy barriers",
            ],
            "epistemic_status": "theoretical_framework",
            "confidence_assessment": 0.94,
        }

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(mock_llm_json)}}]}
        ).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(sample_note)
            assert isinstance(summary, ai.AISummary)
            assert "Quantum annealing" in summary.summary
            assert len(summary.key_points) == 2
            assert summary.epistemic_status == "theoretical_framework"
            assert summary.confidence_assessment == 0.94
            assert summary.is_fallback is False

    def test_organize_note_mocked_success(self, sample_note):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        cfg = ai.AIConfig(api_key="sk-test-token")
        assistant = ai.AIAssistant(cfg) if hasattr(ai, "AIAssistant") else ai.AIService(cfg)

        mock_llm_json = {
            "recommended_type": "concept",
            "recommended_id": "con_quantum_annealing",
            "reasoning": "The note describes a computational optimization paradigm.",
            "recommended_tags": ["quantum-computing", "physics", "optimization"],
            "extracted_claims": [
                {
                    "id": "c1",
                    "text": "Tunneling enables navigating narrow barrier landscapes",
                    "status": "active",
                    "confidence": 0.95,
                }
            ],
            "suggested_links": [
                {
                    "target": "con_thermodynamics",
                    "relation": "relates",
                    "weight": 0.85,
                }
            ],
        }

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(mock_llm_json)}}]}
        ).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            org = assistant.organize_note(sample_note)
            assert isinstance(org, ai.AIOrganization)
            assert org.recommended_type == "concept"
            assert org.recommended_id == "con_quantum_annealing"
            assert "quantum-computing" in org.recommended_tags
            assert len(org.extracted_claims) >= 1
            assert len(org.suggested_links) >= 1
            assert org.suggested_links[0].target == "con_thermodynamics"
            assert org.is_fallback is False


# ==============================================================================
# 4. Graceful Offline Degradation & Local Heuristics Tests
# ==============================================================================


class TestGracefulOfflineAndFallback:
    """Validate zero-crash behavior and LocalHeuristicAssistant when offline or without credentials."""

    def test_offline_fallback_when_no_api_key(self, sample_note):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        # Zero API key configured
        cfg = ai.AIConfig(api_key="", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg) if hasattr(ai, "AIAssistant") else ai.AIService(cfg)

        summary = assistant.summarize_note(sample_note)
        assert summary is not None
        assert summary.is_fallback is True
        assert len(summary.summary) > 0

    def test_offline_fallback_on_network_error(self, sample_note):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        cfg = ai.AIConfig(api_key="sk-test-token", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg) if hasattr(ai, "AIAssistant") else ai.AIService(cfg)

        # Simulate network failure (e.g. airplane mode or DNS failure)
        with unittest.mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Network unreachable")):
            summary = assistant.summarize_note(sample_note)
            assert summary is not None
            assert summary.is_fallback is True
            assert len(summary.summary) > 0

    def test_local_heuristic_summarizer_logic(self, sample_note):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        heuristic = ai.LocalHeuristicAssistant()
        summary = heuristic.summarize_note(sample_note)

        assert isinstance(summary, ai.AISummary)
        assert summary.is_fallback is True
        # Must extract lead paragraph and claims as key points
        assert "Quantum annealing" in summary.summary
        assert len(summary.key_points) >= 1

    def test_local_heuristic_organizer_typology_and_tags(self, sample_note):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        heuristic = ai.LocalHeuristicAssistant()
        org = heuristic.organize_note(sample_note)

        assert isinstance(org, ai.AIOrganization)
        assert org.is_fallback is True
        assert org.recommended_type == "concept"
        assert org.recommended_id == "con_quantum_annealing"
        # Should pick up tags from note and body
        assert any(t in org.recommended_tags for t in ("quantum", "physics", "optimization"))


# ==============================================================================
# 5. CLI AI Subcommands Integration Tests
# ==============================================================================


class TestCLIAISubcommands:
    """Validate schemarin ai summarize / organize / config CLI invocations."""

    def test_cli_ai_help(self):
        cli = _get_cli_module()
        if cli is None:
            pytest.skip("schemarin.cli not yet available")

        from tests.test_packaging_and_cli import run_cli_in_process

        code, out, err = run_cli_in_process(["ai", "--help"])
        assert code == 0
        assert "ai" in out.lower()
        for sub in ("summarize", "organize"):
            assert sub in out.lower()

    def test_cli_ai_summarize_mocked(self, temp_ai_vault):
        cli = _get_cli_module()
        ai = _get_ai_module()
        if cli is None or ai is None:
            pytest.skip("schemarin.cli or schemarin.ai not yet available")

        from tests.test_packaging_and_cli import run_cli_in_process

        mock_llm_json = {
            "summary": "Mocked CLI summary for quantum annealing.",
            "key_points": ["Point 1", "Point 2"],
            "epistemic_status": "concept",
            "confidence_assessment": 0.9,
        }
        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(mock_llm_json)}}]}
        ).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        note_path = temp_ai_vault / "con_quantum_annealing.md"
        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            code, out, err = run_cli_in_process(
                ["ai", "summarize", str(note_path), "--vault", str(temp_ai_vault), "--json"]
            )
            assert code == 0
            data = json.loads(out)
            assert "summary" in data
            assert "Mocked CLI summary" in data["summary"]

    def test_cli_ai_organize_mocked(self, temp_ai_vault):
        cli = _get_cli_module()
        ai = _get_ai_module()
        if cli is None or ai is None:
            pytest.skip("schemarin.cli or schemarin.ai not yet available")

        from tests.test_packaging_and_cli import run_cli_in_process

        mock_llm_json = {
            "recommended_type": "concept",
            "recommended_id": "con_quantum_annealing",
            "reasoning": "CLI organization mock.",
            "recommended_tags": ["quantum", "physics"],
            "extracted_claims": [],
            "suggested_links": [],
        }
        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(mock_llm_json)}}]}
        ).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        note_path = temp_ai_vault / "con_quantum_annealing.md"
        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            code, out, err = run_cli_in_process(
                ["ai", "organize", str(note_path), "--vault", str(temp_ai_vault), "--json"]
            )
            assert code == 0
            data = json.loads(out)
            assert data["recommended_type"] == "concept"

    def test_cli_ai_summarize_fallback(self, temp_ai_vault):
        cli = _get_cli_module()
        ai = _get_ai_module()
        if cli is None or ai is None:
            pytest.skip("schemarin.cli or schemarin.ai not yet available")

        from tests.test_packaging_and_cli import run_cli_in_process

        note_path = temp_ai_vault / "con_quantum_annealing.md"
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            code, out, err = run_cli_in_process(
                ["ai", "summarize", str(note_path), "--vault", str(temp_ai_vault), "--fallback"]
            )
            assert code == 0
            assert "quantum annealing" in (out + err).lower()

    def test_cli_ai_config_display(self, temp_ai_vault):
        cli = _get_cli_module()
        ai = _get_ai_module()
        if cli is None or ai is None:
            pytest.skip("schemarin.cli or schemarin.ai not yet available")

        from tests.test_packaging_and_cli import run_cli_in_process

        code, out, err = run_cli_in_process(["ai", "config", "--vault", str(temp_ai_vault)])
        assert code == 0
        # Secret key should NOT appear in plain text
        assert "sk-yaml-vault-secret" not in out

    def test_external_vault_note_disk_updates(self, temp_ai_vault):
        """Assert note disk updates when vault.root != Path.cwd() in both AIAssistantModal and CLI organize --apply."""
        cli = _get_cli_module()
        ai = _get_ai_module()
        if cli is None or ai is None:
            pytest.skip("schemarin.cli or schemarin.ai not yet available")

        from schemarin.app import AIAssistantModal
        from schemarin.model import load_vault
        from tests.test_packaging_and_cli import run_cli_in_process

        # 1. Assert AIAssistantModal._save_note_to_disk writes to disk when vault.root != cwd
        vault = load_vault(temp_ai_vault)
        note = vault.notes["con_quantum_annealing"]
        modal = AIAssistantModal(note=note, vault=vault)
        note.tags.add("external_vault_test_tag")
        modal._save_note_to_disk()

        note_file = temp_ai_vault / "con_quantum_annealing.md"
        saved_text = note_file.read_text(encoding="utf-8")
        assert "external_vault_test_tag" in saved_text

        # 2. Assert CLI organize --apply updates disk when vault.root != cwd
        code, out, err = run_cli_in_process(
            ["ai", "organize", "con_quantum_annealing", "--vault", str(temp_ai_vault), "--fallback", "--apply"]
        )
        assert code == 0
        assert "applied organization recommendations" in err.lower()
        updated_text = note_file.read_text(encoding="utf-8")
        assert "tags:" in updated_text


# ==============================================================================
# 5. Multi-Profile Management, Provider Presets & Keyless Localhost Tests
# ==============================================================================


class TestAIProfilesAndPresets:
    """Validate multi-profile storage, precedence, presets & keyless local endpoints."""

    def test_provider_presets_present(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        for key in ("deepseek", "gemini", "groq", "openai", "openrouter", "lmstudio", "ollama", "custom"):
            assert key in ai.PROVIDER_PRESETS
            preset = ai.PROVIDER_PRESETS[key]
            assert preset["base_url"] and "default_model" in preset and preset["label"]
        assert ai.PROVIDER_PRESETS["ollama"]["requires_key"] is False
        assert ai.PROVIDER_PRESETS["lmstudio"]["requires_key"] is False
        assert ai.PROVIDER_PRESETS["gemini"]["requires_key"] is True
        assert "generativelanguage.googleapis.com" in ai.PROVIDER_PRESETS["gemini"]["base_url"]

        # Verify ordering: Cloud A-Z -> Local A-Z -> Custom last
        keys = list(ai.PROVIDER_PRESETS.keys())
        assert keys[-1] == "custom"
        non_custom = keys[:-1]
        cloud_keys = [k for k in non_custom if ai.PROVIDER_PRESETS[k]["requires_key"]]
        local_keys = [k for k in non_custom if not ai.PROVIDER_PRESETS[k]["requires_key"]]
        assert non_custom == cloud_keys + local_keys
        assert cloud_keys == sorted(cloud_keys, key=lambda k: ai.PROVIDER_PRESETS[k]["label"].lower())
        assert local_keys == sorted(local_keys, key=lambda k: ai.PROVIDER_PRESETS[k]["label"].lower())

    def test_model_display_formatting_and_no_model_offline(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        assert ai.format_model_display_name("gemini-4-hydrogen") == "Gemini 4 Hydrogen"
        assert ai.format_model_display_name("claude-opus-5.5") == "Claude Opus 5.5"
        assert ai.format_model_display_name("anthropic/claude-opus-5.5") == "Claude Opus 5.5"
        assert ai.format_model_display_name("google/gemini-2.5-flash") == "Gemini 2.5 Flash"
        assert ai.format_model_display_name("llama3.2") == "Llama 3.2"
        assert ai.format_model_display_name("") == "no model"

        mode_off, lbl_off = ai.describe_ai_mode(
            ai.AIConfig(api_key="", base_url="https://api.openai.com/v1", model="gpt-4o-mini")
        )
        assert (mode_off, lbl_off) == ("offline", "no model")

        mode_empty, lbl_empty = ai.describe_ai_mode(
            ai.AIConfig(api_key="sk-test", base_url="https://api.openai.com/v1", model="")
        )
        assert (mode_empty, lbl_empty) == ("offline", "no model")

        mode_gem, lbl_gem = ai.describe_ai_mode(
            ai.AIConfig(
                api_key="AIza-test",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                model="gemini-4-hydrogen",
            )
        )
        assert (mode_gem, lbl_gem) == ("cloud", "Gemini 4 Hydrogen")

    def test_profile_crud_and_precedence(self, temp_ai_vault, tmp_path):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        store_path = tmp_path / "custom_profiles.json"
        active_id, profiles = ai.load_profiles_store(store_path)
        assert active_id == "auto"
        assert profiles == {}

        p_local = ai.AIProfile(
            id=ai.slugify_profile_id("My Local Ollama"),
            name="My Local Ollama",
            provider="ollama",
            base_url="http://localhost:11434/v1",
            model="qwen2.5:7b",
            api_key="",
        )
        assert p_local.id == "my-local-ollama"
        assert "qwen2.5:7b" in repr(p_local)

        ai.upsert_profile(p_local, activate=True, profiles_path=store_path)
        active_id, profiles = ai.load_profiles_store(store_path)
        assert active_id == "my-local-ollama"
        assert "my-local-ollama" in profiles

        # Profile overrides env and vault yaml, while explicit kwargs override profile
        env_patch = {"OPENAI_API_KEY": "sk-env-secret", "OPENAI_MODEL": "gpt-env"}
        with unittest.mock.patch.dict(os.environ, env_patch, clear=True):
            cfg, pid, pname = ai.resolve_active_profile_info(
                vault_path=temp_ai_vault, profiles_path=store_path
            )
            assert pid == "my-local-ollama"
            assert pname == "My Local Ollama"
            assert cfg.model == "qwen2.5:7b"
            assert cfg.base_url == "http://localhost:11434/v1"

            mode, label = ai.describe_ai_mode(cfg, pname)
            assert mode == "local"
            assert label == "Qwen 2.5 7B"

            cfg_override = ai.resolve_ai_config(
                model="explicit-override",
                vault_path=temp_ai_vault,
                profiles_path=store_path,
            )
            assert cfg_override.model == "explicit-override"

            # Switching back to auto falls back to env/vault hierarchy
            ai.set_active_profile("auto", profiles_path=store_path)
            cfg_auto, pid_auto, _ = ai.resolve_active_profile_info(
                vault_path=temp_ai_vault, profiles_path=store_path
            )
            assert pid_auto == "auto"
            assert cfg_auto.model == "gpt-env"

        ai.delete_profile("my-local-ollama", profiles_path=store_path)
        active_id, profiles = ai.load_profiles_store(store_path)
        assert active_id == "auto"
        assert profiles == {}

    def test_keyless_localhost_runs_http_and_connection_test(self):
        ai = _get_ai_module()
        if ai is None:
            pytest.skip("schemarin.ai not yet available")

        from schemarin.model import Note

        local_cfg = ai.AIConfig(
            api_key="",
            base_url="http://localhost:11434/v1",
            model="llama3.2",
        )
        mode, _ = ai.describe_ai_mode(local_cfg)
        assert mode == "local"

        mock_ok_resp = unittest.mock.MagicMock()
        mock_ok_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps({
                "summary": "Local Ollama summary",
                "key_claims": ["Point 1"],
                "epistemic_status": "protocol",
                "confidence_assessment": 0.9,
            })}}]}
        ).encode("utf-8")
        mock_ok_resp.__enter__.return_value = mock_ok_resp

        note = Note(id="n1", title="Local Test", body="Testing local endpoint inference without API key.")
        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_ok_resp) as mocked:
            summary = ai.AIAssistant(local_cfg).summarize_note(note)
            assert mocked.called
            assert summary.is_fallback is False
            assert summary.summary == "Local Ollama summary"

            ok, msg = ai.test_ai_connection(local_cfg)
            assert ok is True
            assert "llama3.2" in msg

        # Non-local endpoint without API key must refuse cleanly without network call
        remote_no_key = ai.AIConfig(api_key="", base_url="https://api.openai.com/v1", model="gpt-4o-mini")
        with unittest.mock.patch("urllib.request.urlopen") as mocked:
            ok_remote, msg_remote = ai.test_ai_connection(remote_no_key)
            assert ok_remote is False
            assert "No API key" in msg_remote
            assert not mocked.called


