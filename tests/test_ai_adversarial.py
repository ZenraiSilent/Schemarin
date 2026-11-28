"""Adversarial stress-testing suite for schemarin.ai (Milestone 2 Challenge).

Covers:
1. parse_ai_json with extreme malformed JSON inputs:
   - Truncated JSON (missing braces, brackets, truncated strings)
   - Double-fenced markdown and nested code blocks
   - Markdown inside JSON string values
   - Escaped quotes, backslashes, unescaped characters
   - Multibyte Unicode (Thai, CJK, Emoji, RTL)
   - Primitive JSON types and non-dict JSON
   - Large payloads (1 MB+)
2. resolve_ai_config 5-tier precedence:
   - CLI arg > Env var > Config YAML > Base Defaults
   - SCHEMARIN_AI_* vs OPENAI_* fallbacks
   - Type coercion from config.yaml (bool, float, int) with and without PyYAML
   - Secret key masking in string repr and dict output
3. Offline degradation under simulated network failure:
   - URLError (connection refused, DNS failure)
   - HTTPError 500, 401, 404, 429
   - TimeoutError, socket.timeout, ConnectionResetError
   - HTML 502 Bad Gateway error page returned instead of JSON
   - Strict mode (fallback_to_heuristic=False) raising exceptions cleanly
4. CLI AI subcommands:
   - config, config --json, config with vault
   - summarize --fallback, summarize --json --fallback
   - organize --fallback, organize --json --fallback, organize --apply
   - Non-existent note error handling (exit code 1, no traceback)
   - Invalid action error handling (exit code 2)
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

import schemarin.ai as ai
import schemarin.cli as cli
from schemarin.model import Note


# ==============================================================================
# 1. Extreme Malformed JSON Tests (parse_ai_json)
# ==============================================================================


class TestParseAIJsonAdversarial:
    """Stress-test parse_ai_json with malformed, adversarial, and edge-case inputs."""

    def test_truncated_json_missing_brace(self):
        """Truncated JSON must never raise an unhandled exception and must return safe error dict."""
        raw = '{"summary": "Incomplete sentence that cut off midway'
        res = ai.parse_ai_json(raw)
        assert isinstance(res, dict)
        assert "error" in res or "raw_content" in res

    def test_truncated_json_in_array(self):
        raw = '{"summary": "Valid summary", "key_points": ["point 1", "point 2", '
        res = ai.parse_ai_json(raw)
        assert isinstance(res, dict)
        assert "error" in res

    def test_double_fenced_markdown(self):
        """Double-fenced markdown or nested markdown wrappers."""
        raw = """````markdown
```json
{
  "summary": "Deeply nested code block",
  "epistemic_status": "hypothesis"
}
```
````"""
        res = ai.parse_ai_json(raw)
        assert isinstance(res, dict)
        assert res.get("summary") == "Deeply nested code block"
        assert res.get("epistemic_status") == "hypothesis"

    def test_markdown_code_inside_json_string(self):
        """A JSON string containing markdown code fences must parse correctly."""
        raw = (
            "Here is the analysis:\n"
            '{\n'
            '  "summary": "Example code: ```python\\nprint(\'hello\')\\n``` inside summary",\n'
            '  "epistemic_status": "protocol"\n'
            '}\n'
            "End of analysis."
        )
        res = ai.parse_ai_json(raw)
        assert isinstance(res, dict)
        assert res.get("epistemic_status") == "protocol"
        assert "print('hello')" in res.get("summary", "")

    def test_escaped_quotes_and_backslashes(self):
        """Proper handling of escaped quotes and Windows path backslashes."""
        raw = r"""{
  "summary": "The note states: \"E = mc^2\" and points to C:\\Vault\\Notes\\con_relativity.md",
  "confidence_assessment": 0.99
}"""
        res = ai.parse_ai_json(raw)
        assert isinstance(res, dict)
        assert "E = mc^2" in res.get("summary", "")
        assert res.get("confidence_assessment") == 0.99

    def test_multibyte_unicode(self):
        """Unicode characters: Thai, CJK, Emoji, German umlauts, mathematical symbols."""
        raw = """{
  "summary": "ภาษาไทย: การทดสอบความถูกต้อง 🧠 🚀 知識圖譜 Äöüß ∑∫dx",
  "recommended_tags": ["ภาษาไทย", "知識圖譜", "emoji-test"]
}"""
        res = ai.parse_ai_json(raw)
        assert isinstance(res, dict)
        assert "ภาษาไทย" in res.get("summary", "")
        assert "🧠" in res.get("summary", "")
        assert "知識圖譜" in res.get("recommended_tags", [])

    def test_primitive_and_non_dict_json(self):
        """Non-dict JSON inputs should return safe dictionary with 'result'."""
        assert ai.parse_ai_json('"just a string"') == {"result": "just a string", "raw_content": '"just a string"'}
        assert ai.parse_ai_json("12345") == {"result": 12345, "raw_content": "12345"}
        assert ai.parse_ai_json("true") == {"result": True, "raw_content": "true"}
        assert ai.parse_ai_json("null") == {"result": None, "raw_content": "null"}
        list_res = ai.parse_ai_json('["tag1", "tag2"]')
        assert list_res == {"result": ["tag1", "tag2"], "raw_content": '["tag1", "tag2"]'}

    def test_none_and_empty_inputs(self):
        """None, empty string, and whitespace-only inputs."""
        res_none = ai.parse_ai_json(None)  # type: ignore[arg-type]
        assert "error" in res_none
        res_empty = ai.parse_ai_json("")
        assert "error" in res_empty
        res_ws = ai.parse_ai_json("   \n\t  ")
        assert "error" in res_ws

    def test_large_payload_parsing(self):
        """1MB valid JSON payload parses quickly without memory exhaustion."""
        large_summary = "A" * (1024 * 1024)  # 1 MB string
        payload = json.dumps({"summary": large_summary, "epistemic_status": "concept"})
        res = ai.parse_ai_json(payload)
        assert res.get("epistemic_status") == "concept"
        assert len(res.get("summary", "")) == 1024 * 1024

    def test_trailing_commas_in_nested_structures(self):
        """Trailing commas inside nested lists and objects."""
        raw = """{
  "summary": "Nested trailing comma test",
  "key_points": [
    "point 1",
    "point 2",
  ],
  "extracted_claims": [
    {"id": "c1", "text": "Claim 1",},
  ],
}"""
        res = ai.parse_ai_json(raw)
        assert res.get("summary") == "Nested trailing comma test"
        assert len(res.get("key_points", [])) == 2


# ==============================================================================
# 2. 5-Tier Configuration Precedence Tests (resolve_ai_config)
# ==============================================================================


class TestAIConfigPrecedenceAdversarial:
    """Stress-test 5-tier configuration resolution precedence."""

    @pytest.fixture
    def custom_vault(self):
        td = Path(tempfile.mkdtemp(prefix="adv_ai_vault_"))
        cfg_dir = td / ".schemarin"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "config.yaml").write_text(
            """ai:
  api_key: "sk-vault-cfg-key"
  base_url: "https://vault.custom.endpoint/v1"
  model: "vault-model"
  timeout: 45.0
  max_retries: 5
  fallback_to_heuristic: false
""",
            encoding="utf-8",
        )
        yield td
        shutil.rmtree(td, ignore_errors=True)

    def test_defaults_when_nothing_provided(self):
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            cfg = ai.resolve_ai_config()
            assert cfg.api_key == ""
            assert cfg.base_url == "https://api.openai.com/v1"
            assert cfg.model == "gpt-4o-mini"
            assert cfg.timeout == 30.0
            assert cfg.max_retries == 2
            assert cfg.fallback_to_heuristic is True

    def test_vault_config_overrides_defaults(self, custom_vault):
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            cfg = ai.resolve_ai_config(vault_path=custom_vault)
            assert cfg.api_key == "sk-vault-cfg-key"
            assert cfg.base_url == "https://vault.custom.endpoint/v1"
            assert cfg.model == "vault-model"
            assert cfg.timeout == 45.0
            assert cfg.max_retries == 5
            assert cfg.fallback_to_heuristic is False

    def test_schemarin_ai_env_var_fallback(self):
        """SCHEMARIN_AI_* env vars must work when OPENAI_* are not set."""
        env = {
            "SCHEMARIN_AI_KEY": "sk-schemarin-env-key",
            "SCHEMARIN_AI_BASE_URL": "http://schemarin.local:8080/v1",
            "SCHEMARIN_AI_MODEL": "schemarin-custom-v1",
        }
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            cfg = ai.resolve_ai_config()
            assert cfg.api_key == "sk-schemarin-env-key"
            assert cfg.base_url == "http://schemarin.local:8080/v1"
            assert cfg.model == "schemarin-custom-v1"

    def test_openai_env_overrides_vault_config(self, custom_vault):
        """OPENAI_* env vars override .schemarin/config.yaml."""
        env = {
            "OPENAI_API_KEY": "sk-env-override-key",
            "OPENAI_BASE_URL": "https://env.endpoint/v1",
            "OPENAI_MODEL": "env-model-3.5",
        }
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            cfg = ai.resolve_ai_config(vault_path=custom_vault)
            assert cfg.api_key == "sk-env-override-key"
            assert cfg.base_url == "https://env.endpoint/v1"
            assert cfg.model == "env-model-3.5"
            # Unset in env must still come from vault config
            assert cfg.timeout == 45.0
            assert cfg.max_retries == 5

    def test_cli_explicit_arg_overrides_all(self, custom_vault):
        """Explicit function args override env vars, vault config, and defaults."""
        env = {
            "OPENAI_API_KEY": "sk-env-key",
            "OPENAI_BASE_URL": "https://env.endpoint/v1",
            "OPENAI_MODEL": "env-model",
        }
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            cfg = ai.resolve_ai_config(
                api_key="sk-cli-explicit",
                base_url="https://cli.endpoint/v1",
                model="cli-model-pro",
                timeout=12.5,
                max_retries=1,
                fallback_to_heuristic=True,
                vault_path=custom_vault,
            )
            assert cfg.api_key == "sk-cli-explicit"
            assert cfg.base_url == "https://cli.endpoint/v1"
            assert cfg.model == "cli-model-pro"
            assert cfg.timeout == 12.5
            assert cfg.max_retries == 1
            assert cfg.fallback_to_heuristic is True

    def test_mask_api_key_edges(self):
        """API key masking edge cases: None, empty, whitespace, short, standard sk-."""
        assert ai.mask_api_key(None) == ""
        assert ai.mask_api_key("") == ""
        assert ai.mask_api_key("   ") == ""
        assert ai.mask_api_key("sk-1234567890abcdef") == "sk-***cdef"
        assert ai.mask_api_key("sk-short") == "sk-***"
        assert ai.mask_api_key("regularsecrettoken") == "***oken"
        assert ai.mask_api_key("abc") == "***"


# ==============================================================================
# 3. Simulated Network Failure & Offline Degradation Tests
# ==============================================================================


class TestOfflineDegradationAdversarial:
    """Stress-test offline degradation under various simulated network errors."""

    @pytest.fixture
    def test_note(self):
        return Note(
            id="clm_entropy_law",
            title="Second Law of Thermodynamics",
            type="claim",
            confidence=0.99,
            tags={"thermodynamics", "physics"},
            body="The total entropy of an isolated system can never decrease over time.\n\n"
                 "- [c_entropy] Entropy always increases in irreversible processes (empirical_fact, conf: 0.99)\n",
            links={},
            claims=[],
            governance="active",
        )

    def test_network_connection_refused_urllib_urlerror(self, test_note):
        """URLError (Connection Refused) must gracefully fall back without crash."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        with unittest.mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Connection refused")):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True
            assert "entropy" in summary.summary.lower()

            org = assistant.organize_note(test_note)
            assert org.is_fallback is True
            assert org.recommended_type in ("claim", "concept")

    def test_http_500_internal_server_error(self, test_note):
        """HTTP 500 from API endpoint must trigger heuristic fallback."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        err_fp = io.BytesIO(b'{"error": {"message": "Internal server error", "code": 500}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=500,
            msg="Internal Server Error",
            hdrs={},  # type: ignore[arg-type]
            fp=err_fp,
        )

        with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True
            assert "error" in summary.raw_response

            org = assistant.organize_note(test_note)
            assert org.is_fallback is True

    def test_http_401_unauthorized(self, test_note):
        """HTTP 401 (Invalid API key) must fall back gracefully with fallback_to_heuristic=True."""
        cfg = ai.AIConfig(api_key="sk-invalid-key", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        err_fp = io.BytesIO(b'{"error": {"message": "Incorrect API key provided", "type": "invalid_request_error"}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=401,
            msg="Unauthorized",
            hdrs={},  # type: ignore[arg-type]
            fp=err_fp,
        )

        with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True
            org = assistant.organize_note(test_note)
            assert org.is_fallback is True

    def test_http_429_rate_limit(self, test_note):
        """HTTP 429 (Rate limit) must fall back gracefully."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        err_fp = io.BytesIO(b'{"error": {"message": "Rate limit exceeded", "type": "insufficient_quota"}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=429,
            msg="Too Many Requests",
            hdrs={},  # type: ignore[arg-type]
            fp=err_fp,
        )

        with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

    def test_timeout_and_socket_errors(self, test_note):
        """Socket timeout and connection reset errors."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        with unittest.mock.patch("urllib.request.urlopen", side_effect=TimeoutError("Request timed out")):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

        with unittest.mock.patch("urllib.request.urlopen", side_effect=ConnectionResetError("Connection reset")):
            org = assistant.organize_note(test_note)
            assert org.is_fallback is True

    def test_html_502_bad_gateway_response(self, test_note):
        """Proxy returns 200 with HTML error page instead of JSON chat completion."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        html_body = b"<html><head><title>502 Bad Gateway</title></head><body><h1>Bad Gateway</h1></body></html>"
        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = html_body
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

    def test_empty_choices_in_response(self, test_note):
        """API returns 200 with empty choices list e.g. due to content filter."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps({"choices": []}).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

    def test_strict_mode_without_fallback_raises_exception(self, test_note):
        """When fallback_to_heuristic=False, exceptions must be raised cleanly to the caller."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=False)
        assistant = ai.AIAssistant(cfg)

        with unittest.mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Network down")):
            with pytest.raises(urllib.error.URLError):
                assistant.summarize_note(test_note)

            with pytest.raises(urllib.error.URLError):
                assistant.organize_note(test_note)


# ==============================================================================
# 4. CLI AI Commands Integration Tests
# ==============================================================================


class TestCLIAICommandsAdversarial:
    """Stress-test CLI AI commands across all flags, JSON outputs, and error states."""

    @pytest.fixture
    def test_vault(self):
        td = Path(tempfile.mkdtemp(prefix="adv_cli_ai_vault_"))
        note1 = td / "clm_gravity.md"
        note1.write_text(
            """---
id: clm_gravity
title: Gravitational Acceleration
type: claim
status: active
confidence: 0.98
tags:
  - physics
  - mechanics
---

Near the surface of the Earth, gravitational acceleration is approximately 9.81 m/s^2.
Related to [[con_classical_mechanics]].
""",
            encoding="utf-8",
        )
        yield td
        shutil.rmtree(td, ignore_errors=True)

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        old_stdout, old_stderr = sys.stdout, sys.stderr
        capture_out = io.StringIO()
        capture_err = io.StringIO()
        exit_code = 0
        try:
            sys.stdout = capture_out
            sys.stderr = capture_err
            ret = cli.main(argv)
            if isinstance(ret, int):
                exit_code = ret
        except SystemExit as exc:
            exit_code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr
        return exit_code, capture_out.getvalue(), capture_err.getvalue()

    def test_cli_ai_config_text_and_json(self, test_vault):
        """Test `schemarin ai config` and `schemarin ai config --json`."""
        code, out, err = self._run_cli(["ai", "config", "--vault", str(test_vault)])
        assert code == 0
        assert "Schemarin AI Configuration:" in out
        assert "Base URL:" in out

        code, out, err = self._run_cli(["ai", "config", "--vault", str(test_vault), "--json"])
        assert code == 0
        data = json.loads(out)
        assert "base_url" in data
        assert "model" in data
        assert "fallback_to_heuristic" in data

    def test_cli_ai_summarize_fallback_and_json(self, test_vault):
        """Test `schemarin ai summarize <note> --json --fallback`."""
        note_path = test_vault / "clm_gravity.md"
        code, out, err = self._run_cli([
            "ai", "summarize", str(note_path),
            "--vault", str(test_vault),
            "--fallback",
            "--json"
        ])
        assert code == 0
        data = json.loads(out)
        assert data["note_id"] == "clm_gravity"
        assert "gravitational acceleration" in data["summary"].lower()
        assert data["is_fallback"] is True

    def test_cli_ai_organize_fallback_and_json(self, test_vault):
        """Test `schemarin ai organize <note> --json --fallback`."""
        note_path = test_vault / "clm_gravity.md"
        code, out, err = self._run_cli([
            "ai", "organize", str(note_path),
            "--vault", str(test_vault),
            "--fallback",
            "--json"
        ])
        assert code == 0
        data = json.loads(out)
        assert data["note_id"] == "clm_gravity"
        assert data["recommended_type"] in ("claim", "concept")
        assert "physics" in data["recommended_tags"]
        assert any(link["target"] == "con_classical_mechanics" for link in data["suggested_links"])
        assert data["is_fallback"] is True

    def test_cli_ai_organize_apply(self, test_vault):
        """Test `schemarin ai organize <note> --fallback --apply` modifies file correctly."""
        note_path = test_vault / "clm_gravity.md"
        code, out, err = self._run_cli([
            "ai", "organize", str(note_path),
            "--vault", str(test_vault),
            "--fallback",
            "--apply"
        ])
        assert code == 0
        assert "Applied organization recommendations" in err

        # Verify file content on disk has updated tags or typologies
        content = note_path.read_text(encoding="utf-8")
        assert "physics" in content

    def test_cli_ai_non_existent_note_error(self, test_vault):
        """Specifying non-existent note should return 1 with clean error on stderr, no traceback."""
        code, out, err = self._run_cli([
            "ai", "summarize", "does_not_exist.md",
            "--vault", str(test_vault),
            "--fallback"
        ])
        assert code == 1
        assert "Error: Note not found: does_not_exist.md" in err
        assert "Traceback" not in err

    def test_cli_ai_invalid_subaction_error(self):
        """Calling `schemarin ai nonexistent` should return 2 with usage on stderr."""
        code, out, err = self._run_cli(["ai", "nonexistent"])
        # argparse subparser failure exits with 2
        assert code == 2


# ==============================================================================
# 5. TUI AIAssistantModal Integration Test
# ==============================================================================


@pytest.mark.asyncio
async def test_tui_ai_assistant_modal_invocation():
    """Verify that ctrl+a / action_ai_assistant pushes AIAssistantModal and handles escape dismiss."""
    from schemarin.app import VaultApp, AIAssistantModal
    from schemarin.model import demo_vault

    vault = demo_vault()
    app = VaultApp(vault)

    async with app.run_test() as pilot:
        await pilot.pause()
        # Trigger action_ai_assistant
        app.action_ai_assistant()
        await pilot.pause()

        assert isinstance(app.screen, AIAssistantModal), "AIAssistantModal should be active on screen"

        # Press escape to close modal
        await pilot.press("escape")
        await pilot.pause()

        assert not isinstance(app.screen, AIAssistantModal), "Modal should be dismissed on escape"


# ==============================================================================
# 6. Tier 5: Malformed YAML, Path Candidates & Extreme Value Hardening
# ==============================================================================


class TestAIConfigAdversarialCornerCases:
    """Stress-test malformed YAML, PyYAML fallback regex, and extreme retry/timeout values."""

    def test_malformed_yaml_syntax_recovers_to_defaults(self):
        """When config.yaml contains invalid YAML syntax, resolve_ai_config must recover gracefully."""
        td = Path(tempfile.mkdtemp(prefix="adv_malformed_yaml_"))
        try:
            cfg_dir = td / ".schemarin"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            (cfg_dir / "config.yaml").write_text(
                "ai: [unbalanced brackets ::: {\n  bad_yaml_content: %%% invalid\n",
                encoding="utf-8",
            )
            cfg = ai.resolve_ai_config(vault_path=td)
            assert cfg.base_url == "https://api.openai.com/v1"
            assert cfg.model == "gpt-4o-mini"
            assert cfg.timeout == 30.0
            assert cfg.fallback_to_heuristic is True
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_pyyaml_none_fallback_regex_parser(self):
        """When PyYAML is not available, the regex fallback parser correctly extracts settings."""
        td = Path(tempfile.mkdtemp(prefix="adv_regex_yaml_"))
        try:
            cfg_dir = td / ".schemarin"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            (cfg_dir / "config.yaml").write_text(
                "# Comment before\n"
                "ai:\n"
                "  # Comment inside\n"
                "  api_key: 'sk-regex-parsed'\n"
                "  base_url: 'http://custom-host:8000/v1'\n"
                "  model: custom-fast\n"
                "  timeout: 12.5\n"
                "  max_retries: 4\n"
                "  fallback_to_heuristic: false\n"
                "other_section:\n"
                "  foo: bar\n",
                encoding="utf-8",
            )
            with unittest.mock.patch.object(ai, "yaml", None):
                cfg = ai.resolve_ai_config(vault_path=td)
                assert cfg.api_key == "sk-regex-parsed"
                assert cfg.base_url == "http://custom-host:8000/v1"
                assert cfg.model == "custom-fast"
                assert cfg.timeout == 12.5
                assert cfg.max_retries == 4
                assert cfg.fallback_to_heuristic is False
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_candidate_config_paths(self):
        """_load_vault_ai_config checks .schemarin/config.yaml, .vault/config.yaml, and config.yaml."""
        # Test .vault/config.yaml
        td1 = Path(tempfile.mkdtemp(prefix="adv_cfg_dotvault_"))
        try:
            (td1 / ".vault").mkdir(parents=True, exist_ok=True)
            (td1 / ".vault" / "config.yaml").write_text("ai:\n  model: dot-vault-model\n", encoding="utf-8")
            cfg1 = ai.resolve_ai_config(vault_path=td1)
            assert cfg1.model == "dot-vault-model"
        finally:
            shutil.rmtree(td1, ignore_errors=True)

        # Test root config.yaml
        td2 = Path(tempfile.mkdtemp(prefix="adv_cfg_root_"))
        try:
            (td2 / "config.yaml").write_text("ai:\n  model: root-config-model\n", encoding="utf-8")
            cfg2 = ai.resolve_ai_config(vault_path=td2)
            assert cfg2.model == "root-config-model"
        finally:
            shutil.rmtree(td2, ignore_errors=True)

    def test_extreme_and_boundary_retry_and_timeout_values(self):
        """Handling extreme retry count and timeout boundaries."""
        cfg_extreme = ai.resolve_ai_config(timeout=86400.0, max_retries=1000000)
        assert cfg_extreme.timeout == 86400.0
        assert cfg_extreme.max_retries == 1000000

        cfg_zero = ai.resolve_ai_config(timeout=0.001, max_retries=0)
        assert cfg_zero.timeout == 0.001
        assert cfg_zero.max_retries == 0

        cfg_neg = ai.resolve_ai_config(timeout=-1.0, max_retries=-5)
        assert cfg_neg.timeout == -1.0
        assert cfg_neg.max_retries == -5


# ==============================================================================
# 7. Tier 5: HTTP Status Codes 403, 503, 504 & Strict Mode Hardening
# ==============================================================================


class TestHTTPStatusAdversarial:
    """Stress-test unhandled HTTP status codes: 403, 503, 504."""

    @pytest.fixture
    def test_note(self):
        return Note(
            id="clm_photoelectric",
            title="Photoelectric Effect",
            type="claim",
            confidence=0.99,
            tags={"physics", "quantum"},
            body="Electrons are emitted when light of sufficient frequency shines on a metal surface.\n\n"
                 "- [c_photon] Energy is quantized in discrete packets or photons (empirical_fact, conf: 0.99)\n",
            links={},
            claims=[],
            governance="active",
        )

    def test_http_403_forbidden_fallback(self, test_note):
        """HTTP 403 Forbidden must fall back to heuristics when fallback_to_heuristic=True."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        err_fp = io.BytesIO(b'{"error": {"message": "Access forbidden: country/region or IP disallowed", "type": "forbidden"}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=403,
            msg="Forbidden",
            hdrs={},  # type: ignore[arg-type]
            fp=err_fp,
        )

        with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True
            assert "electrons are emitted" in summary.summary.lower()

            org = assistant.organize_note(test_note)
            assert org.is_fallback is True

    def test_http_503_service_unavailable_fallback(self, test_note):
        """HTTP 503 Service Unavailable (e.g. model overloaded) must fall back to heuristics."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        err_fp = io.BytesIO(b'{"error": {"message": "Service overloaded. Please retry later.", "type": "service_unavailable"}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=503,
            msg="Service Unavailable",
            hdrs={},  # type: ignore[arg-type]
            fp=err_fp,
        )

        with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

            org = assistant.organize_note(test_note)
            assert org.is_fallback is True

    def test_http_504_gateway_timeout_fallback(self, test_note):
        """HTTP 504 Gateway Timeout must fall back to heuristics."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        err_fp = io.BytesIO(b'{"error": {"message": "Gateway timed out waiting for upstream LLM"}}')
        http_err = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=504,
            msg="Gateway Timeout",
            hdrs={},  # type: ignore[arg-type]
            fp=err_fp,
        )

        with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

    def test_strict_mode_raises_on_403_and_503(self, test_note):
        """When fallback_to_heuristic=False, HTTP 403 and 503 must be raised directly."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=False)
        assistant = ai.AIAssistant(cfg)

        for code in (403, 503):
            http_err = urllib.error.HTTPError(
                url="https://api.openai.com/v1/chat/completions",
                code=code,
                msg=f"Error {code}",
                hdrs={},  # type: ignore[arg-type]
                fp=io.BytesIO(b"error"),
            )
            with unittest.mock.patch("urllib.request.urlopen", side_effect=http_err):
                with pytest.raises(urllib.error.HTTPError):
                    assistant.summarize_note(test_note)
                with pytest.raises(urllib.error.HTTPError):
                    assistant.organize_note(test_note)


# ==============================================================================
# 8. Tier 5: Non-Dict Responses & Irregular Types
# ==============================================================================


class TestNonDictAndPrimitiveResponses:
    """Stress-test non-dict responses, arrays, scalars, and irregular schema types."""

    @pytest.fixture
    def test_note(self):
        return Note(
            id="con_special_relativity",
            title="Special Relativity",
            type="concept",
            body="The laws of physics are invariant in all inertial frames of reference.\n",
        )

    def test_fenced_json_array_triggers_fallback(self, test_note):
        """When LLM returns ```json [ ... ] ``` array, it must not crash and must trigger fallback."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{"message": {"content": "```json\n[\"item1\", \"item2\"]\n```"}}]
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(test_note)
            assert summary.is_fallback is True

            org = assistant.organize_note(test_note)
            assert org.is_fallback is True

    def test_unfenced_json_array_handled_safely(self, test_note):
        """When LLM returns raw unfenced array, parse_ai_json returns {'result': [...]}, gracefully handled."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{"message": {"content": "[\"item1\", \"item2\"]"}}]
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(test_note)
            assert summary.summary == "Note summary."
            assert summary.key_points == []

            org = assistant.organize_note(test_note)
            assert org.recommended_type == "concept"

    def test_comma_separated_tags_and_single_string_key_points(self, test_note):
        """When LLM returns tags as comma-separated string and key_points as single string."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        mock_llm_json = {
            "summary": "Special relativity asserts the constancy of light speed.",
            "key_points": "Single string key point rather than array",
            "epistemic_status": "theoretical_framework",
            "confidence_assessment": "0.97",
            "recommended_type": "concept",
            "recommended_id": "con_special_relativity",
            "recommended_tags": "relativity, physics, einstein",
            "extracted_claims": [
                {"id": "c1", "text": "Speed of light is invariant", "confidence": "0.99"}
            ],
            "suggested_links": [
                {"target": "con_lorentz_transformation"}
            ],
        }

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{"message": {"content": json.dumps(mock_llm_json)}}]
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(test_note)
            assert summary.key_points == ["Single string key point rather than array"]
            assert summary.confidence_assessment == 0.97

            org = assistant.organize_note(test_note)
            assert org.recommended_tags == ["relativity", "physics", "einstein"]
            assert len(org.extracted_claims) == 1
            assert org.extracted_claims[0].confidence == 0.99
            assert len(org.suggested_links) == 1
            assert org.suggested_links[0].relation == "relates"
            assert org.suggested_links[0].weight == 0.8

    def test_invalid_confidence_assessment_string(self, test_note):
        """When LLM returns confidence_assessment as non-numeric string 'high'."""
        cfg = ai.AIConfig(api_key="sk-test", fallback_to_heuristic=True)
        assistant = ai.AIAssistant(cfg)

        mock_llm_json = {
            "summary": "Test summary.",
            "confidence_assessment": "very_high",
        }
        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{"message": {"content": json.dumps(mock_llm_json)}}]
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
            summary = assistant.summarize_note(test_note)
            assert summary.confidence_assessment is None


# ==============================================================================
# 9. Tier 5: Missing Titles & Structural Anomalies
# ==============================================================================


class TestMissingTitlesAndStructuralAnomalies:
    """Stress-test notes with missing titles, empty bodies, and edge-case typologies."""

    def test_note_with_empty_title_and_empty_body(self):
        """A completely blank Note must not crash heuristics or OpenAI formatting."""
        heuristic = ai.LocalHeuristicAssistant()
        blank_note = Note(id="not_blank", title="", body="", type="note")

        summary = heuristic.summarize_note(blank_note)
        assert summary.summary == "Note summary generated via local heuristics."
        assert summary.epistemic_status == "hypothesis"

        org = heuristic.organize_note(blank_note)
        assert org.recommended_type == "note"
        # Preserves existing 'not_' prefix without duplicating it
        assert org.recommended_id == "not_blank"

    def test_note_with_headings_only_in_body(self):
        """A note where body contains only markdown headings (# Heading)."""
        heuristic = ai.LocalHeuristicAssistant()
        heading_note = Note(
            id="not_headings",
            title="Structural Outline",
            body="# Section 1\n## Section 1.1\n### Subsection\n",
            type="note",
        )
        summary = heuristic.summarize_note(heading_note)
        assert "Structural Outline" in summary.summary

    def test_raw_string_note_with_claims_and_parens(self):
        """Calling summarize_note or organize_note with raw text containing complex claims."""
        heuristic = ai.LocalHeuristicAssistant()
        raw_text = (
            "Empirical findings on quantum dot coherence:\n\n"
            "- [c1] Coherence time exceeds 10 microseconds (empirical_fact, conf: 0.95)\n"
            "- [c2] Dephasing is dominated by nuclear spins (disputed, conf: invalid_number)\n"
            "- [c3] Cryogenic cooling to 4K restores visibility (protocol)\n"
        )
        summary = heuristic.summarize_note(raw_text)
        assert summary.is_fallback is True
        assert len(summary.key_points) >= 3

        org = heuristic.organize_note(raw_text)
        assert len(org.extracted_claims) == 3
        # c2 should have fallback confidence (0.8) due to ValueError on 'invalid_number'
        assert org.extracted_claims[1].confidence == 0.8
        assert org.extracted_claims[1].status == "disputed"
        # c3 status is active because 'protocol' is a typology keyword, not in ('active', 'disputed', 'pending', 'deprecated')
        assert org.extracted_claims[2].status == "active"

    def test_unrecognized_prefix_keyword_classification(self):
        """Notes with unknown prefix and unclassified type fall back to structural/semantic keyword detection."""
        heuristic = ai.LocalHeuristicAssistant()

        # Procedure keyword
        note_prc = Note(id="xyz_123", title="Experiment", type="", body="The algorithm steps are detailed here.")
        assert heuristic.organize_note(note_prc).recommended_type == "procedure"

        # Place keyword
        note_plc = Note(id="xyz_456", title="Chamber Facility", type="", body="The laboratory chamber was prepared.")
        assert heuristic.organize_note(note_plc).recommended_type == "place"

        # Event keyword
        note_evt = Note(id="xyz_789", title="Summit", type="", body="The annual meeting and conference took place.")
        assert heuristic.organize_note(note_evt).recommended_type == "event"

        # Entity keyword
        note_ent = Note(id="xyz_999", title="Supercomputer", type="", body="The hardware and organization sponsor.")
        assert heuristic.organize_note(note_ent).recommended_type == "entity"


# ==============================================================================
# 10. Tier 5: TUI AIAssistantModal Full Action Coverage
# ==============================================================================


class TestTUIAIAssistantModalFullActionCoverage:
    """Validate full interactive action coverage of AIAssistantModal in Textual."""

    @pytest.fixture
    def custom_vault(self):
        td = Path(tempfile.mkdtemp(prefix="adv_modal_vault_"))
        note_file = td / "con_test.md"
        note_file.write_text(
            "---\nid: con_test\ntitle: Test Note\ntype: note\n---\nBody content\n",
            encoding="utf-8",
        )
        yield td
        shutil.rmtree(td, ignore_errors=True)

    @pytest.mark.asyncio
    async def test_modal_apply_tags_empty_warning(self):
        """Triggering action_apply_tags with no tags displays warning notification."""
        from schemarin.app import AIAssistantModal
        note = Note(id="con_test", title="Test", type="concept")
        modal = AIAssistantModal(note=note)
        # _org is None
        with unittest.mock.patch.object(modal, "notify") as mock_notify:
            modal.action_apply_tags()
            mock_notify.assert_called_with("No tags recommended to apply", severity="warning")

    @pytest.mark.asyncio
    async def test_modal_apply_all_empty_warning(self):
        """Triggering action_apply_all when _org is None displays warning notification."""
        from schemarin.app import AIAssistantModal
        note = Note(id="con_test", title="Test", type="concept")
        modal = AIAssistantModal(note=note)
        with unittest.mock.patch.object(modal, "notify") as mock_notify:
            modal.action_apply_all()
            mock_notify.assert_called_with("No analysis ready to apply", severity="warning")

    @pytest.mark.asyncio
    async def test_modal_apply_all_success_with_deduplication(self, custom_vault):
        """action_apply_all updates type, tags, and deduplicates existing claims."""
        from schemarin.app import AIAssistantModal
        from schemarin.model import load_vault, Claim

        vault = load_vault(custom_vault)
        note = vault.notes["con_test"]
        note.claims = [Claim(id="c1", text="Existing claim", status="active")]

        modal = AIAssistantModal(note=note, vault=vault)
        modal._org = ai.AIOrganization(
            note_id=note.id,
            recommended_type="concept",
            recommended_tags=["physics", "quantum_updated"],
            extracted_claims=[
                Claim(id="c1", text="Existing claim modified", status="active"),
                Claim(id="c2", text="Brand new claim", status="active", confidence=0.95),
            ],
        )

        with unittest.mock.patch.object(modal, "notify") as mock_notify, \
             unittest.mock.patch.object(modal, "dismiss") as mock_dismiss:
            modal.action_apply_all()
            assert note.type == "concept"
            assert "quantum_updated" in note.tags
            assert len(note.claims) == 2
            assert note.claims[1].id == "c2"
            mock_notify.assert_called()
            mock_dismiss.assert_called_with(None)

    @pytest.mark.asyncio
    async def test_modal_button_dispatch(self):
        """Clicking buttons triggers respective actions."""
        from schemarin.app import AIAssistantModal

        note = Note(id="con_test", title="Test", type="concept")
        modal = AIAssistantModal(note=note)

        # btn-ai-close
        with unittest.mock.patch.object(modal, "dismiss") as mock_dismiss:
            ev = unittest.mock.MagicMock()
            ev.button.id = "btn-ai-close"
            modal.on_button_pressed(ev)
            mock_dismiss.assert_called_with(None)

        # btn-ai-apply-tags
        with unittest.mock.patch.object(modal, "action_apply_tags") as mock_apply_tags:
            ev = unittest.mock.MagicMock()
            ev.button.id = "btn-ai-apply-tags"
            modal.on_button_pressed(ev)
            mock_apply_tags.assert_called_once()

        # btn-ai-apply-all
        with unittest.mock.patch.object(modal, "action_apply_all") as mock_apply_all:
            ev = unittest.mock.MagicMock()
            ev.button.id = "btn-ai-apply-all"
            modal.on_button_pressed(ev)
            mock_apply_all.assert_called_once()

        # btn-ai-fallback
        with unittest.mock.patch.object(modal, "action_run_heuristic") as mock_heuristic:
            ev = unittest.mock.MagicMock()
            ev.button.id = "btn-ai-fallback"
            modal.on_button_pressed(ev)
            mock_heuristic.assert_called_once()

    @pytest.mark.asyncio
    async def test_modal_without_vault(self):
        """AIAssistantModal instantiated without vault does not fail on _save_note_to_disk."""
        from schemarin.app import AIAssistantModal
        note = Note(id="con_standalone", title="Standalone", type="concept")
        modal = AIAssistantModal(note=note, vault=None)
        # Should execute safely without error
        modal._save_note_to_disk()



