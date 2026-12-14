"""Guard the paired inputs and local adapters without calling an outside model."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import dream_scale as scale
import pytest
from dream_scale_assistant import sessions
from dream_scale_assistant_runtime import DiskStore, distribution, ready


def test_paired_inputs_have_the_same_events_and_no_future_material() -> None:
    """Both profiles see each fact only once its original episode has happened."""
    world = scale.read(scale.ROOT / "eval/dream/scale/pilot.json")
    rows = sessions(world)
    assert rows == scale.read(scale.ROOT / "eval/dream/scale/assistant-sessions.json")
    assert len(rows) == 40
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)
    facts = {f["id"]: f for f in world["facts"]}
    assert {f for r in rows for f in r["facts"]} == set(facts)
    assert sum(len(r["files"]) for r in rows) == 40
    for row in rows:
        for fid in row["facts"]:
            assert facts[fid]["observed"] <= row["date"]
            assert facts[fid]["quote"] in row["many"]
            assert facts[fid]["quote"] in row["living"]
        visible = json.dumps({k: row[k] for k in ("many", "living", "files")})
        for f in facts.values():
            if f["observed"] > row["date"]:
                assert f["quote"] not in visible
        assert "expected_version" not in visible
        assert "fact_ids" not in visible


async def test_local_store_cannot_escape_and_preserves_bytes(tmp_path: Path) -> None:
    """The object-store substitution is contained; file contents remain exact."""
    store = DiskStore(tmp_path)
    await store.put("attachments/example", b"fictional text", "text/markdown")
    assert await store.get("attachments/example") == b"fictional text"
    assert (await store.signed_url("attachments/example", 60)).startswith("file:")
    for key in ("../outside", "/absolute"):
        with pytest.raises(scale.PilotError):
            await store.put(key, b"no", "text/plain")


def test_shape_quantiles_use_all_engrams() -> None:
    """Length diagnostics do not discard short stubs or long outliers."""
    result = distribution([100, 1000, 10000, 40000])
    assert result == {
        "n": 4,
        "median": 5500.0,
        "p75": 17500.0,
        "p90": 31000.0,
        "max": 40000,
    }
    assert distribution([])["n"] == 0


async def test_embedding_refresh_includes_existing_vectors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Updates need fresh vectors even when a whole-engram vector already exists."""
    from contextlib import asynccontextmanager

    import dream_scale_assistant_runtime as runtime

    @asynccontextmanager
    async def transaction():
        """Provide a fake transaction for the adapter check."""
        yield

    class Rows:
        """Return fake identifiers without querying a database."""

        id = "id"

        @staticmethod
        async def select(*args):
            """Return one already-indexed engram."""
            return [{"id": "existing"}]

    class Files:
        """No files in this case."""

        id = "id"
        objects = AsyncMock(return_value=[])
        select = AsyncMock(return_value=[])

    monkeypatch.setattr(runtime, "transaction_scope", transaction)
    monkeypatch.setattr(runtime, "arm", AsyncMock())
    monkeypatch.setattr(runtime, "Engram", Rows)
    monkeypatch.setattr(runtime, "Attachment", Files)
    monkeypatch.setattr(runtime.embedding, "get_embedder", lambda: "embedder")
    monkeypatch.setattr(
        runtime.embedding, "engrams_lacking", AsyncMock(return_value=[])
    )
    monkeypatch.setattr(runtime.embedding, "files_lacking", AsyncMock(return_value=[]))
    embed = AsyncMock()
    monkeypatch.setattr(runtime.embedding, "embed_engram", embed)
    await ready("person", tmp_path)
    embed.assert_awaited_once_with("person", "existing", "embedder")
