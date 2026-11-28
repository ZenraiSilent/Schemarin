"""Regression tests for Phase 31 — 15-Note Guide Lab & Built-in Holiday Diary Sandbox."""

from __future__ import annotations

from datetime import date, datetime
import os
from pathlib import Path
import sys

import pytest
from textual.widgets import Button, OptionList

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import schemarin.cli as cli_mod
from schemarin.app import VaultApp
from schemarin.history import collect_vault_daily_activity, compute_activity_streak
from schemarin.modals import VaultProfileModal
from schemarin.model import (
    TYPES,
    VAULT_TEMPLATES,
    create_vault_from_template,
    delete_vault_profile,
    ensure_diary_vault,
    ensure_guide_vault,
    load_vault,
    load_vault_profiles_store,
    reset_diary_vault,
    set_active_vault_profile,
)


def _iso_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    home = tmp_path / ".schemarin"
    vaults_json = home / "vaults.json"
    guide_dir = home / "guide_vault"
    diary_dir = home / "diary_vault"
    monkeypatch.setenv("SCHEMARIN_VAULTS_PATH", str(vaults_json))
    monkeypatch.setenv("SCHEMARIN_GUIDE_VAULT_PATH", str(guide_dir))
    monkeypatch.setenv("SCHEMARIN_DIARY_VAULT_PATH", str(diary_dir))
    return vaults_json, guide_dir, diary_dir


class TestPhase31DualSandboxesContentAndHealth:
    def test_guide_sandbox_15_notes_9_types_health_diagnostics_and_activity(self, tmp_path: Path, monkeypatch):
        vaults_json, guide_dir, _ = _iso_env(tmp_path, monkeypatch)
        resolved = ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        vault = load_vault(resolved)

        # 15 notes covering all 9 OKF note types + bundled asset SVG
        assert len(vault.notes) == 15
        assert set(TYPES.keys()) <= {n.type for n in vault.notes.values()}
        assert (resolved / "assets" / "schemarin_graph_diagram.svg").is_file()

        # Intentional health diagnostics: 1 orphan, 1 broken link, 1 decaying note, 2 staging/candidate notes
        assert set(vault.orphans) == {"not_unlinked_scratchpad"}
        broken_map = {nid: vault.broken_links(nid) for nid in vault.notes if vault.broken_links(nid)}
        assert broken_map == {"qst_open_epistemic_tensions": ["con_unwritten_reference"]}

        # Code-block & ![[embed]] immunity on not_editor_markdown_lab
        lab = vault.notes["not_editor_markdown_lab"]
        assert "not_a_real_link" not in lab.links
        assert "not_a_tag" not in {t.lower() for t in lab.tags}

        # Confidence decay + disputed claim + 2 staging queue items
        stale = vault.notes["clm_stale_benchmark_estimate"]
        eff = stale.effective_confidence()
        assert eff is not None and eff < 0.25
        qst = vault.notes["qst_open_epistemic_tensions"]
        assert any(c.status == "disputed" for c in qst.claims)
        staging_govs = {vault.notes[nid].governance.lower() for nid in ("clm_staging_hypothesis", "prc_daily_triage")}
        assert staging_govs == {"staging", "candidate"}

        # Multi-day Activity Calendar spread (1, 2, 4+ counts & >= 4-day streak)
        activity = collect_vault_daily_activity(vault, include_git=False)
        counts = {len(items) for items in activity.values()}
        assert 1 in counts and 2 in counts and max(counts) >= 4
        assert compute_activity_streak(activity) >= 4

    def test_diary_sandbox_15_notes_9_types_clean_graph_and_non_future_dates(self, tmp_path: Path, monkeypatch):
        vaults_json, _, diary_dir = _iso_env(tmp_path, monkeypatch)
        resolved = ensure_diary_vault(diary_dir=diary_dir, vaults_path=vaults_json)
        vault = load_vault(resolved)

        # 15 notes covering all 9 OKF note types with 0 broken links & 0 orphans
        assert len(vault.notes) == 15
        assert set(TYPES.keys()) <= {n.type for n in vault.notes.values()}
        assert vault.orphans == []
        for nid in vault.notes:
            assert vault.broken_links(nid) == []

        # Single staged New Year resolution ready for Approve/Reject practice; all created dates <= today & <= mtime
        staging_notes = [n.id for n in vault.notes.values() if n.group == "_staging"]
        assert staging_notes == ["clm_new_year_resolution"]

        today = date.today()
        for note in vault.notes.values():
            assert note.created_explicit is True and note.created > 0
            c_day = datetime.fromtimestamp(note.created).date()
            m_day = datetime.fromtimestamp(note.mtime).date()
            assert c_day <= today
            assert c_day <= m_day
            eff = note.effective_confidence()
            assert eff is None or eff >= 0.65

        # Multi-day Activity Calendar spread (1, 2, 4+ counts & >= 4-day streak)
        activity = collect_vault_daily_activity(vault, include_git=False)
        counts = {len(items) for items in activity.values()}
        assert 1 in counts and 2 in counts and max(counts) >= 4
        assert compute_activity_streak(activity) >= 4

        # Built-in registry contains both Guide & Diary (Guide default active) and blocks Diary deletion
        active_id, vaults_map = load_vault_profiles_store(vaults_path=vaults_json)
        assert active_id == "guide"
        assert list(vaults_map.keys())[:2] == ["guide", "diary"]
        assert vaults_map["diary"].name == "Holiday Diary (Sandbox)"
        assert vaults_map["diary"].is_sandbox is True
        assert delete_vault_profile("diary", vaults_path=vaults_json) is False
        assert "diary" in load_vault_profiles_store(vaults_path=vaults_json)[1]

    def test_cli_resolve_vault_loads_diary_when_active(self, tmp_path: Path, monkeypatch):
        vaults_json, _, diary_dir = _iso_env(tmp_path, monkeypatch)
        assert not diary_dir.exists()
        set_active_vault_profile("diary", vaults_path=vaults_json)
        resolved_vault = cli_mod._resolve_vault()
        assert resolved_vault.root and resolved_vault.root.resolve() == diary_dir.resolve()
        assert len(resolved_vault.notes) == 15
        assert "evt_christmas_eve_market" in resolved_vault.notes


class TestPhase31VaultProfileModalSwitchingAndReset:
    @pytest.mark.asyncio
    async def test_modal_lists_switches_resets_diary_and_disables_reset_on_user_vault(
        self, tmp_path: Path, monkeypatch
    ):
        vaults_json, guide_dir, diary_dir = _iso_env(tmp_path, monkeypatch)
        ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        app = VaultApp(load_vault(guide_dir))

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)
            await pilot.click("#topbar-vault")
            await pilot.pause(0.1)
            modal = app.screen
            assert isinstance(modal, VaultProfileModal)

            ol = modal.query_one("#vault-prof-list", OptionList)
            opt_labels = [str(ol.get_option_at_index(i).prompt) for i in range(ol.option_count)]
            assert any("Schemarin Guide (Sandbox)" in lbl and "[Guide]" in lbl for lbl in opt_labels)
            assert any("Holiday Diary (Sandbox)" in lbl and "[Sandbox]" in lbl for lbl in opt_labels)

            reset_btn = modal.query_one("#btn-vault-reset-guide", Button)
            assert str(reset_btn.label) == "Reset Guide Sandbox"
            assert reset_btn.disabled is False

            # Select Holiday Diary (Sandbox) row (index 1) -> button changes to Reset Diary Sandbox
            ol.focus()
            await pilot.press("down")
            await pilot.pause(0.05)
            assert str(reset_btn.label) == "Reset Diary Sandbox"
            assert reset_btn.disabled is False

            # Switch & Open -> live switch to 15-note Holiday Diary vault
            await pilot.click("#btn-vault-save")
            await pilot.pause(0.15)
            assert len(app.screen_stack) == 1
            assert len(app.vault.notes) == 15
            assert "evt_christmas_eve_market" in app.vault.notes
            assert "Holiday Diary (Sandbox)" in str(app.query_one("#topbar-vault").render())

            # Corrupt & delete a Diary file on disk -> Reset Diary Sandbox restores live
            xmas_path = diary_dir / "event" / "evt_christmas_eve_market.md"
            winter_path = diary_dir / "place" / "plc_winter_market.md"
            xmas_path.write_text("# corrupted", encoding="utf-8")
            winter_path.unlink()

            await pilot.click("#topbar-vault")
            await pilot.pause(0.1)
            modal2 = app.screen
            assert isinstance(modal2, VaultProfileModal)
            reset_btn2 = modal2.query_one("#btn-vault-reset-guide", Button)
            assert str(reset_btn2.label) == "Reset Diary Sandbox"
            await pilot.click("#btn-vault-reset-guide")
            await pilot.pause(0.15)
            assert winter_path.exists()
            assert "Christmas Eve Lights" in xmas_path.read_text(encoding="utf-8")
            assert len(app.vault.notes) == 15
            assert "evt_christmas_eve_market" in app.vault.notes

            # Creating a custom vault from "diary" template succeeds, and Reset button disables on user vault
            assert set(VAULT_TEMPLATES.keys()) == {"guide", "diary", "starter", "empty"}
            await pilot.click("#btn-vault-new")
            await pilot.pause(0.05)
            assert reset_btn2.disabled is True
            custom_diary = tmp_path / "my_custom_diary"
            modal2.query_one("#vault-name").value = "Personal Seasons"
            modal2.query_one("#vault-dir").value = str(custom_diary)
            modal2.query_one("#vault-template").value = "diary"
            await pilot.click("#btn-vault-save")
            await pilot.pause(0.15)
            assert len(app.screen_stack) == 1
            assert app.vault.root and app.vault.root.resolve() == custom_diary.resolve()
            assert len(app.vault.notes) == 15

            await pilot.click("#topbar-vault")
            await pilot.pause(0.1)
            modal3 = app.screen
            reset_btn3 = modal3.query_one("#btn-vault-reset-guide", Button)
            assert reset_btn3.disabled is True
            assert str(reset_btn3.label) == "Reset Sandbox"
            await pilot.click("#btn-vault-cancel")
            await pilot.pause(0.05)

            # Direct reset helper sanity check
            re_diary = reset_diary_vault(diary_dir=diary_dir, vaults_path=vaults_json)
            assert len(re_diary.notes) == 15
            custom_copy = create_vault_from_template(tmp_path / "tpl_diary", "diary")
            assert len(custom_copy.notes) == 15
