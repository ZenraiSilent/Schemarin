"""Tests for the 4-Tab AI Workbench, Draft Approval Gate, Input Guards, History Rollback, and Recycle Bin UI."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest.mock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import schemarin.ai as ai
from schemarin.app import (
    AIAssistantModal,
    ConfirmActionModal,
    RecycleBinModal,
    VaultApp,
)
from schemarin.history import list_revisions, list_trash, trash_count
from schemarin.model import STAGING, Claim, load_vault


def _write_note(path: Path, nid: str, title: str, ntype: str = "concept", gov: str = "confirmed", tags: list[str] | None = None, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tag_s = ", ".join(tags or ["alpha"])
    text = (
        "---\n"
        f"id: {nid}\n"
        f"title: {title}\n"
        f"type: {ntype}\n"
        f"governance: {gov}\n"
        f"tags: [{tag_s}]\n"
        "---\n\n"
        f"{body}"
    )
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch):
    """Isolate ~/.schemarin profiles and analysis cache from host user files."""
    prof_file = tmp_path / "home" / ".schemarin" / "ai_profiles.json"
    monkeypatch.setattr(ai, "DEFAULT_PROFILES_PATH", prof_file)
    monkeypatch.setenv("SCHEMARIN_PROFILES_PATH", str(prof_file))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("SCHEMARIN_AI_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    ai.clear_analysis_cache()
    yield tmp_path
    ai.clear_analysis_cache()


@pytest.fixture
def workbench_vault_dir(isolated_env: Path) -> Path:
    vdir = isolated_env / "vault"
    _write_note(
        vdir / "concepts" / "con_alpha.md",
        "con_alpha",
        "Alpha Concept",
        tags=["alpha", "systems"],
        body=(
            "Alpha Concept tracks telemetry latency across distributed nodes.\n"
            "Links to [[con_betta]] and [[con_betta|Beta Alias]].\n"
            "We must deploy telemetry sensors carefully.\n"
        ),
    )
    _write_note(
        vdir / "concepts" / "con_beta.md",
        "con_beta",
        "Beta Concept",
        tags=["systems"],
        body="Beta Concept provides baseline telemetry aggregation.\n",
    )
    _write_note(
        vdir / STAGING / "con_stage.md",
        "con_stage",
        "Staging Draft Note",
        gov="staging",
        tags=["alpha"],
        body="Staging candidate note.\n",
    )
    return vdir


class TestAIWorkbenchBackend:
    def test_analyze_note_single_call_cache_and_force_refresh(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        note = vault.notes["con_alpha"]
        cfg = ai.AIConfig(api_key="sk-test", base_url="https://api.openai.com/v1", model="gpt-4o-mini")
        assistant = ai.AIAssistant(cfg)

        mock_resp = unittest.mock.MagicMock()
        mock_resp.read.return_value = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "Distributed latency telemetry summary.",
                                    "key_claims": ["Latency spikes under fan-out load"],
                                    "epistemic_status": "empirical",
                                    "confidence_assessment": 0.9,
                                    "recommended_type": "procedure",
                                    "recommended_tags": ["telemetry", "ops"],
                                    "reasoning": "Describes deployment procedure.",
                                    "extracted_claims": [{"text": "Deploy telemetry probes before load test", "confidence": 0.85}],
                                    "suggested_links": [{"target": "con_beta", "relation": "supports", "weight": 0.72, "rationale": "Shared telemetry"}],
                                }
                            )
                        }
                    }
                ]
            }
        ).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp) as mocked:
            res1 = assistant.analyze_note(note, vault=vault)
            assert res1.is_fallback is False
            assert res1.from_cache is False
            assert res1.summary.summary == "Distributed latency telemetry summary."
            assert res1.organization.recommended_type == "procedure"
            assert mocked.call_count == 1

            # Second identical call hits SHA-256 analysis cache without HTTP call
            res2 = assistant.analyze_note(note, vault=vault)
            assert res2.from_cache is True
            assert mocked.call_count == 1

            # force_refresh bypasses cache
            res3 = assistant.analyze_note(note, vault=vault, force_refresh=True)
            assert res3.from_cache is False
            assert mocked.call_count == 2

    def test_draft_note_edit_does_not_mutate_note_or_disk(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        note = vault.notes["con_alpha"]
        disk_path = workbench_vault_dir / note.file
        orig_disk = disk_path.read_text(encoding="utf-8")

        assistant = ai.LocalHeuristicAssistant()
        edit_draft = assistant.draft_note_edit(note, "Add concrete verification steps", vault=vault, mode="edit")
        assert edit_draft.mode == "edit"
        assert "Add concrete verification steps" in edit_draft.proposed_markdown
        assert disk_path.read_text(encoding="utf-8") == orig_disk
        assert vault.notes["con_alpha"].body == note.body

        qa_draft = assistant.draft_note_edit(note, "What does Alpha link to?", vault=vault, mode="qa")
        assert qa_draft.mode == "qa"
        assert qa_draft.proposed_markdown == ""
        assert "Alpha Concept" in qa_draft.answer

    def test_local_cross_vault_audit_broken_links_and_readiness(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        instant_audit = ai.compute_local_cross_vault_audit(vault.notes["con_alpha"], vault)
        assert instant_audit.broken_links.get("con_betta") == "con_beta"
        assert any((not ok) and "broken" in msg.lower() for ok, msg in instant_audit.readiness_checks)

        # Unlinked title mention ("Beta Concept") surfaces candidate link via audit_cross_vault
        vault.notes["con_alpha"].body += "\nCompare against Beta Concept.\n"
        full_audit = ai.LocalHeuristicAssistant().audit_cross_vault(vault.notes["con_alpha"], vault)
        assert full_audit.broken_links.get("con_betta") == "con_beta"
        assert any(sl.target == "con_beta" for sl in full_audit.suggested_links)

        stage_audit = ai.compute_local_cross_vault_audit(vault.notes["con_stage"], vault)
        assert any((not ok) and "claim" in msg.lower() for ok, msg in stage_audit.readiness_checks)


class TestAIWorkbenchTUI:
    @pytest.mark.asyncio
    async def test_workbench_tabs_input_guard_and_escape(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        app = VaultApp(vault)
        async with app.run_test(size=(132, 38)) as pilot:
            app.action_page("notes")
            app.current = "con_alpha"
            app._show_note(vault.notes["con_alpha"])
            await pilot.pause()

            await pilot.click("#btn-note-ai")
            await pilot.pause(0.15)
            modal = app.screen
            assert isinstance(modal, AIAssistantModal)
            assert modal.active_tab == 1
            assert "con_alpha" in str(modal.query_one("#ai-state-card").render())

            # Click tab chip 2 and verify ContentSwitcher updates
            await pilot.click("#ai-tab-2")
            await pilot.pause()
            assert modal.active_tab == 2
            assert modal.query_one("#ai-tab-switcher").current == "ai-pane-2"

            # Focus #ai-prompt-input and type characters matching single-key bindings ('1','q','a','t','r','p')
            inp = modal.query_one("#ai-prompt-input")
            inp.focus()
            await pilot.pause()
            for ch in "1qatrp add checklist":
                await pilot.press(ch)
            await pilot.pause()
            assert modal.active_tab == 2
            assert app.screen is modal
            assert "1qatrp" in inp.value

            # First Escape unfocuses Input WITHOUT closing modal; second Escape closes modal
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is modal
            assert modal.focused is not inp

            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is not modal

    @pytest.mark.asyncio
    async def test_tab1_preview_diff_and_frontmatter_type_apply(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        app = VaultApp(vault)
        async with app.run_test(size=(132, 38)) as pilot:
            app.action_page("notes")
            app.current = "con_alpha"
            app._show_note(vault.notes["con_alpha"])
            await pilot.pause()

            await pilot.click("#btn-note-ai")
            await pilot.pause(0.2)
            modal = app.screen
            assert isinstance(modal, AIAssistantModal)

            # Force known summary + org recommendation to include Type + Tag
            sum_obj = ai.AISummary(
                note_id="con_alpha",
                summary="Distributed telemetry note.",
                key_points=["Track latency"],
            )
            org_obj = ai.AIOrganization(
                note_id="con_alpha",
                recommended_type="procedure",
                recommended_tags=["telemetry_new"],
                extracted_claims=[Claim(id="c_new", text="New extracted claim", status="active", confidence=0.9)],
            )
            modal._on_analysis_success(sum_obj, org_obj)
            await pilot.pause()

            # Preview Diff (d) transitions to Tab 2 diff without saving disk yet
            await pilot.click("#btn-ai-preview-diff")
            await pilot.pause()
            assert modal.active_tab == 2
            assert modal._draft is not None and modal._draft.mode == "edit"
            assert "procedure" in modal._draft.proposed_markdown
            disk_before = (workbench_vault_dir / "concepts" / "con_alpha.md").read_text(encoding="utf-8")
            assert "type: concept" in disk_before

            # Switch back to Tab 1 and Apply Selected -> keeps note.id & file immutable, writes frontmatter type, saves snapshot
            await pilot.click("#ai-tab-1")
            await pilot.pause()
            await pilot.click("#btn-ai-apply-all")
            await pilot.pause(0.1)

            assert app.screen is not modal
            updated = vault.notes["con_alpha"]
            assert updated.id == "con_alpha"
            assert updated.file == "concepts/con_alpha.md"
            assert updated.type == "procedure"
            assert "telemetry_new" in updated.tags
            disk_after = (workbench_vault_dir / "concepts" / "con_alpha.md").read_text(encoding="utf-8")
            assert "type: procedure" in disk_after
            assert any(r.reason == "pre_ai_apply" for r in list_revisions(vault, "con_alpha"))

    @pytest.mark.asyncio
    async def test_tab2_approval_gate_discard_approve_and_open_in_editor(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        app = VaultApp(vault)
        async with app.run_test(size=(132, 38)) as pilot:
            app.action_page("notes")
            app.current = "con_alpha"
            app._show_note(vault.notes["con_alpha"])
            await pilot.pause()

            await pilot.click("#btn-note-ai")
            await pilot.pause(0.15)
            modal = app.screen
            await pilot.click("#ai-tab-2")
            await pilot.pause()

            # Initially Approve / Discard / Open in Editor are disabled
            assert modal.query_one("#btn-ai-approve").disabled is True
            disk_path = workbench_vault_dir / "concepts" / "con_alpha.md"
            orig_disk = disk_path.read_text(encoding="utf-8")

            # Generate Edit Draft
            modal.query_one("#ai-prompt-input").value = "Add rollout plan section"
            await pilot.click("#btn-ai-draft")
            await pilot.pause(0.25)

            assert modal._draft is not None and modal._draft.mode == "edit"
            assert modal.query_one("#btn-ai-approve").disabled is False
            assert disk_path.read_text(encoding="utf-8") == orig_disk  # NOT saved before Approve!

            # Discard resets draft without touching disk
            await pilot.click("#btn-ai-discard")
            await pilot.pause()
            assert modal._draft is None
            assert modal.query_one("#btn-ai-approve").disabled is True
            assert disk_path.read_text(encoding="utf-8") == orig_disk

            # Draft again and Approve & Save -> writes disk & snapshots pre_ai_edit
            modal.query_one("#ai-prompt-input").value = "Add rollout plan section"
            await pilot.click("#btn-ai-draft")
            await pilot.pause(0.25)
            await pilot.click("#btn-ai-approve")
            await pilot.pause(0.15)

            assert app.screen is not modal
            assert "Add rollout plan section" in disk_path.read_text(encoding="utf-8")
            assert any(r.reason == "pre_ai_edit" for r in list_revisions(vault, "con_alpha"))

            # Re-open Workbench -> Draft -> Open in Editor -> Save via editor toolbar auto-snapshots manual_save
            await pilot.click("#btn-note-ai")
            await pilot.pause(0.15)
            modal2 = app.screen
            await pilot.click("#ai-tab-2")
            modal2.query_one("#ai-prompt-input").value = "Add post-check item"
            await pilot.click("#btn-ai-draft")
            await pilot.pause(0.25)
            await pilot.click("#btn-ai-open-editor")
            await pilot.pause(0.15)

            assert app.screen is not modal2
            assert app.editing_note is True
            ed_text = app.query_one("#note-editor").text
            assert "Add post-check item" in ed_text
            assert "Add post-check item" not in disk_path.read_text(encoding="utf-8")

            await pilot.click("#btn-editor-save")
            await pilot.pause(0.1)
            assert app.editing_note is False
            assert "Add post-check item" in disk_path.read_text(encoding="utf-8")
            assert any(r.reason == "manual_save" for r in list_revisions(vault, "con_alpha"))

    @pytest.mark.asyncio
    async def test_tab3_cross_vault_repair_and_tab4_rollback(self, workbench_vault_dir: Path):
        vault = load_vault(workbench_vault_dir)
        app = VaultApp(vault)
        async with app.run_test(size=(132, 38)) as pilot:
            app.action_page("notes")
            app.current = "con_alpha"
            app._show_note(vault.notes["con_alpha"])
            await pilot.pause()

            # Tab 3 fixes [[con_betta]] -> [[con_beta]] and preserves [[con_betta|Beta Alias]]
            await pilot.click("#btn-note-ai")
            await pilot.pause(0.15)
            modal = app.screen
            await pilot.click("#ai-tab-3")
            await pilot.pause()
            await pilot.click("#btn-ai-apply-links")
            await pilot.pause(0.1)

            assert app.screen is not modal
            disk_text = (workbench_vault_dir / "concepts" / "con_alpha.md").read_text(encoding="utf-8")
            assert "[[con_beta]]" in disk_text
            assert "[[con_beta|Beta Alias]]" in disk_text
            assert "[[con_betta" not in disk_text
            revs_before = list_revisions(vault, "con_alpha")
            assert any(r.reason == "pre_cross_vault_fix" for r in revs_before)

            # Click History chip to jump straight to Tab 4 (Note History) and rollback
            await pilot.click("#btn-note-history")
            await pilot.pause(0.15)
            hist_modal = app.screen
            assert isinstance(hist_modal, AIAssistantModal)
            assert hist_modal.active_tab == 4
            assert hist_modal.query_one("#ai-tab-switcher").current == "ai-pane-4"
            # Older revision is auto-selected so Rollback is enabled
            assert hist_modal.query_one("#btn-ai-rollback").disabled is False

            await pilot.click("#btn-ai-rollback")
            await pilot.pause(0.1)
            assert "[[con_betta]]" in (workbench_vault_dir / "concepts" / "con_alpha.md").read_text(encoding="utf-8")
            assert any(r.reason.startswith("pre_rollback_") for r in list_revisions(vault, "con_alpha"))

    @pytest.mark.asyncio
    async def test_soft_delete_empty_vault_and_recycle_bin_recovery(self, isolated_env: Path):
        vdir = isolated_env / "single_vault"
        _write_note(vdir / "solo.md", "solo_note", "Solo Note", body="Only note in vault.\n")
        vault = load_vault(vdir)
        app = VaultApp(vault)
        async with app.run_test(size=(132, 38)) as pilot:
            app.action_page("notes")
            app.current = "solo_note"
            app._show_note(vault.notes["solo_note"])
            await pilot.pause()

            # Click Delete chip -> ConfirmActionModal -> Confirm -> vault now has 0 notes cleanly
            await pilot.click("#btn-note-delete")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmActionModal)
            await pilot.click("#btn-confirm-ok")
            await pilot.pause(0.15)

            assert len(vault.notes) == 0
            assert not (vdir / "solo.md").exists()
            assert trash_count(vault) == 1

            # Click Topbar Trash even on 0-note vault -> RecycleBinModal opens -> double-press Empty arms first, Restore recovers note
            await pilot.click("#topbar-trash")
            await pilot.pause(0.15)
            tmodal = app.screen
            assert isinstance(tmodal, RecycleBinModal)
            assert len(list_trash(vault)) == 1

            # First press on Empty Recycle Bin arms instead of deleting immediately
            await pilot.click("#btn-trash-empty")
            await pilot.pause()
            assert trash_count(vault) == 1

            # Click Restore -> recovers file & vault note
            await pilot.click("#btn-trash-restore")
            await pilot.pause(0.1)
            assert trash_count(vault) == 0
            await pilot.click("#btn-trash-close")
            await pilot.pause(0.15)

            assert "solo_note" in vault.notes
            assert (vdir / "solo.md").exists()

    @pytest.mark.asyncio
    async def test_phase21_canonical_prompt_frontmatter_lazy_analysis_fail_loud_and_qa(
        self, isolated_env: Path, monkeypatch
    ):
        from schemarin.model import render_note_markdown
        import urllib.error
        import io

        vdir = isolated_env / "p21_vault"
        note_path = vdir / "concepts" / "con_custom.md"
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(
            "---\n"
            "id: con_custom\n"
            'title: "Custom Frontmatter Concept"\n'
            "type: concept\n"
            "author: ZenraiSilent\n"
            "aliases:\n"
            "  - Custom Alias\n"
            "extensions:\n"
            "  valence: 0.4\n"
            "tags: [alpha]\n"
            "governance: confirmed\n"
            "---\n\n"
            "Custom body line.\n",
            encoding="utf-8",
        )
        _write_note(vdir / "concepts" / "con_target.md", "con_target", "Target Concept", body="Target.")
        vault = load_vault(vdir)

        # 1. render_note_markdown(..., base_text=...) preserves unmanaged YAML keys
        note = vault.notes["con_custom"]
        note.tags.add("new_tag")
        preserved = render_note_markdown(note, base_text=note_path.read_text(encoding="utf-8"))
        assert "author: ZenraiSilent" in preserved
        assert "  - Custom Alias" in preserved
        assert "  valence: 0.4" in preserved
        assert "new_tag" in preserved

        # 2. Canonical wikilink prompt check in AIAssistant.draft_note_edit
        seen_sys: list[str] = []

        def _mock_chat(self_client, messages, temperature=None, json_mode=True, max_tokens=None):
            seen_sys.append(messages[0]["content"])
            return {"choices": [{"message": {"content": json.dumps({"rationale": "ok", "proposed_markdown": preserved})}}]}

        with unittest.mock.patch.object(ai.OpenAICompatibleClient, "chat_completion", _mock_chat):
            cfg_live = ai.AIConfig(api_key="sk-live", base_url="https://api.openai.com/v1", model="gpt-4o-mini", fallback_to_heuristic=False)
            ai.AIAssistant(cfg_live).draft_note_edit(note, "Link to con_target", vault=vault, mode="edit")
        assert seen_sys
        assert "[[note_id]] (relation, 0.85)" in seen_sys[0]
        assert "never [[note_id|relation|weight]]" in seen_sys[0]

        # 3. Configure a Fail-Loud active AIProfile pointing at a retired model
        prof = ai.AIProfile(
            id="strict-prof",
            name="Strict Live",
            provider="openai",
            base_url="https://api.openai.com/v1",
            model="retired-model-x",
            api_key="sk-strict",
            fallback_to_heuristic=False,
        )
        ai.upsert_profile(prof, activate=True)

        app = VaultApp(vault)
        async with app.run_test(size=(132, 38)) as pilot:
            app.action_page("notes")
            app.open_note("con_custom")
            await pilot.pause()

            # 3a. Opening History (Tab 4) performs ZERO analyze_note calls; switching to Tab 1 lazily triggers once
            called_tabs: list[str] = []

            def _track_analyze(self_asst, note_obj, vault_obj=None, force_heuristic=False, force_refresh=False):
                called_tabs.append("analyzed")
                return ai.LocalHeuristicAssistant().analyze_note(note_obj, vault_obj)

            with unittest.mock.patch.object(ai.AIAssistant, "analyze_note", _track_analyze):
                await pilot.click("#btn-note-history")
                await pilot.pause(0.15)
                hmodal = app.screen
                assert isinstance(hmodal, AIAssistantModal)
                assert hmodal.active_tab == 4
                assert len(called_tabs) == 0

                await pilot.click("#ai-tab-1")
                await pilot.pause(0.2)
                assert len(called_tabs) == 1
                await pilot.press("escape")
                await pilot.pause()

            # 3b. Fail-Loud in Tab 1 & Tab 2 (zero live sockets; retired-model-x returns HTTP 404 JSON error)
            err_404 = urllib.error.HTTPError(
                "https://api.openai.com/v1/chat/completions",
                404,
                "Not Found",
                {},
                io.BytesIO(b'{"error":{"message":"model retired-model-x does not exist"}}'),
            )
            with unittest.mock.patch("urllib.request.urlopen", side_effect=err_404):
                await pilot.click("#btn-note-ai")
                await pilot.pause(0.25)
                modal = app.screen
                assert isinstance(modal, AIAssistantModal)
                tab1_sum_txt = str(modal.query_one("#ai-summary-content").render())
                assert "retired-model-x" in tab1_sum_txt
                assert "HTTP 404" in tab1_sum_txt

                await pilot.click("#ai-tab-2")
                await pilot.pause()
                modal.query_one("#ai-prompt-input").value = "Improve clarity"
                await pilot.click("#btn-ai-draft")
                await pilot.pause(0.25)

            assert modal.query_one("#btn-ai-draft").disabled is False
            diff_err_txt = str(modal.query_one("#ai-diff-view").render())
            assert "retired-model-x" in diff_err_txt
            assert "HTTP 404" in diff_err_txt

            # 3c. Multi-turn Q&A passes prior conversation history & clears via Clear Q&A
            await pilot.click("#pill-mode-qa")
            await pilot.pause()
            recorded_qa_msgs: list[list[dict[str, str]]] = []

            def _fake_qa_chat(self_client, messages, temperature=None, json_mode=True, max_tokens=None):
                recorded_qa_msgs.append(messages)
                turn_idx = len(recorded_qa_msgs)
                return {"choices": [{"message": {"content": json.dumps({"answer": f"Answer turn {turn_idx}", "rationale": "ok"})}}]}

            with unittest.mock.patch.object(ai.OpenAICompatibleClient, "chat_completion", _fake_qa_chat):
                modal.query_one("#ai-prompt-input").value = "What is this note about?"
                await pilot.click("#btn-ai-draft")
                await pilot.pause(0.2)
                assert modal.query_one("#ai-prompt-input").value == ""

                modal.query_one("#ai-prompt-input").value = "Why does author matter?"
                await pilot.click("#btn-ai-draft")
                await pilot.pause(0.2)

            assert len(modal._qa_history) == 2
            assert len(recorded_qa_msgs) == 2
            # Turn 2 includes Turn 1 question & answer
            joined_t2 = " ".join(m["content"] for m in recorded_qa_msgs[1])
            assert "What is this note about?" in joined_t2
            assert "Answer turn 1" in joined_t2

            qa_rendered = str(modal.query_one("#ai-diff-view").render())
            assert "Q1: What is this note about?" in qa_rendered
            assert "Q2: Why does author matter?" in qa_rendered
            btn_clear = modal.query_one("#btn-ai-discard")
            assert btn_clear.disabled is False
            assert "Clear" in str(btn_clear.label)

            await pilot.click("#btn-ai-discard")
            await pilot.pause()
            assert len(modal._qa_history) == 0
            assert btn_clear.disabled is True

            # 3d. Tab 1 Apply Selected preserves custom frontmatter author/aliases/extensions on disk
            modal._on_analysis_success(
                ai.AISummary(note_id="con_custom", summary="Summary", key_points=["Point"]),
                ai.AIOrganization(note_id="con_custom", recommended_type="concept", recommended_tags=["preserved_tag"]),
            )
            await pilot.click("#ai-tab-1")
            await pilot.pause()
            await pilot.click("#btn-ai-apply-all")
            await pilot.pause(0.15)
            final_disk = note_path.read_text(encoding="utf-8")
            assert "author: ZenraiSilent" in final_disk
            assert "  - Custom Alias" in final_disk
            assert "preserved_tag" in final_disk
