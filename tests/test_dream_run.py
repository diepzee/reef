"""Exercise the measuring runner with a loaded tiny copy and fake models."""

import json
import re
from types import SimpleNamespace

import dream_run
import dream_world
import pytest
import world_load
from conftest import caller_for
from test_dream_world import tiny  # noqa: F401 - shared fixture
from test_embedding import FakeEmbedder

from reef import embedding
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_model import Usage
from reef.dreams import DreamRefused
from reef.models import DreamAction
from reef.spaces import create_space, outside_model_settings


@pytest.mark.parametrize("database", ["reef", "reef_test", "postgres"])
def test_refuse_shared_database(database):
    """The runner cannot write into shared local stores."""
    with pytest.raises(ValueError):
        dream_run.isolated_database(f"postgresql://localhost:5433/{database}")


async def _prepare(world, tiny, monkeypatch):  # noqa: F811
    """Load the tiny copy with dreaming on and a deterministic fake dreamer.

    :returns: owner caller, fixture data, adapter, model class and its requests
    """
    roots, ledgers = tiny
    data = dream_world.fixture("time", roots, ledgers)
    caller = caller_for(world[0])
    async with transaction_scope():
        await create_space(caller.principal, "gezin")
        await outside_model_settings(caller.principal, "personal", True)
        await outside_model_settings(caller.principal, "gezin", True)
    await world_load.load_export(caller.principal, data["export"], dated=True)
    for key in ("enabled", "time", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    calls = []

    class Model:
        """A deterministic tense change only."""

        provider = "fake-dreamer"

        def __init__(self, settings, *, persist):
            """Accept the real client's settings and recorder."""

        async def rewrite(self, request):
            """Return the same plan in past tense.

            :param request: actual planner input
            :returns: rewritten note
            """
            calls.append(request)
            return {
                "describes_present": True,
                "changes": [
                    {
                        "index": c["index"],
                        "status": "planned",
                        "evidence_id": None,
                        "outcome": None,
                    }
                    for c in request["clauses"]
                    if re.search(rf"⟦{c['index']}⟧[^⟦]*is planned", request["note"])
                ],
            }

    adapter = dream_run.LoadedCopy(caller.principal, data["export"])

    async def passages(question):
        """Supply only a fixed returned passage, without retrieval services."""
        snapshot, _ = await adapter.snapshot()
        note = snapshot["spaces"][0]["engrams"][1]
        return [{"ref": "personal/" + note["path"], "passage": note["body"]}]

    monkeypatch.setattr(adapter, "passages", passages)
    return caller, data, adapter, Model, calls


async def test_measure_fake_copy(world, tiny, tmp_path, monkeypatch):  # noqa: F811
    """Export all phases, ten dreams and honest append-only undo evidence."""
    caller, data, adapter, Model, calls = await _prepare(world, tiny, monkeypatch)
    output = tmp_path / "measurement"
    answer_inputs = []

    async def answer(request):
        """Record the answerer's restricted input and return an actual fake answer."""
        assert set(request) == {"question", "today", "passages"}
        assert len(request["passages"]) <= 5
        assert request["today"] == "2027-03-15"
        answer_inputs.append(request)
        return "The outcome is unknown."

    report = await dream_run.measure(
        adapter,
        data,
        output,
        model_factory=Model,
        answerer=SimpleNamespace(provider="independent", model="fake", answer=answer),
    )
    assert len(answer_inputs) == 2 * len(data["questions"])
    # The log's entries date from before it was written: a record, never sent.
    assert [c["path"] for c in calls] == ["huis/visit.md"]
    assert calls[0]["written"] == "2026-11-01"
    assert report["B7"]["status"] == "pass"
    assert report["B9"]["status"] == "pass"
    assert report["B9"]["history_preserved"]
    assert dream_world.items(
        json.loads((output / "before.json").read_text())
    ) == dream_world.items(json.loads((output / "undo.json").read_text()))
    assert (output / "after-10.json").exists()
    assert (output / "judge-request.json").exists()
    runs = json.loads((output / "runs.json").read_text())
    assert len(runs["runs"]) == 10
    (trace_path,) = (output / "requests").glob("*.json")
    trace = json.loads(trace_path.read_text())
    assert trace["request"] == calls[0]
    assert trace["decision"]["changes"][0]["status"] == "planned"
    assert trace["thinking"] == "LOW" and trace["refusals"] == []
    assert all(
        "thought_tokens" in usage and "requests" in usage for usage in runs["usage"]
    )
    # Without an embedding service nothing is re-embedded.
    assert runs["reembedded"] == [{"engrams": 0, "failed": 0}] * 10
    async with transaction_scope():
        await arm(caller.principal)
        assert await DreamAction.count().where(DreamAction.kind == "rewrite") == 1


async def test_changed_engrams_are_reembedded_before_recall(
    world,
    tiny,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    """After a dream, recall searches the new text, not the old vectors."""
    _, data, adapter, Model, _ = await _prepare(world, tiny, monkeypatch)
    fake = FakeEmbedder()
    monkeypatch.setattr(get_settings().embedding, "url", "http://test.invalid")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    sent_at_recall = []

    async def answer(request):
        """Note what the embedder had received when each answer was asked for."""
        sent_at_recall.append(list(fake.sent))
        return "Unknown."

    output = tmp_path / "measurement"
    await dream_run.measure(
        adapter,
        data,
        output,
        model_factory=Model,
        answerer=SimpleNamespace(provider="independent", model="fake", answer=answer),
    )
    runs = json.loads((output / "runs.json").read_text())
    assert runs["reembedded"][0] == {"engrams": 1, "failed": 0}
    assert all(r == {"engrams": 0, "failed": 0} for r in runs["reembedded"][1:])
    # The rewritten text reached the embedder before the after-recall.
    questions = len(data["questions"])
    assert not any("(planned;" in t for t in sent_at_recall[questions - 1])
    assert any("(planned;" in t for t in sent_at_recall[questions])


async def test_failed_reembedding_is_counted_and_charged(
    world,
    tiny,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    """A failing embedding service is counted, keeps its charge, and the run goes on.

    ``embed_engram`` reports a bad answer as ``ServiceFailed``, with the sent
    pieces already charged; the runner must let that charge commit. The
    runner catches only ``ServiceFailed``, so this run finishing proves the
    bad answer took that path.
    """
    caller, data, adapter, Model, _ = await _prepare(world, tiny, monkeypatch)

    class Broken(FakeEmbedder):
        """Answer with something that is not vectors."""

        async def embed(self, texts):
            """Refuse every passage."""
            raise embedding.BadEmbedding("not vectors")

    fake = Broken()
    monkeypatch.setattr(get_settings().embedding, "url", "http://test.invalid")
    monkeypatch.setattr(get_settings().embedding, "model", fake.model_id)
    monkeypatch.setattr(embedding, "get_embedder", lambda: fake)
    output = tmp_path / "measurement"
    await dream_run.measure(adapter, data, output, model_factory=Model)
    runs = json.loads((output / "runs.json").read_text())
    assert runs["reembedded"][0] == {"engrams": 0, "failed": 1}
    async with transaction_scope():
        await arm(caller.principal)
        assert await embedding.spent_today(caller.principal) > 0


async def test_judge_failure_keeps_run_data(
    world,
    tiny,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    """runs.json is written before the judge is called."""
    _, data, adapter, Model, _ = await _prepare(world, tiny, monkeypatch)

    async def judge(request):
        """Fail like an unavailable independent judge."""
        raise ValueError("Independent model failed.")

    output = tmp_path / "measurement"
    with pytest.raises(ValueError, match="Independent model failed"):
        await dream_run.measure(
            adapter,
            data,
            output,
            model_factory=Model,
            judge=SimpleNamespace(provider="independent", model="fake", judge=judge),
        )
    assert len(json.loads((output / "runs.json").read_text())["runs"]) == 10
    assert not (output / "report.json").exists()


async def test_same_provider_hook_refused(tmp_path):
    """A dreamer's own provider cannot impersonate the independent reviewer."""
    with pytest.raises(ValueError, match="different provider"):
        await dream_run.measure(
            None,
            {},
            tmp_path / "unused",
            answerer=SimpleNamespace(provider="google"),
        )


def test_undated_copy_is_named():
    """A note loaded without its source date is reported, so the run can refuse."""
    source = {
        "spaces": [
            {
                "alias": "personal",
                "engrams": [
                    {"path": "a.md", "date": "2026-11-01"},
                    {"path": "b.md", "date": "2026-03-02"},
                    {"path": "c.md"},
                ],
            }
        ]
    }
    audit = {
        "personal/a.md": {"flags": {"engram": {"created_at": "2026-11-01 12:00:00"}}},
        "personal/b.md": {"flags": {"engram": {"created_at": "2026-12-07 09:13:00"}}},
        "personal/c.md": {"flags": {"engram": {"created_at": "2026-12-07 09:13:00"}}},
    }
    assert dream_run.undated(source, audit) == ["personal/b.md"]


@pytest.mark.parametrize("failure", ["validation", "provider", "exception", None])
async def test_request_trace_retains_usage_and_refusals(
    world,
    tiny,  # noqa: F811 - shared fixture
    tmp_path,
    monkeypatch,
    failure,
):
    """Keep decisions and failed checks even when the job refuses a request."""
    _, data, adapter, Model, _ = await _prepare(world, tiny, monkeypatch)
    output = tmp_path / "measurement"
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "secret-sentinel")

    class Measured(Model):
        """Simulate a billed request with retries without making an HTTP call."""

        def __init__(self, settings, *, persist):
            self.persist = persist
            self.usage = Usage()

        async def rewrite(self, request):
            """Assert durability before returning a decision or a closed failure."""
            (path,) = (output / "requests").glob("*.json")
            assert json.loads(path.read_text())["status"] == "started"
            self.usage = Usage(
                input_tokens=17,
                output_tokens=23,
                thought_tokens=19,
                requests=2,
                cost_microusd=199,
            )
            await self.persist(self.usage, settle=True)
            if failure == "provider":
                raise DreamRefused("model_incomplete", check="finish_reason")
            if failure == "exception":
                raise ValueError("secret-sentinel")
            if failure == "validation":
                return {"describes_present": True, "changes": [{"index": 999}]}
            return await super().rewrite(request)

    await dream_run.measure(adapter, data, output, model_factory=Measured)
    (path,) = (output / "requests").glob("*.json")
    raw = path.read_text()
    trace = json.loads(raw)
    assert "secret-sentinel" not in raw
    assert trace["usage"]["thought_tokens"] == 19
    assert trace["usage"]["requests"] == 2
    if failure == "validation":
        assert trace["decision"]["changes"] == [{"index": 999}]
        assert trace["refusals"] == [
            {"code": "model_invalid", "clause": None, "check": "index"}
        ]
    elif failure == "provider":
        assert trace["refusals"][0]["check"] == "finish_reason"
    elif failure == "exception":
        assert trace["refusals"][0]["code"] == "planner_failed"
    else:
        assert trace["refusals"] == []
