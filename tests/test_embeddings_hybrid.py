"""Tests for Phase 22 Opt-In Zero-Dependency Semantic Embeddings & Hybrid RRF Search."""
from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import urllib.error

import pytest
from textual.widgets import Button, Input, OptionList, Static

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.ai import AIProfile, compute_local_cross_vault_audit, load_profiles_store, upsert_profile
from schemarin.app import AIProfileModal, SemanticSearchModal, VaultApp
from schemarin.cli import main as cli_main
from schemarin.embeddings import (
    EmbeddingClient,
    EmbeddingConfig,
    EmbeddingConfigError,
    EmbeddingHTTPError,
    EmbeddingModelMismatchError,
    clear_embedding_index,
    embedding_index_status,
    hybrid_search,
    index_vault,
    resolve_embedding_config,
    semantic_search,
    similar_notes,
)
from schemarin.model import load_vault


def _semantic_vec_for_text(text: str) -> list[float]:
    low = text.lower()
    # 4D topic basis: [quantum/physics, cooking/culinary, distributed/raft, biology]
    v = [0.05, 0.05, 0.05, 0.05]
    if any(k in low for k in ("qubit", "quantum", "entanglement", "superposition", "physics")):
        v[0] += 1.0
    if any(k in low for k in ("sourdough", "fermentation", "bread", "baking", "yeast")):
        v[1] += 1.0
    if any(k in low for k in ("raft", "consensus", "leader", "distributed", "quorum")):
        v[2] += 1.0
    if any(k in low for k in ("mitochondria", "cellular", "protein", "atp")):
        v[3] += 1.0
    return v


class _FakeHTTPResp:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *_args) -> bool:
        return False


def _create_embed_vault(root: Path) -> Path:
    (root / "concept").mkdir(parents=True, exist_ok=True)
    (root / "concept" / "con_qubit.md").write_text(
        "---\nid: con_qubit\ntitle: Qubit Mechanics\ntype: concept\ntags: [physics]\n---\n\n"
        "Coherent quantum superposition allows phase interference.\n",
        encoding="utf-8",
    )
    (root / "concept" / "con_entanglement.md").write_text(
        "---\nid: con_entanglement\ntitle: Bell State Pairs\ntype: concept\ntags: [physics]\n---\n\n"
        "Non-local quantum entanglement correlates measured spins instantaneously.\n",
        encoding="utf-8",
    )
    (root / "concept" / "con_sourdough.md").write_text(
        "---\nid: con_sourdough\ntitle: Sourdough Starter\ntype: concept\ntags: [cooking]\n---\n\n"
        "Wild yeast fermentation builds flavor and open bread crumb.\n",
        encoding="utf-8",
    )
    (root / "concept" / "con_raft.md").write_text(
        "---\nid: con_raft\ntitle: Raft Consensus\ntype: concept\ntags: [systems]\n---\n\n"
        "Replicated state machines elect a single distributed leader via quorum.\n",
        encoding="utf-8",
    )
    return root


class TestEmbeddingClientAndStore:
    def test_zero_config_fails_loud_and_never_creates_sqlite_db(self, tmp_path: Path):
        vdir = _create_embed_vault(tmp_path / "vault")
        vault = load_vault(vdir)
        cfg = resolve_embedding_config(vault_path=vdir)
        assert cfg.model == ""

        st = embedding_index_status(vault)
        assert st["exists"] is False
        assert not (vdir / ".schemarin" / "embeddings.sqlite").exists()

        with pytest.raises(EmbeddingConfigError, match="No embedding model configured"):
            index_vault(vault, cfg)
        assert not (vdir / ".schemarin" / "embeddings.sqlite").exists()

        with pytest.raises(EmbeddingConfigError):
            hybrid_search(vault, "quantum", cfg, mode="semantic")

    def test_client_batch_index_ordering_http400_retry_and_fail_loud(self, monkeypatch):
        seen_inputs: list = []

        def _fake_urlopen(req, timeout=30.0):
            body = json.loads(req.data.decode("utf-8"))
            assert body["model"] == "nomic-embed-text"
            inp = body["input"]
            seen_inputs.append(inp)
            if isinstance(inp, list) and len(inp) > 1:
                # Simulate strict local server rejecting batch array with HTTP 400
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(json.dumps({"error": {"message": "array input unsupported"}}).encode("utf-8")),
                )
            text = inp[0] if isinstance(inp, list) else inp
            return _FakeHTTPResp(
                {"data": [{"index": 0, "embedding": _semantic_vec_for_text(text)}]}
            )

        monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
        cfg = EmbeddingConfig(model="nomic-embed-text", base_url="http://localhost:11434/v1", max_retries=0)
        client = EmbeddingClient(cfg)
        vecs = client.embed_texts(["qubit physics", "sourdough bread"])
        assert len(vecs) == 2
        assert seen_inputs[0] == ["qubit physics", "sourdough bread"]
        assert "qubit physics" in seen_inputs

        # Out-of-order index response sorted properly + HTTP 401 fail-loud
        def _unordered_then_401(req, timeout=30.0):
            body = json.loads(req.data.decode("utf-8"))
            if "fail" in str(body["input"]):
                raise urllib.error.HTTPError(
                    req.full_url,
                    401,
                    "Unauthorized",
                    {},
                    io.BytesIO(json.dumps({"error": {"message": "Invalid embedding API key"}}).encode("utf-8")),
                )
            return _FakeHTTPResp(
                {
                    "data": [
                        {"index": 1, "embedding": [0.0, 1.0]},
                        {"index": 0, "embedding": [1.0, 0.0]},
                    ]
                }
            )

        monkeypatch.setattr("urllib.request.urlopen", _unordered_then_401)
        out = EmbeddingClient(EmbeddingConfig(model="text-embedding-3-small", api_key="sk-test")).embed_texts(["a", "b"])
        assert out == [[1.0, 0.0], [0.0, 1.0]]

        with pytest.raises(EmbeddingHTTPError, match="Invalid embedding API key"):
            EmbeddingClient(EmbeddingConfig(model="text-embedding-3-small", api_key="sk-test")).embed_texts(["fail"])

    def test_incremental_sync_model_mismatch_zero_http_similar_and_hybrid_rrf(self, tmp_path: Path, monkeypatch):
        vdir = _create_embed_vault(tmp_path / "vault")
        vault = load_vault(vdir)
        call_count = 0

        def _fake_urlopen(req, timeout=30.0):
            nonlocal call_count
            call_count += 1
            body = json.loads(req.data.decode("utf-8"))
            inp = body["input"]
            texts = inp if isinstance(inp, list) else [inp]
            return _FakeHTTPResp(
                {
                    "data": [
                        {"index": idx, "embedding": _semantic_vec_for_text(t)}
                        for idx, t in enumerate(texts)
                    ]
                }
            )

        monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
        cfg = EmbeddingConfig(model="nomic-embed-text", base_url="http://localhost:11434/v1")

        # 1. Initial index of 4 notes
        st1 = index_vault(vault, cfg)
        assert st1.indexed == 4 and st1.skipped == 0 and st1.dims == 4
        assert call_count == 1

        # 2. Second run skips all 4 notes with 0 HTTP requests
        call_count = 0
        st2 = index_vault(vault, cfg)
        assert st2.indexed == 0 and st2.skipped == 4
        assert call_count == 0

        # 3. Switching model without --rebuild fails loudly
        cfg_other = EmbeddingConfig(model="bge-m3", base_url="http://localhost:11434/v1")
        with pytest.raises(EmbeddingModelMismatchError, match="nomic-embed-text"):
            index_vault(vault, cfg_other, rebuild=False)

        # 4. Zero-HTTP local similar_notes + compute_local_cross_vault_audit integration
        call_count = 0
        sims = similar_notes(vault, "con_qubit", limit=3, min_score=0.50)
        assert call_count == 0
        assert sims and sims[0][0] == "con_entanglement"

        audit = compute_local_cross_vault_audit(vault.notes["con_qubit"], vault)
        assert any(sl.target == "con_entanglement" for sl in audit.suggested_links)

        # 5. Hybrid RRF search ranks quantum concepts cleanly (even with synonym 'quantum mechanics')
        hits = hybrid_search(vault, "quantum superposition mechanics", cfg, limit=4, mode="hybrid")
        assert hits[0].note.id in ("con_qubit", "con_entanglement")
        assert any(h.match_field == "hybrid" for h in hits)

        # 6. Clear deletes DB file cleanly
        assert clear_embedding_index(vault) is True
        assert embedding_index_status(vault)["exists"] is False


class TestEmbeddingsCLIAndTUI:
    def test_cli_embed_and_search_hybrid(self, tmp_path: Path, monkeypatch, capsys):
        vdir = _create_embed_vault(tmp_path / "vault")

        def _fake_urlopen(req, timeout=30.0):
            body = json.loads(req.data.decode("utf-8"))
            inp = body["input"]
            texts = inp if isinstance(inp, list) else [inp]
            return _FakeHTTPResp(
                {
                    "data": [
                        {"index": idx, "embedding": _semantic_vec_for_text(t)}
                        for idx, t in enumerate(texts)
                    ]
                }
            )

        monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
        monkeypatch.setenv("SCHEMARIN_EMBED_MODEL", "nomic-embed-text")
        monkeypatch.setenv("SCHEMARIN_EMBED_URL", "http://localhost:11434/v1")

        rc = cli_main(["embed", "index", "--vault", str(vdir), "--json"])
        assert rc == 0
        idx_out = json.loads(capsys.readouterr().out)
        assert idx_out["ok"] is True and idx_out["indexed"] == 4

        rc = cli_main(["embed", "status", "--vault", str(vdir), "--json"])
        assert rc == 0
        st_out = json.loads(capsys.readouterr().out)
        assert st_out["exists"] is True and st_out["model"] == "nomic-embed-text"

        rc = cli_main(["search", "fermentation baking", "--vault", str(vdir), "--hybrid", "--json"])
        assert rc == 0
        hits = json.loads(capsys.readouterr().out)
        assert hits and hits[0]["id"] == "con_sourdough"

        rc = cli_main(["embed", "clear", "--vault", str(vdir), "--json"])
        assert rc == 0
        clr_out = json.loads(capsys.readouterr().out)
        assert clr_out["cleared"] is True

    @pytest.mark.asyncio
    async def test_tui_profile_embedding_fields_and_semantic_modal(self, tmp_path: Path, monkeypatch):
        vdir = _create_embed_vault(tmp_path / "vault")
        vault = load_vault(vdir)

        def _fake_urlopen(req, timeout=30.0):
            body = json.loads(req.data.decode("utf-8"))
            inp = body["input"]
            texts = inp if isinstance(inp, list) else [inp]
            return _FakeHTTPResp(
                {
                    "data": [
                        {"index": idx, "embedding": _semantic_vec_for_text(t)}
                        for idx, t in enumerate(texts)
                    ]
                }
            )

        monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

        app = VaultApp(vault)
        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)

            # 1. Configure profile with optional embedding_model via AIProfileModal
            upsert_profile(
                AIProfile(
                    id="local-ollama",
                    name="Local Ollama",
                    provider="ollama",
                    base_url="http://localhost:11434/v1",
                    model="llama3.2",
                ),
                activate=True,
            )
            app.action_open_ai_profiles()
            await pilot.pause(0.1)
            assert isinstance(app.screen, AIProfileModal)
            prof_modal = app.screen
            prof_modal.query_one("#prof-embed-model", Input).value = "nomic-embed-text"
            prof_modal.query_one("#prof-embed-base-url", Input).value = "http://localhost:11434/v1"
            await pilot.click("#btn-prof-save")
            await pilot.pause(0.1)
            _, profs = load_profiles_store()
            assert profs["local-ollama"].embedding_model == "nomic-embed-text"

            # 2. Open SemanticSearchModal, Sync Index, search, and open hit
            app.action_open_semantic_search()
            await pilot.pause(0.1)
            assert isinstance(app.screen, SemanticSearchModal)
            sem_modal = app.screen

            # Sync in background worker
            await pilot.click("#btn-sem-sync")
            for _ in range(20):
                await pilot.pause(0.05)
                if not sem_modal.query_one("#btn-sem-sync", Button).disabled:
                    break
            assert embedding_index_status(vault)["indexed_count"] == 4

            # Search explicitly on submit
            sem_modal.query_one("#sem-query", Input).value = "distributed quorum leader"
            await pilot.click("#btn-sem-search")
            for _ in range(20):
                await pilot.pause(0.05)
                if not sem_modal.query_one("#btn-sem-search", Button).disabled:
                    break

            ol = sem_modal.query_one("#sem-results", OptionList)
            assert ol.option_count >= 1
            first_id = str(ol.get_option_at_index(0).id)
            assert first_id == "con_raft"

            # Selecting result closes modal and opens the note
            sem_modal.dismiss(first_id)
            await pilot.pause(0.1)
            assert app.current == "con_raft"
