"""Run the approved private time trials with durable, fixed spend ceilings."""

import argparse
import asyncio
import contextlib
import fcntl
import hashlib
import json
import os
import random
import statistics
import subprocess
import sys
import time
import traceback
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import dream_scale as scale

ROOT = Path.home() / ".reef-eval-private/own-engrams/2026-12-14/rug162-small-v2"
IDS = ROOT.parent / "rug162-room/time-small-ids.json"
ARMS = {
    "hydrogen": ("reef_dream162_small_h2", 1.5, 7.5),
    "neon": ("reef_dream162_small_n", 3.0, 15.0),
    "carbon": ("reef_dream162_small_c", 4.0, 20.0),
}
METHOD = "v2"
THINKING = "HIGH"
BLIND_SEED = 1622026121503
LIMIT = 12_000_000
ARM_LIMITS = {"hydrogen": 2_500_000, "neon": 4_500_000, "carbon": 5_000_000}
SERVICE_CODES = frozenset(
    {
        "model_unavailable",
        "model_unreachable",
        "model_failed",
        "model_quota",
        "model_config",
        "model_free_tier",
        "model_key_missing",
    }
)


def use_hydrogen_low() -> None:
    """Select the separately approved LOW arm before configuring or opening a DB.

    This is a fixed experiment, not an arbitrary database or budget override.
    """
    global ROOT, ARMS, LIMIT, ARM_LIMITS, METHOD, THINKING, BLIND_SEED
    ROOT = ROOT.parent / "rug162-small-v3"
    ARMS = {"hydrogen": ("reef_dream162_small_hl", 1.5, 7.5)}
    LIMIT = 1_500_000
    ARM_LIMITS = {"hydrogen": LIMIT}
    METHOD = "v3"
    THINKING = "LOW"
    BLIND_SEED = 1622026121504


class CapReached(Exception):
    """The aggregate reservation cannot fit; no request may leave."""


class Budget:
    """Keep durable cumulative client usage across all databases and retries."""

    def __init__(self, root: Path) -> None:
        """Bind the private ledger.

        :param root: private artifact root or fictional test directory
        """
        self.path = root / "budget.json"
        self.lock = root / "budget.lock"

    def update(self, client: str, usage: dict, *, settle: bool = False) -> dict:
        """Reserve before sending; settlements retain even an unexpected overrun.

        :param client: unique arm/round/space identity
        :param usage: cumulative numeric usage for this client
        :param settle: an already-spent amount, never discarded
        :returns: previous client counters, for a definite pre-send refusal
        :raises CapReached: if the new reservation exceeds the shared ceiling
        """
        with self.lock.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            ledger = scale.read(self.path) if self.path.exists() else {}
            previous = ledger.get(client, {})
            total = sum(v["cost_microusd"] for k, v in ledger.items() if k != client)
            model = client.split("/", 1)[0]
            model_total = sum(
                v["cost_microusd"]
                for k, v in ledger.items()
                if k != client and k.split("/", 1)[0] == model
            )
            if not settle and (
                total + usage["cost_microusd"] > LIMIT
                or model_total + usage["cost_microusd"] > ARM_LIMITS[model]
            ):
                raise CapReached
            ledger[client] = usage
            scale.write(self.path, ledger)
            return previous


class ServiceStreak:
    """Count consecutive exhausted service failures across one model's spaces."""

    def __init__(self) -> None:
        """Start an independent arm's failure counters."""
        self.consecutive = 0
        self.maximum = 0
        self.reason: str | None = None
        self.stopped = False
        self.counts: Counter[str] = Counter()

    async def rewrite(self, model, request: dict) -> dict:
        """Continue item failures; signal the eval stop code at five in a row.

        :param model: unchanged production client with its built-in retries
        :param request: unchanged production request
        :returns: unchanged model decision
        """
        # Import after configure: dreams imports the database engine.
        from reef.dreams import DreamRefused

        self.reason = None
        try:
            decision = await model.rewrite(request)
        except DreamRefused as error:
            if error.code not in SERVICE_CODES:
                self.consecutive = 0
                raise
            self.reason = error.code
            self.counts[error.code] += 1
            self.consecutive += 1
            self.maximum = max(self.maximum, self.consecutive)
            if self.consecutive >= 5:
                self.stopped = True
                raise DreamRefused("service_streak", check=error.code) from None
            raise
        self.consecutive = 0
        return decision


def configure(arm: str) -> None:
    """Bind the one approved copy before importing database-backed modules.

    :param arm: one of the three named experimental arms
    """
    from reef.config import DatabaseSettings, get_settings

    database, input_price, output_price = ARMS[arm]
    inherited = os.environ.get("DATABASE_URL")
    parsed = urlsplit(inherited or DatabaseSettings.model_fields["url"].default)
    if (
        parsed.hostname not in scale.LOCAL
        or parsed.port != 5433
        or parsed.query
        or parsed.fragment
        or inherited
        and parsed.path != "/" + database
        or os.environ.get("REEF_MIGRATION_DATABASE_URL")
        or any(k.startswith("RAILWAY_") for k in os.environ)
    ):
        raise ValueError("Only the approved local copy is allowed")
    os.environ["DATABASE_URL"] = urlunsplit(parsed._replace(path="/" + database))
    os.environ.pop("LOGFIRE_TOKEN", None)
    os.environ.update(
        {
            "REEF_DREAM_ENABLED": "1",
            "REEF_DREAM_TIME": "1",
            "REEF_DREAM_OUTSIDE_MODEL": "1",
            "REEF_DREAM_MODEL": "gemini-4-" + arm,
            "REEF_DREAM_THINKING": THINKING,
            "REEF_DREAM_EVAL_TODAY": "2026-12-15",
            "REEF_DREAM_MAX_REQUESTS": "76",
            "REEF_DREAM_SMALL_CAP": "76",
            "REEF_DREAM_MAX_ACTIONS": "200",
            "REEF_DREAM_MAX_OUTPUT_TOKENS": "16384",
            "REEF_DREAM_TIMEOUT_SECONDS": "120",
            "REEF_DREAM_RETRIES": "2",
            "REEF_DREAM_COST_CAP_USD": str(ARM_LIMITS[arm] / 1e6),
            "REEF_DREAM_DAILY_COST_CAP_USD": "12",
            "REEF_DREAM_INPUT_USD_PER_MILLION": str(input_price),
            "REEF_DREAM_OUTPUT_USD_PER_MILLION": str(output_price),
            "REEF_SEARCH_LOG": "0",
        }
    )
    get_settings.cache_clear()
    endpoint = urlsplit(get_settings().embedding.url)
    if endpoint.hostname not in scale.LOCAL:
        raise ValueError("A local embedding service is required")


def selected_gate(original, paths: set[str]):
    """Keep selection unchanged for the approved paths, excluding only others.

    :param original: unmodified production selector
    :param paths: approved target paths within this one space
    :returns: scoped selector with the original call signature
    """

    def select(path, *args, **kwargs):
        return original(path, *args, **kwargs) if path in paths else []

    return select


async def release_account_claims(
    principal, result: dict, original_codes: frozenset[str]
) -> None:
    """Preserve production retry eligibility despite the eval stop-policy change.

    :param principal: already guarded copy owner
    :param result: unchanged job result with per-target refusal/version records
    :param original_codes: account failures production does not treat as assessed
    """
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.models import Dream

    if "dream" not in result:
        return
    unassessed = [r for r in result.get("refusals", []) if r["code"] in original_codes]
    if not unassessed:
        return
    async with transaction_scope():
        await arm(principal)
        for refused in unassessed:
            await Dream.raw(
                "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                f"{refused['engram']}:{refused['version']}",
                UUID(result["dream"]),
            )


async def run_arm(arm: str) -> dict:
    """Run two passes, late checks and undo without reading any judging labels.

    Product imports are deliberately delayed until the database guard runs.

    :param arm: approved model/database pair
    :returns: aggregate result; all text remains in private files
    """
    from datetime import date

    import dream_run
    import dream_world

    from reef import dream_time_job, dreams, embedding
    from reef.access import Principal, alias_map
    from reef.access import arm as bind
    from reef.config import get_settings
    from reef.db import DB, transaction_scope
    from reef.dream_model import OUTPUT_SCHEMA, SYSTEM, GeminiDreamModel
    from reef.dreams import DreamRefused
    from reef.models import Dream, DreamAction, Engram, Link, Revision
    from reef.spaces import outside_model_settings

    model_name = "gemini-4-" + arm
    output = ROOT / model_name
    output.mkdir(exist_ok=False)
    allowed = set(scale.read(IDS))
    if len(allowed) != 76 or any(str(UUID(i)) != i for i in allowed):
        raise ValueError("Unexpected target-id list")
    identity = scale.read(ROOT.parent.parent / "scale-156/combined/identity.json")
    principal = Principal(person_id=UUID(identity["id"]), email=identity["email"])
    origins = {
        r["id"]: r["origin"]
        for r in scale.read(ROOT.parent / "rug162-room/complete.json")["inventory"]
    }
    if Counter(origins[i] for i in allowed) != {"real": 19, "fictional": 57}:
        raise ValueError("Target origin split differs")
    budget = Budget(ROOT)
    traces, runs, late, apply_refusals, undo = [], [], [], [], []
    read_outside, sent_evidence_outside = set(), set()
    stop = None
    service_guard = ServiceStreak()
    before = after = second = None
    consent = {}
    summary = {"status": "preflight_failed"}
    applying = None
    started = time.monotonic()

    async def snapshot() -> dict:
        """Retain complete content/link/history audit using the existing format."""
        async with transaction_scope():
            await bind(principal)
            eng = await Engram.select().order_by(Engram.id)
            links = await Link.select().order_by(Link.id)
            revs = await Revision.select().order_by(Revision.created_at, Revision.id)
        grouped = defaultdict_list(revs, "engram_id")
        return json.loads(
            json.dumps(
                {
                    str(e["id"]): {
                        "flags": {"engram": e, "files": [], "pages": []},
                        "revisions": grouped.get(e["id"], []),
                        "links": [
                            l
                            for l in links
                            if e["id"] in (l["from_engram_id"], l["to_engram_id"])
                        ],
                    }
                    for e in eng
                },
                default=str,
            )
        )

    async def observed_read(reader, ids=None):
        notes = await original_read(reader, ids)
        read_outside.update(str(n.id) for n in notes if str(n.id) not in allowed)
        return notes

    async def observed_apply(who, dream, plan, reader):
        nonlocal applying
        applying = str(plan.engram_id)
        if str(plan.engram_id) not in allowed:
            raise AssertionError("Unapproved action target")
        try:
            applied = await original_apply(who, dream, plan, reader)
            if not applied:
                apply_refusals.append(
                    {
                        "round": number,
                        "engram": str(plan.engram_id),
                        "code": "version_changed",
                        "check": None,
                        "clause": None,
                    }
                )
            return applied
        except DreamRefused as error:
            apply_refusals.append(
                {
                    "round": number,
                    "engram": str(plan.engram_id),
                    "code": error.code,
                    "check": error.check,
                    "clause": error.clause,
                }
            )
            raise

    async def observed_checks(dream):
        try:
            return await original_checks(dream)
        except DreamRefused as error:
            apply_refusals.append(
                {
                    "round": number,
                    "engram": applying,
                    "code": error.code,
                    "check": error.check,
                    "clause": error.clause,
                }
            )
            raise

    original_read = dreams.DreamReader.read
    original_apply = dreams._apply_one
    original_checks = dreams.structural_checks
    original_select = dream_time_job.select_clauses
    original_validate = dream_time_job.validate_output
    original_stop_codes = dream_time_job.STOP_KEEP_ELIGIBLE

    def observed_validate(body, clauses, evidence, decision):
        rewritten = original_validate(body, clauses, evidence, decision)
        traces[-1]["validated_change"] = rewritten != body
        if rewritten == body and decision.get("changes"):
            traces[-1]["no_effect_reason"] = (
                "record_classification"
                if not decision.get("describes_present")
                else "no_effect"
            )
        return rewritten

    try:
        async with transaction_scope():
            await bind(principal)
            role = await Engram.raw(
                "SELECT rolsuper OR rolbypassrls AS privileged FROM pg_roles WHERE rolname=current_user"
            )
            if role[0]["privileged"] or await Dream.count():
                raise ValueError("Privileged role or non-fresh dream copy")
            aliases = await alias_map(principal)
        before = await snapshot()
        if len(before) != 1037 or not allowed <= before.keys():
            raise ValueError("Copied memory differs")
        by_space = {}
        for sid, alias in aliases.items():
            notes = {
                entry["flags"]["engram"]["path"]: i
                for i, entry in before.items()
                if entry["flags"]["engram"]["space_id"] == str(sid)
            }
            if set(notes.values()) & allowed:
                by_space[alias] = notes
        scale.write(output / "before.json", before)
        scale.write(
            output / "settings.json", get_settings().dream.model_dump(mode="json")
        )
        async with transaction_scope():
            for alias in by_space:
                consent[alias] = (await outside_model_settings(principal, alias))[
                    "allow_outside_model"
                ]
                await outside_model_settings(principal, alias, True)
        for number in (1, 2):
            results = []
            for space_number, (alias, notes) in enumerate(sorted(by_space.items())):
                client_key = f"{arm}/{number}/{space_number}"
                first_trace = len(traces)

                def factory(
                    settings,
                    *,
                    persist,
                    _client_key=client_key,
                    _notes=notes,
                    _number=number,
                ):
                    class Traced:
                        def __init__(self):
                            async def record(usage, *, settle=False):
                                try:
                                    previous = budget.update(
                                        _client_key, asdict(usage), settle=settle
                                    )
                                except CapReached:
                                    raise DreamRefused("cost_cap") from None
                                try:
                                    await persist(usage, settle=settle)
                                except DreamRefused:
                                    budget.update(
                                        _client_key,
                                        previous
                                        or {
                                            "input_tokens": 0,
                                            "output_tokens": 0,
                                            "thought_tokens": 0,
                                            "requests": 0,
                                            "cost_microusd": 0,
                                        },
                                        settle=True,
                                    )
                                    raise

                            self.model = GeminiDreamModel(settings, persist=record)

                        async def rewrite(self, request):
                            request_started = time.monotonic()
                            identifier = _notes.get(request["path"])
                            if identifier not in allowed:
                                raise DreamRefused("eval_guard")
                            sent_evidence_outside.update(
                                _notes[e["path"]]
                                for e in request["evidence"]
                                if _notes[e["path"]] not in allowed
                            )
                            row = {
                                "round": _number,
                                "engram": identifier,
                                "origin": origins[identifier],
                                "system": SYSTEM,
                                "schema": OUTPUT_SCHEMA,
                                "request": request,
                                "decision": None,
                                "refusals": [],
                            }
                            target = output / "requests" / f"{len(traces) + 1:04}.json"
                            traces.append(row)
                            scale.write(target, row)
                            ledger = (
                                scale.read(budget.path) if budget.path.exists() else {}
                            )
                            old = ledger.get(_client_key, asdict(self.model.usage))
                            try:
                                row["decision"] = await service_guard.rewrite(
                                    self.model, request
                                )
                                return row["decision"]
                            except DreamRefused as error:
                                row["refusals"].append(
                                    {
                                        "code": error.code,
                                        "check": error.check,
                                        "clause": error.clause,
                                    }
                                )
                                raise
                            finally:
                                row["seconds"] = time.monotonic() - request_started
                                row["service_error"] = service_guard.reason
                                ledger = (
                                    scale.read(budget.path)
                                    if budget.path.exists()
                                    else {}
                                )
                                row["usage"] = {
                                    k: v - old[k]
                                    for k, v in ledger.get(_client_key, old).items()
                                }
                                scale.write(target, row)

                    return Traced()

                paths = {p for p, i in notes.items() if i in allowed}
                with (
                    patch.object(
                        dream_time_job,
                        "select_clauses",
                        selected_gate(original_select, paths),
                    ),
                    patch.object(dreams.DreamReader, "read", observed_read),
                    patch.object(dreams, "_apply_one", observed_apply),
                    patch.object(dreams, "structural_checks", observed_checks),
                    patch.object(dream_time_job, "validate_output", observed_validate),
                    patch.object(
                        dream_time_job,
                        "STOP_KEEP_ELIGIBLE",
                        frozenset({"service_streak", "eval_guard"}),
                    ),
                    patch.object(dream_time_job, "PAUSES", {}),
                ):
                    result = await dream_time_job.run_space(
                        principal,
                        alias,
                        today=date.fromisoformat(get_settings().dream.eval_today),
                        model_factory=factory,
                    )
                await release_account_claims(principal, result, original_stop_codes)
                results.append(result)
                for index in range(first_trace, len(traces)):
                    row = traces[index]
                    row["run_status"] = result["status"]
                    row["run_reason"] = result.get("reason_code")
                    row["refusals"].extend(
                        {k: r.get(k) for k in ("code", "check", "clause")}
                        for r in result.get("refusals", [])
                        if r["engram"] == row["engram"]
                    )
                    row["refusals"].extend(
                        {k: r.get(k) for k in ("code", "check", "clause")}
                        for r in apply_refusals
                        if r["round"] == number and r["engram"] == row["engram"]
                    )
                    scale.write(output / "requests" / f"{index + 1:04}.json", row)
                runs.append({"round": number, "result": result})
                scale.write(output / "runs.json", runs)
                if service_guard.stopped:
                    stop = "service_streak"
                    break
                codes = result.get("note_refusals", []) + [result.get("reason_code")]
                if "eval_guard" in codes:
                    stop = "eval_guard"
                    break
                if any(c in {"cost_cap", "daily_cost_cap"} for c in codes):
                    stop = "cost_cap"
                    break
                if result["status"] == "refused" and result.get(
                    "reason_code"
                ) not in SERVICE_CODES | {"model_invalid", "model_incomplete"}:
                    stop = next((c for c in codes if c), "run_refused")
                    break
            with embedding_lock():
                embedded = await dream_run.reembed(principal, results)
            if embedded["failed"]:
                stop = "embedding_failed"
            for r in results:
                if "dream" in r:
                    late.append(
                        {
                            "round": number,
                            "embedding": embedded,
                            "result": await dreams.late_check(
                                principal, UUID(r["dream"])
                            )
                            if r["status"] in {"applied", "checked"}
                            else {
                                "status": "not_applicable",
                                "reason_code": r.get("reason_code"),
                            },
                        }
                    )
            if any(
                r["result"]["status"] not in {"checked", "applied", "not_applicable"}
                for r in late
            ):
                stop = stop or "late_check_failed"
            state = await snapshot()
            if state.keys() != before.keys():
                raise AssertionError("Engram membership changed")
            if any(
                state[i]["flags"] != before[i]["flags"] for i in before.keys() - allowed
            ):
                raise AssertionError("An unapproved engram changed")
            scale.write(output / f"after-{number}.json", state)
            if number == 1:
                after = state
            else:
                second = state
            scale.write(output / "late.json", late)
            if stop:
                break
    except Exception as error:  # noqa: BLE001 — no private exception content
        stop = type(error).__name__
        scale.write(
            output / "failure.json",
            {
                "class": type(error).__name__,
                "frames": [
                    {"file": Path(f.filename).name, "line": f.lineno}
                    for f in traceback.extract_tb(error.__traceback__)
                ],
            },
        )
    finally:
        if before is not None:
            after = after or await snapshot()
            second = second or after
            journal = []
            async with transaction_scope():
                await bind(principal)
                for run in runs:
                    if "dream" in run["result"]:
                        journal.extend(
                            {"round": run["round"], **a}
                            for a in await DreamAction.select()
                            .where(DreamAction.dream_id == UUID(run["result"]["dream"]))
                            .order_by(DreamAction.position)
                        )
            journal = json.loads(json.dumps(journal, default=str))
            scale.write(output / "actions.json", journal)
            for run in reversed(runs):
                r = run["result"]
                if "dream" not in r:
                    continue
                async with transaction_scope():
                    await bind(principal)
                    count = await DreamAction.count().where(
                        DreamAction.dream_id == UUID(r["dream"])
                    )
                if count:
                    undo.append(
                        await dreams.undo_actions(
                            principal, UUID(r["dream"]), channel="system"
                        )
                    )
            changed_ids = {
                i
                for i in before
                if before[i]["flags"]["engram"]["version"]
                != second[i]["flags"]["engram"]["version"]
            }
            embedder = embedding.get_embedder()
            with embedding_lock():
                for i in sorted(changed_ids):
                    async with transaction_scope():
                        await embedding.embed_engram(principal, UUID(i), embedder)
            restored = await snapshot()
            state_diffs, history_diffs = dream_world.restored_audit(
                before, second, restored
            )
            raw_diffs = sum(before[i]["flags"] != restored[i]["flags"] for i in before)
            scale.write(
                output / "undo.json",
                {
                    "results": undo,
                    "state_differences": state_diffs,
                    "history_differences": history_diffs,
                    "snapshot": restored,
                },
            )
            entries = []
            previous = before
            for number, current in ((1, after), (2, second)):
                changed = {
                    i for i in before if content(previous[i]) != content(current[i])
                }
                if not changed <= allowed:
                    raise AssertionError("Unapproved changed engram")
                for i in sorted(
                    changed | {r["engram"] for r in traces if r["round"] == number}
                ):
                    trace = [
                        r for r in traces if r["round"] == number and r["engram"] == i
                    ]
                    entries.append(
                        {
                            "round": number,
                            "engram": i,
                            "origin": origins[i],
                            "before": content(previous[i]),
                            "after": content(current[i]),
                            "changed": i in changed,
                            "decision": [t["decision"] for t in trace],
                            "proposal_not_applied": proposal_reasons(trace)
                            if i not in changed
                            else [],
                            "actions": [
                                a
                                for a in journal
                                if a["round"] == number and str(a["engram_id"]) == i
                            ],
                            "refusals": [r for t in trace for r in t["refusals"]],
                        }
                    )
                previous = current
            (ROOT / f"changes-{model_name}.jsonl").write_text(
                "".join(
                    json.dumps(e, ensure_ascii=False, default=str) + "\n"
                    for e in entries
                )
            )
            ledger = scale.read(budget.path) if budget.path.exists() else {}
            usage = {
                k: sum(v[k] for key, v in ledger.items() if key.startswith(arm + "/"))
                for k in (
                    "input_tokens",
                    "output_tokens",
                    "thought_tokens",
                    "requests",
                    "cost_microusd",
                )
            }
            refusals = Counter(
                r["code"]
                for e in entries
                for r in {
                    json.dumps(r, sort_keys=True): r for r in e["refusals"]
                }.values()
            )
            metrics = target_metrics(traces, usage["cost_microusd"])
            proposals = [e for e in entries if e["proposal_not_applied"]]
            scale.write(output / "proposals-not-applied.json", proposals)
            scale.write(
                output / "target-metrics.json",
                [
                    {
                        "engram": r["engram"],
                        "round": r["round"],
                        "seconds": r.get("seconds"),
                        "usage": r.get("usage", {}),
                    }
                    for r in traces
                ],
            )
            summary = {
                "status": stop or "completed",
                "service_failures": dict(service_guard.counts),
                "maximum_consecutive_service_failures": service_guard.maximum,
                "proposals_not_applied": len(proposals),
                "proposal_not_applied_reasons": dict(
                    Counter(
                        reason
                        for e in proposals
                        for reason in e["proposal_not_applied"]
                    )
                ),
                **metrics,
                "offered": len({r["engram"] for r in traces if r["round"] == 1}),
                "sent": len(
                    {
                        r["engram"]
                        for r in traces
                        if r["round"] == 1 and r.get("usage", {}).get("requests", 0)
                    }
                ),
                "changed": sum(e["changed"] for e in entries if e["round"] == 1),
                "refused_engrams": sum(bool(e["refusals"]) for e in entries),
                "refusals": dict(refusals),
                **usage,
                "seconds": time.monotonic() - started,
                "second_changes": sum(e["changed"] for e in entries if e["round"] == 2)
                if any(r["round"] == 2 for r in runs)
                else None,
                "second_run": any(r["round"] == 2 for r in runs),
                "undo_exact": not state_diffs and not history_diffs,
                "undo_differences": len(set(state_diffs) | set(history_diffs)),
                "undo_raw_metadata_differences": raw_diffs,
                "evidence_outside_read": len(read_outside),
                "evidence_outside_sent": len(sent_evidence_outside),
                "late_checks": [r["result"]["status"] for r in late],
            }
        if stop and summary["status"] == "preflight_failed":
            summary["status"] = stop
        scale.write(output / "summary.json", summary)
        async with transaction_scope():
            for alias, value in consent.items():
                await outside_model_settings(principal, alias, value)
        await DB.close_connection_pool()
    return summary


@contextlib.contextmanager
def embedding_lock():
    """Serialize local embedding across arms without serializing model requests."""
    with (ROOT / "embedding.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def proposal_reasons(traces: list[dict]) -> list[str]:
    """Explain unapplied proposals from recorded checks, without judging content.

    :param traces: request traces for one target and pass
    :returns: distinct recorded refusal or no-effect codes
    """
    reasons = set()
    for trace in traces:
        if not (trace.get("decision") or {}).get("changes"):
            continue
        reasons.update(r["code"] for r in trace["refusals"])
        if not reasons:
            reasons.add(
                trace.get("no_effect_reason")
                or trace.get("run_reason")
                or "not_applied"
            )
    return sorted(reasons)


def target_metrics(traces: list[dict], cost: int) -> dict:
    """Report timing and cost for sent first-pass targets, and incomplete usage.

    :param traces: private request records
    :param cost: conservative total model cost in microdollars
    :returns: counts and numeric measurements only, never ids or source text
    """
    sent = [
        r for r in traces if r["round"] == 1 and r.get("usage", {}).get("requests", 0)
    ]
    seconds = [r["seconds"] for r in sent]
    return {
        "seconds_per_target_median": statistics.median(seconds) if seconds else None,
        "seconds_per_target_maximum": max(seconds) if seconds else None,
        "dollars_per_target": cost / 1e6 / len(sent) if sent else None,
        "incomplete_requests": [
            {"request_number": n, **r.get("usage", {})}
            for n, r in enumerate(traces, 1)
            if any(e["code"] == "model_incomplete" for e in r["refusals"])
        ],
    }


def defaultdict_list(rows: list[dict], key: str) -> dict:
    """Group audit rows without changing their order.

    :param rows: database rows
    :param key: grouping column
    :returns: keyed ordered rows
    """
    result = {}
    for row in rows:
        result.setdefault(row[key], []).append(row)
    return result


def content(entry: dict) -> dict:
    """Extract exact user-visible state for change and judging exports.

    :param entry: audit entry
    :returns: path, title, tags and body
    """
    return {k: entry["flags"]["engram"][k] for k in ("path", "title", "tags", "body")}


def collect() -> dict:
    """Build blinded judging items and aggregate summaries without judging them.

    :returns: per-model counters only
    """
    from datetime import date

    from reef.dream_time import select_clauses

    summary, items = {}, []
    for arm in ARMS:
        name = "gemini-4-" + arm
        path = ROOT / name / "summary.json"
        summary[name] = (
            scale.read(path)
            if path.exists()
            else {
                "status": "failed"
                if (ROOT / f"{arm}-failure.json").exists()
                else "not_run"
            }
        )
        changes = ROOT / f"changes-{name}.jsonl"
        if not changes.exists():
            changes.write_text("")
        if not path.exists():
            continue
        before = scale.read(ROOT / name / "before.json")
        for line in changes.read_text().splitlines():
            change = json.loads(line)
            if change["round"] != 1 or not change["changed"]:
                continue
            e = before[change["engram"]]["flags"]["engram"]
            clauses = select_clauses(
                e["path"],
                e["title"],
                e["body"],
                date(2026, 12, 15),
                written=date.fromisoformat(e["created_at"][:10]),
            )
            items.append(
                (
                    name,
                    {
                        "engram": change["engram"],
                        "origin": change["origin"],
                        "before": change["before"],
                        "after": change["after"],
                        "flagged_passages": [c.text for c in clauses],
                    },
                )
            )
    random.Random(BLIND_SEED).shuffle(items)
    judging, key = [], {}
    for n, (model, item) in enumerate(items, 1):
        identifier = f"item-{n:04}"
        judging.append({"id": identifier, **item})
        key[identifier] = (
            {"model": model, "thinking": THINKING} if METHOD == "v3" else model
        )
    scale.write(ROOT / "judging.json", judging)
    scale.write(ROOT / "key.json", key)
    if METHOD == "v3":
        high = scale.read(
            ROOT.parent / "rug162-small-v2/gemini-4-hydrogen/summary.json"
        )
        fields = (
            "sent",
            "changed",
            "requests",
            "cost_microusd",
            "seconds",
            "seconds_per_target_median",
            "seconds_per_target_maximum",
            "dollars_per_target",
            "second_changes",
            "undo_exact",
        )
        summary["gemini-4-hydrogen"]["high_v2_comparison"] = {
            key: high.get(key) for key in fields
        }
    scale.write(ROOT / "summary.json", summary)
    lines = [
        f"# RUG-162 small time trial — method {METHOD}",
        "",
        "No builder judgement. Costs are conservative accounted spend, not an invoice.",
        "",
        "| Model | Status | Offered | Changed | Requests | Input | Output incl. thinking | Thinking | USD | Second changes | Undo exact |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for model, s in summary.items():
        lines.append(
            f"| {model} | {s['status']} | {s.get('offered', 0)} | {s.get('changed', 0)} | {s.get('requests', 0)} | {s.get('input_tokens', 0)} | {s.get('output_tokens', 0)} | {s.get('thought_tokens', 0)} | {s.get('cost_microusd', 0) / 1e6:.6f} | {s['second_changes'] if s.get('second_run') else '—'} | {s.get('undo_exact', '—')} |"
        )
    lines += [
        "",
        "Detailed numeric refusal, timing, evidence, late-check and undo counters:",
        "",
        "```json",
        json.dumps(summary, indent=2),
        "```",
    ]
    if METHOD == "v3":
        low = summary["gemini-4-hydrogen"]
        lines += [
            "",
            "## Hydrogen: HIGH v2 and LOW v3",
            "",
            "| Thinking | Sent | Changed | USD | Median seconds/target | Maximum seconds/target | USD/target |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for level, row in (("HIGH", high), ("LOW", low)):
            lines.append(
                f"| {level} | {row.get('sent')} | {row.get('changed')} | {row.get('cost_microusd', 0) / 1e6:.6f} | {row.get('seconds_per_target_median')} | {row.get('seconds_per_target_maximum')} | {row.get('dollars_per_target')} |"
            )
    notes = ROOT / "trial-notes.md"
    if notes.exists():
        lines += ["", notes.read_text()]
    (ROOT / "summary.md").write_text("\n".join(lines) + "\n")
    return summary


def main() -> None:
    """Launch three parallel isolated processes; all child logs stay private."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--hydrogen-low", action="store_true")
    args = parser.parse_args()
    if args.hydrogen_low:
        use_hydrogen_low()
        if args.arm and args.arm not in ARMS:
            parser.error("The LOW experiment permits Hydrogen only")
    if args.collect:
        print(json.dumps(collect()))
        return
    if args.arm:
        configure(args.arm)
        with (
            (ROOT / f"{args.arm}.log").open("a") as log,
            contextlib.redirect_stdout(log),
            contextlib.redirect_stderr(log),
        ):
            try:
                result = asyncio.run(run_arm(args.arm))
            except Exception as error:  # noqa: BLE001 — never persist key/provider exception text
                scale.write(
                    ROOT / f"{args.arm}-failure.json",
                    {
                        "class": type(error).__name__,
                        "frames": [
                            {"file": Path(f.filename).name, "line": f.lineno}
                            for f in traceback.extract_tb(error.__traceback__)
                        ],
                    },
                )
                raise SystemExit(2) from None
        raise SystemExit(0 if result["status"] == "completed" else 2)
    if not (ROOT / f"method-{METHOD}.md").exists():
        raise SystemExit(f"Freeze method-{METHOD}.md first")
    if (ROOT / "started.json").exists():
        raise SystemExit("Existing trial; inspect rather than replaying writes")
    scale.write(
        ROOT / "started.json",
        {
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "method_sha256": hashlib.sha256(
                (ROOT / f"method-{METHOD}.md").read_bytes()
            ).hexdigest(),
            "ids_sha256": hashlib.sha256(IDS.read_bytes()).hexdigest(),
        },
    )
    children = {
        arm: subprocess.Popen(
            [sys.executable, __file__, "--arm", arm]
            + (["--hydrogen-low"] if args.hydrogen_low else [])
        )
        for arm in ARMS
    }
    exit_codes = {arm: child.wait() for arm, child in children.items()}
    scale.write(ROOT / "exit-codes.json", exit_codes)
    print(json.dumps(collect(), sort_keys=True))


if __name__ == "__main__":
    main()
