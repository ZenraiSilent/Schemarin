"""
Unit and integration tests for Milestone Tasks R1 through R5 Refactor and Polish.

Covers:
- R1: Theme Palette Alignment & Glyph Cleanup
- R2: Tooltip & Hover Popup Removal
- R3: Primary Recycle Bin Placement in Topbar & Home Stats
- R4: AI Assistant End-to-End Verification, Retries & Robustness
- R5: Standard API Provider Presets & Anthropic Message Translation
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import tempfile
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

import pytest
from textual.widgets import Button, ContentSwitcher

import schemarin.ai as ai
from schemarin.app import (
    AIAssistantModal,
    AIProfileBadge,
    AIProfileModal,
    FloatingPaneToggle,
    RecycleBinModal,
    VAULT_DARK,
    VAULT_LIGHT,
    VaultApp,
    VaultFooter,
    _ActionChip,
)
from schemarin.graph import PALETTES
from schemarin.history import move_note_to_trash, snapshot_note, trash_count
from schemarin.model import Note, demo_vault, load_vault


# ==============================================================================
# R1: Theme Palette Alignment & Glyph Cleanup Tests
# ==============================================================================

class TestR1ThemePaletteAndGlyphCleanup:
    """Verifies palette token resolution on modals and complete removal of prohibited emojis."""

    def test_modal_pal_properties_dark_and_light(self):
        """Verify that AIProfileModal, RecycleBinModal, and AIAssistantModal expose .pal property."""
        v = demo_vault()
        app = VaultApp(v)
        app.register_theme(VAULT_DARK)
        app.register_theme(VAULT_LIGHT)
        note = next(iter(v.notes.values()))

        prof_modal = AIProfileModal(vault=v)
        prof_modal._app = app
        trash_modal = RecycleBinModal(vault=v)
        trash_modal._app = app
        ai_modal = AIAssistantModal(note=note, vault=v)
        ai_modal._app = app

        # Test Dark mode palette tokens
        app.theme = "vault-dark"
        assert prof_modal.pal == PALETTES[True]
        assert trash_modal.pal == PALETTES[True]
        assert ai_modal.pal == PALETTES[True]
        assert "accent" in prof_modal.pal
        assert "warn" in trash_modal.pal
        assert "error" in ai_modal.pal

        # Test Light mode palette tokens
        app.theme = "vault-light"
        assert prof_modal.pal == PALETTES[False]
        assert trash_modal.pal == PALETTES[False]
        assert ai_modal.pal == PALETTES[False]

    def test_profile_modal_set_status_resolves_tokens(self):
        """Verify _set_status maps color semantics to palette hex tokens without raw color names."""
        v = demo_vault()
        app = VaultApp(v)
        app.register_theme(VAULT_DARK)
        app.theme = "vault-dark"
        modal = AIProfileModal(vault=v)
        modal._app = app

        mock_static = MagicMock()
        with patch.object(modal, "query_one", return_value=mock_static):
            modal._set_status("Success message", "green")
            args, _ = mock_static.update.call_args
            rendered_text = args[0]
            # Style should resolve to palette accent hex code (#7CE0C3)
            assert str(rendered_text.style) == PALETTES[True]["accent"]

            modal._set_status("Warning message", "yellow")
            args, _ = mock_static.update.call_args
            assert str(args[0].style) == PALETTES[True]["warn"]

            modal._set_status("Error message", "red")
            args, _ = mock_static.update.call_args
            assert str(args[0].style) == PALETTES[True]["error"]

    def test_no_prohibited_emojis_in_source_views(self):
        """Verify that prohibited emoji glyphs (↻, ⚙, ✓, ✎, 💬, ✖, 🗑, ⚡, ✔, ✗, ↩, ⚠) are eliminated from app.py."""
        app_path = Path(__file__).resolve().parent.parent / "schemarin" / "app.py"
        content = app_path.read_text(encoding="utf-8")
        prohibited = set("↻⚙✓✎💬✖🗑⚡✔✗↩⚠")
        found = [char for char in content if char in prohibited]
        assert not found, f"Prohibited emoji glyphs still found in app.py: {set(found)}"

    def test_epistemic_typology_shapes_preserved(self):
        """Verify that core epistemic 1-cell shapes (◆, ●, ▲, ■, ▸, ◈, ○) remain intact."""
        v = demo_vault()
        app = VaultApp(v)
        for nid, note in v.notes.items():
            glyph = app._glyph(note)
            assert glyph in ("◆", "●", "▲", "■", "▸", "◈", "○")


# ==============================================================================
# R2: Tooltip & Hover Popup Removal Tests
# ==============================================================================

class TestR2TooltipRemoval:
    """Verifies that intrusive tooltips and hover popups are removed from HUD toggles and footer."""

    def test_floating_pane_toggle_tooltips_disabled(self):
        """Verify FloatingPaneToggle initializes with tooltip=None and update does not re-enable it."""
        toggle = FloatingPaneToggle("Files ▸", "toggle_left_sidebar")
        assert toggle.tooltip is None

        v = demo_vault()
        app = VaultApp(v)
        app._update_floating_toggle(toggle, "◂ Files", "Collapse file tree (^b)", 10)
        assert toggle.tooltip is None

    @pytest.mark.asyncio
    async def test_footer_secondary_controls_tooltips_disabled(self):
        """Verify AIProfileBadge and secondary FooterKeys have no intrusive tooltips."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test() as pilot:
            for _ in range(50):
                if app.query(AIProfileBadge):
                    break
                await pilot.pause(0.05)
            badge = app.query_one(AIProfileBadge)
            assert badge.tooltip is None

            footer = app.query_one(VaultFooter)
            right_box = footer.query_one("#footer-right")
            for child in right_box.children:
                assert getattr(child, "tooltip", None) is None


# ==============================================================================
# R3: Primary Recycle Bin Placement Tests
# ==============================================================================

class TestR3PrimaryRecycleBinPlacement:
    """Verifies topbar trash widget mounting, live count update, and workbench footer cleanup."""

    @pytest.mark.asyncio
    async def test_topbar_trash_widget_mounted_and_updates(self):
        """Verify #topbar-trash is mounted in global #topbar and dynamically reflects trash count."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test() as pilot:
            await pilot.pause()
            tb_trash = app.query_one("#topbar-trash", _ActionChip)
            assert tb_trash is not None
            # Initially 0 items
            assert "Trash (0)" in str(tb_trash.render())

            # Soft-delete a note
            note = next(iter(v.notes.values()))
            move_note_to_trash(v, note, reason="test_delete")
            app._render_topbar()
            await pilot.pause()

            # Now reflects updated count
            rendered = str(tb_trash.render())
            assert "Trash" in rendered
            assert f"({trash_count(v)})" in rendered

    @pytest.mark.asyncio
    async def test_topbar_trash_shortcut_opens_modal(self):
        """Verify focusing and activating #topbar-trash opens RecycleBinModal."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one("#topbar-trash").focus()
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, RecycleBinModal)

    @pytest.mark.asyncio
    async def test_home_stats_surfaces_trash_count(self):
        """Verify Home screen #stats dashboard surfaces deleted note count."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test() as pilot:
            await pilot.pause()
            stats_widget = app.query_one("#stats")
            stats_text = str(stats_widget.render())
            assert "trash" in stats_text

    @pytest.mark.asyncio
    async def test_workbench_tab4_footer_trash_button_decommissioned(self):
        """Verify #btn-ai-open-trash has been removed from AI Workbench compose buttons."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test() as pilot:
            note = next(iter(v.notes.values()))
            modal = AIAssistantModal(note=note, vault=v)
            await app.push_screen(modal)
            await pilot.pause()
            assert len(modal.query("#btn-ai-open-trash")) == 0


# ==============================================================================
# R4 & R5: AI Assistant Robustness, Presets & Anthropic Support
# ==============================================================================

class TestR4R5AIAssistantAndPresets:
    """Verifies presets, retry logic, environment key resolution, Anthropic transport, and all 4 workflows."""

    def test_provider_presets_contents_and_ordering(self):
        """Verify presets omit stale hardcoded default_model values and preserve A-Z ordering."""
        presets = ai.PROVIDER_PRESETS
        assert "anthropic" in presets
        assert presets["anthropic"]["base_url"] == "https://api.anthropic.com/v1"
        assert presets["anthropic"]["default_model"] == ""
        assert presets["anthropic"]["requires_key"] is True

        assert presets["gemini"]["default_model"] == ""

        # Alphabetical cloud order check
        cloud_keys = [k for k in presets if presets[k]["requires_key"] and k != "custom"]
        labels = [presets[k]["label"].lower() for k in cloud_keys]
        assert labels == sorted(labels)

    def test_resolve_active_profile_info_auto_detects_keys(self, monkeypatch):
        """Verify auto-detection of GEMINI_API_KEY and ANTHROPIC_API_KEY when appropriate."""
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("SCHEMARIN_AI_KEY", raising=False)
        monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")

        # Resolving for Google AI endpoint should pick GEMINI_API_KEY
        cfg_gem, _, _ = ai.resolve_active_profile_info(
            base_url="https://generativelanguage.googleapis.com/v1beta/openai"
        )
        assert cfg_gem.api_key == "test-gemini-key"

        # Resolving for Anthropic endpoint should pick ANTHROPIC_API_KEY
        cfg_ant, _, _ = ai.resolve_active_profile_info(
            base_url="https://api.anthropic.com/v1"
        )
        assert cfg_ant.api_key == "test-anthropic-key"

    def test_anthropic_messages_api_translation(self):
        """Verify OpenAICompatibleClient translates messages and headers for Anthropic endpoint."""
        cfg = ai.AIConfig(
            api_key="sk-ant-test-key",
            base_url="https://api.anthropic.com/v1",
            model="claude-3-5-sonnet-20241022",
        )
        client = ai.OpenAICompatibleClient(cfg)

        anthropic_resp_payload = {
            "id": "msg_test123",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": "Anthropic translated response."}],
            "stop_reason": "end_turn",
        }

        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(anthropic_resp_payload).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
            messages = [
                {"role": "system", "content": "You are a helpfulPKM assistant."},
                {"role": "user", "content": "Hello Claude"},
            ]
            res = client.chat_completion(messages, temperature=0.1, json_mode=False)

            # Check request formation
            req = mock_urlopen.call_args[0][0]
            assert req.full_url == "https://api.anthropic.com/v1/messages"
            assert req.headers["X-api-key"] == "sk-ant-test-key"
            assert req.headers["Anthropic-version"] == "2023-06-01"

            # Check body translation
            body = json.loads(req.data.decode("utf-8"))
            assert body["model"] == "claude-3-5-sonnet-20241022"
            assert body["system"] == "You are a helpfulPKM assistant."
            assert body["messages"] == [{"role": "user", "content": "Hello Claude"}]
            assert body["max_tokens"] == 4096

            # Check response translation back to OpenAI format
            assert res["choices"][0]["message"]["content"] == "Anthropic translated response."

    def test_reasoning_effort_openai_anthropic_and_test_ai_connection(self):
        """Verify reasoning_effort forwarding for OpenAI-compat/Anthropic and thinking-safe test connection."""
        # 1. OpenAI-compat omits reasoning_effort when empty, sends it when set
        cfg_default = ai.AIConfig(api_key="sk-test", base_url="https://generativelanguage.googleapis.com/v1beta/openai", model="gemini-3.8-flash")
        ok_resp = MagicMock()
        ok_resp.read.return_value = json.dumps({"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]}).encode("utf-8")
        ok_resp.__enter__.return_value = ok_resp

        with patch("urllib.request.urlopen", return_value=ok_resp) as mock_urlopen:
            ai.OpenAICompatibleClient(cfg_default).chat_completion([{"role": "user", "content": "hi"}])
            body_def = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
            assert "reasoning_effort" not in body_def

        cfg_none = ai.AIConfig(api_key="sk-test", base_url="https://generativelanguage.googleapis.com/v1beta/openai", model="gemini-3.8-flash", reasoning_effort="off")
        with patch("urllib.request.urlopen", return_value=ok_resp) as mock_urlopen:
            ai.OpenAICompatibleClient(cfg_none).chat_completion([{"role": "user", "content": "hi"}])
            body_none = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
            assert body_none["reasoning_effort"] == "none"

        # 2. Anthropic maps medium -> thinking budget_tokens=4096, temperature=1.0, max_tokens>=5120
        anth_resp = MagicMock()
        anth_resp.read.return_value = json.dumps({"content": [{"type": "text", "text": "Thoughtful reply"}], "stop_reason": "end_turn"}).encode("utf-8")
        anth_resp.__enter__.return_value = anth_resp
        cfg_anth = ai.AIConfig(api_key="sk-ant-test", base_url="https://api.anthropic.com/v1", model="claude-sonnet-4", max_tokens=2048, reasoning_effort="medium")
        with patch("urllib.request.urlopen", return_value=anth_resp) as mock_urlopen:
            ai.OpenAICompatibleClient(cfg_anth).chat_completion([{"role": "user", "content": "hi"}], json_mode=False)
            anth_body = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
            assert anth_body["thinking"] == {"type": "enabled", "budget_tokens": 4096}
            assert anth_body["temperature"] == 1.0
            assert anth_body["max_tokens"] >= 5120

        # 3. test_ai_connection uses >=512 max_tokens and warns clearly if reply hit token limit
        trunc_resp = MagicMock()
        trunc_resp.read.return_value = json.dumps({"choices": [{"message": {"content": ""}, "finish_reason": "length"}]}).encode("utf-8")
        trunc_resp.__enter__.return_value = trunc_resp
        with patch("urllib.request.urlopen", return_value=trunc_resp) as mock_urlopen:
            ok_t, msg_t = ai.test_ai_connection(ai.AIConfig(api_key="sk-test", model="gemini-3.8-flash", max_tokens=4096))
            req_body = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
            assert req_body["max_tokens"] == 512
            assert ok_t is True and "hit token limit" in msg_t

    def test_reasoning_content_fallback_and_think_tag_stripping(self):
        """Verify reasoning_content extraction (LM Studio Nemotron), <think> tag stripping, and fail-loud empty QA."""
        v = demo_vault()
        note = next(iter(v.notes.values()))
        cfg = ai.AIConfig(
            api_key="",
            base_url="http://localhost:1234/v1",
            model="nvidia/nemotron-3-nano-4b",
            fallback_to_heuristic=False,
        )
        assistant = ai.AIAssistant(cfg)

        # 1. QA mode: empty content with JSON inside reasoning_content
        qa_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": json.dumps(
                            {
                                "answer": "No",
                                "rationale": "Outside scope of the provided note and queue rules.",
                            }
                        ),
                    },
                    "finish_reason": "stop",
                }
            ]
        }
        qa_resp = MagicMock()
        qa_resp.read.return_value = json.dumps(qa_payload).encode("utf-8")
        qa_resp.__enter__.return_value = qa_resp
        with patch("urllib.request.urlopen", return_value=qa_resp):
            draft_qa = assistant.draft_note_edit(note, "can you add header", v, mode="qa")
        assert draft_qa.answer == "No — Outside scope of the provided note and queue rules."

        # 2. Edit mode & analyze_note: work identically when JSON arrives via reasoning_content
        edit_payload = {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "reasoning_content": json.dumps(
                            {
                                "rationale": "Added requested heading.",
                                "proposed_markdown": f"---\nid: {note.id}\ntitle: \"{note.title}\"\n---\n\n# Hello World\n",
                            }
                        ),
                    }
                }
            ]
        }
        edit_resp = MagicMock()
        edit_resp.read.return_value = json.dumps(edit_payload).encode("utf-8")
        edit_resp.__enter__.return_value = edit_resp
        with patch("urllib.request.urlopen", return_value=edit_resp):
            draft_edit = assistant.draft_note_edit(note, "add header hello world", v, mode="edit")
        assert "# Hello World" in draft_edit.proposed_markdown

        analyze_payload = {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "reasoning_content": json.dumps(
                            {
                                "summary": "Short reasoning-derived summary.",
                                "key_points": ["Point A"],
                                "epistemic_status": "empirical_fact",
                                "confidence_assessment": 0.9,
                                "recommended_type": note.type,
                                "recommended_tags": ["test-tag"],
                                "reasoning": "Grounded in note.",
                                "extracted_claims": [],
                                "suggested_links": [],
                            }
                        ),
                    }
                }
            ]
        }
        ana_resp = MagicMock()
        ana_resp.read.return_value = json.dumps(analyze_payload).encode("utf-8")
        ana_resp.__enter__.return_value = ana_resp
        with patch("urllib.request.urlopen", return_value=ana_resp):
            analysis = assistant.analyze_note(note, v)
        assert analysis.summary.summary == "Short reasoning-derived summary."

        # 3. parse_ai_json strips <think>...</think> even with braces inside think block
        parsed_think = ai.parse_ai_json('<think>Consider {draft} reasoning</think>\n{"answer": "Clean JSON"}')
        assert parsed_think.get("answer") == "Clean JSON"

        # 4. Genuinely empty content & reasoning_content raises ValueError (fail-loud)
        empty_resp = MagicMock()
        empty_resp.read.return_value = json.dumps({"choices": [{"message": {"content": "", "reasoning_content": ""}}]}).encode("utf-8")
        empty_resp.__enter__.return_value = empty_resp
        with patch("urllib.request.urlopen", return_value=empty_resp):
            with pytest.raises(ValueError, match="empty answer"):
                assistant.draft_note_edit(note, "question", v, mode="qa")

    def test_client_rate_limit_retry_backoff(self):
        """Verify client retries on HTTP 429 up to max_retries before succeeding."""
        cfg = ai.AIConfig(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            max_retries=2,
        )
        client = ai.OpenAICompatibleClient(cfg)

        err_429 = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=429,
            msg="Too Many Requests",
            hdrs={"Retry-After": "0.01"},
            fp=io.BytesIO(b'{"error": "rate_limited"}'),
        )

        ok_resp = MagicMock()
        ok_resp.read.return_value = json.dumps({"choices": [{"message": {"content": "OK after retry"}}]}).encode("utf-8")
        ok_resp.__enter__.return_value = ok_resp

        # First attempt 429, second attempt succeeds
        with patch("urllib.request.urlopen", side_effect=[err_429, ok_resp]) as mock_urlopen:
            with patch("time.sleep") as mock_sleep:
                res = client.chat_completion([{"role": "user", "content": "Test retry"}])
                assert mock_urlopen.call_count == 2
                assert mock_sleep.called
                assert res["choices"][0]["message"]["content"] == "OK after retry"

    def test_all_four_ai_workflows_end_to_end(self):
        """Verify all 4 AI workflows (Analyze, Draft, Cross-Vault, History) run cleanly."""
        v = demo_vault()
        note = next(iter(v.notes.values()))
        assistant = ai.LocalHeuristicAssistant()

        # Workflow 1: Analyze & Organization
        summary = assistant.summarize_note(note)
        org = assistant.organize_note(note, v)
        assert summary.note_id == note.id
        assert summary.summary
        assert org.recommended_type in ("concept", "claim", "note", "entity", "procedure")

        # Workflow 2: Draft & Diff (Edit & QA)
        draft_edit = assistant.draft_note_edit(note, "Expand hypothesis section", v, mode="edit")
        assert draft_edit.mode == "edit"
        assert draft_edit.proposed_markdown

        draft_qa = assistant.draft_note_edit(note, "What are the core arguments?", v, mode="qa")
        assert draft_qa.mode == "qa"
        assert draft_qa.answer

        # Workflow 3: Cross-Vault Audit
        audit = ai.compute_local_cross_vault_audit(note, v)
        assert isinstance(audit.broken_links, dict)
        assert isinstance(audit.readiness_checks, list)

        # Workflow 4: Note History Snapshot
        snap = snapshot_note(v, note, reason="test_workflow_4")
        assert snap.rev_id.startswith("rev_")
        assert snap.note_id == note.id

    def test_app_save_note_handles_oserror(self, tmp_path):
        """Verify that _save_note_to_disk handles OSError on write without raising uncaught exception."""
        v = demo_vault()
        note_file = tmp_path / "test_note.md"
        note_file.write_text("initial content", encoding="utf-8")
        note = Note(id="test_note", title="Test", file=str(note_file))
        v.notes["test_note"] = note
        modal = AIAssistantModal(note=note, vault=v)

        with patch("pathlib.Path.write_bytes", side_effect=OSError("Disk write error")):
            with patch.object(modal, "notify") as mock_notify:
                # Should not raise exception
                modal._save_note_to_disk()
                assert mock_notify.called
                args, kwargs = mock_notify.call_args
                assert "Failed to write note" in args[0]
                assert kwargs.get("severity") == "error"


# ==============================================================================
# M1 Iteration 4: Footer Right Docking, Unconditional Compose & Index Alias Tests
# ==============================================================================

class TestM1Iteration4FooterAndNavigationRemediation:
    """Verifies footer docking, immediate badge mounting, index page aliasing, and rapid click stability."""

    @pytest.mark.asyncio
    async def test_action_page_index_alias_transitions_to_tags(self):
        """Verify app.action_page('index') and reactive page assignment transition cleanly to tags."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.page == "home"

            # Transition via action_page("index")
            app.action_page("index")
            await pilot.pause()
            assert app.page == "tags"
            switcher = app.query_one(ContentSwitcher)
            assert switcher.current == "tags"

            # Transition via reactive page assignment app.page = "index"
            app.action_page("home")
            await pilot.pause()
            assert app.page == "home"

            app.page = "index"
            await pilot.pause()
            assert app.page == "tags"
            assert switcher.current == "tags"

    @pytest.mark.asyncio
    async def test_footer_right_docked_and_badge_immediate_mount(self):
        """Verify #footer-right has dock: right and #footer-ai-badge mounts immediately with valid region."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test(size=(120, 36)) as pilot:
            # Note: Do not pause; inspect immediately upon run_test entry
            footer = app.query_one(VaultFooter)
            footer_right = footer.query_one("#footer-right")
            assert footer_right is not None
            assert str(footer_right.styles.dock).lower() == "right"

            badge = footer.query_one(AIProfileBadge)
            assert badge is not None
            await pilot.pause()
            # Badge should have positive width and height
            assert badge.region.width > 0
            assert badge.region.height > 0
            assert badge.region.x > 0

    @pytest.mark.asyncio
    async def test_rapid_page_transitions_and_footer_ai_badge_clicks(self):
        """Verify rapid page transitions (narrow <-> wide footers) maintain footer-right position and 100% click reliability."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()

            transitions = [
                ("home", "graph"),    # narrow (3 keys) -> wide (7-8 keys)
                ("notes", "graph"),   # narrow (3 keys) -> wide
                ("home", "tags"),     # narrow -> wide
                ("notes", "tags"),    # narrow -> wide
                ("graph", "home"),    # wide -> narrow
                ("tags", "notes"),    # wide -> narrow
            ]

            for start_page, target_page in transitions:
                app.action_page(start_page)
                await pilot.pause(0.01)

                app.action_page(target_page)
                # Rapid click immediately post-transition (without waiting for layout settles)
                await pilot.click("#footer-ai-badge")
                await pilot.pause()

                # Verify AIProfileModal opened successfully every single time
                assert isinstance(app.screen, AIProfileModal), f"Failed to open AIProfileModal during {start_page} -> {target_page}"

                # Close modal cleanly
                await pilot.press("escape")
                await pilot.pause()
                assert not isinstance(app.screen, AIProfileModal)

    @pytest.mark.asyncio
    async def test_rapid_page_transitions_compact_80col_stability(self):
        """Verify 80-column viewport maintains static footer-right coordinates and 100% click reliability."""
        v = demo_vault()
        app = VaultApp(v)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            footer = app.query_one(VaultFooter)
            footer_right = footer.query_one("#footer-right")
            badge = footer.query_one(AIProfileBadge)

            initial_badge_x = badge.region.x
            initial_right_x = footer_right.region.x
            assert initial_badge_x > 0
            assert initial_right_x > 0

            transitions = [
                ("home", "graph"),
                ("graph", "notes"),
                ("notes", "tags"),
                ("tags", "home"),
            ]

            for start_page, target_page in transitions:
                app.action_page(start_page)
                await pilot.pause(0.01)

                app.action_page(target_page)
                # Verify coordinates do not shift post-transition
                assert badge.region.x == initial_badge_x
                assert footer_right.region.x == initial_right_x

                await pilot.click("#footer-ai-badge")
                await pilot.pause()
                assert isinstance(app.screen, AIProfileModal)

                await pilot.press("escape")
                await pilot.pause()
                assert not isinstance(app.screen, AIProfileModal)


