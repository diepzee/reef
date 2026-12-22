"""Run the frozen paired pilot with the conversation runner's actual assistant."""

import argparse
import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import dream_scale as scale


def sessions(world: dict) -> list[dict]:
    """Build forty paired person inputs without exposing scripted filing choices.

    :param world: first pilot's chronological life events and ledger
    :returns: dated inputs, with only the person's material differing
    """
    facts = {f["id"]: f for f in world["facts"]}
    episodes = world["sessions"]
    archive: list[str] = []
    result = []
    for i in range(40):
        batch = episodes[i * len(episodes) // 40 : (i + 1) * len(episodes) // 40]
        ids = list(
            dict.fromkeys(fid for e in batch for c in e["calls"] for fid in c["facts"])
        )
        detailed = "\n\n".join(
            f"### {facts[f]['observed']}\n\n{facts[f]['quote']}\n\n{facts[f]['context']}"
            for f in ids
        )
        archive.append(detailed)
        day = batch[-1]["date"]
        introduction = (
            "Ik ben Nora, ik woon met Mats en onze kinderen Liv en Bo in Dauwdam. "
            "Evi is onze buurvrouw en Pavel mijn collega. "
            if i == 0
            else ""
        )
        common = f"Het is {day}. {introduction}Even bijpraten; onthoud dit voor me.\n\n"
        short = "\n".join(facts[f]["quote"] for f in ids)
        full = common + detailed
        notebook = "# Mijn huishoud- en werkboek\n\n" + "\n\n".join(archive)
        if (i + 1) % 5 == 0:
            full += (
                "\n\nDit is ook mijn bijgewerkte eigen werkboek, inclusief de eerdere datums:\n\n"
                + notebook
            )
        followup = ""
        if (i + 1) % 4 == 0:
            entity = facts[ids[0]]["entity"]
            name = next(e["name"] for e in world["entities"] if e["id"] == entity)
            followup = f"\n\nWat weet je nog over {name} uit wat ik je eerder vertelde?"
        result.append(
            {
                "id": f"session-{i + 1:02}",
                "date": day,
                "facts": ids,
                "many": common + short + followup,
                "living": full + followup,
                "files": [
                    {
                        "filename": f"materiaal-{day}.md",
                        "description": f"Mijn materiaal van {day}",
                        "body": detailed,
                    },
                    {
                        "filename": f"werkboek-{day}.md",
                        "description": f"Mijn gedateerde werkboek, stand {day}",
                        "body": notebook,
                    },
                ]
                if (i + 1) % 2 == 0
                else [],
            }
        )
    return result


def conversation_runner() -> Any:
    """Import the existing command builder after the dedicated database is bound.

    :returns: conversation runner module
    """
    directory = scale.ROOT / "scripts/conversations"
    sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location(
        "scale_conversations", directory / "run.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


async def run(args: argparse.Namespace) -> None:
    """Run completed sessions once, stopping on ambiguous or failed turns.

    :param args: dedicated database, profile and local output
    """
    import dream_scale_assistant_runtime as runtime

    from reef.config import get_settings
    from reef.db import DB

    output = args.output.resolve()
    if not output.is_relative_to(scale.ROOT):
        raise scale.PilotError("Keep artifacts inside this worktree")
    output.mkdir(parents=True, exist_ok=True)
    if urlsplit(get_settings().embedding.url).hostname not in scale.LOCAL:
        raise scale.PilotError("Use a local embedding service")
    if not get_settings().reading.enabled:
        raise scale.PilotError(
            "Enable local file text reading with REEF_FILE_TEXT=true"
        )
    if (output / "failure.json").exists() or (output / "service-failure.json").exists():
        raise scale.PilotError("A failed session needs inspection before resuming")
    inputs = scale.read(scale.ROOT / "eval/dream/scale/assistant-sessions.json")
    manifest = {
        "inputs": scale.digest(inputs),
        "profile": args.profile,
        "database": args.database,
        "model": "gpt-6-astra",
        "embedding": get_settings().embedding.model,
        "protocol": scale.digest(
            (scale.ROOT / "eval/dream/scale/ASSISTANT-PROTOCOL.md").read_text()
        ),
    }
    marker = output / "manifest.json"
    if marker.exists() and scale.read(marker) != manifest:
        raise scale.PilotError("Frozen inputs or settings changed")
    scale.write(marker, manifest)
    await runtime.prepare(output)
    try:
        principal = await runtime.owner(output)
        await runtime.ready(principal, output)
        completed = sorted((output / "sessions").glob("session-??.json"))
        if completed and scale.read(completed[-1])[
            "snapshot"
        ] != await runtime.snapshot(principal):
            raise scale.PilotError("Memory differs from the last completed session")
        runner = conversation_runner()
        empty = output / "empty"
        empty.mkdir(exist_ok=True)
        for item in inputs:
            receipt = output / "sessions" / f"{item['id']}.json"
            pending = output / "sessions" / f"{item['id']}.started.json"
            if receipt.exists():
                if scale.read(receipt)["input_hash"] != scale.digest(item):
                    raise scale.PilotError("Completed input changed")
                continue
            if pending.exists():
                raise scale.PilotError(
                    "Pending session needs inspection; do not resend writes"
                )
            prior = (
                sorted((output / "sessions").glob("session-??.json"))
                if (output / "sessions").exists()
                else []
            )
            if prior and scale.read(prior[-1])["snapshot"] != await runtime.snapshot(
                principal
            ):
                raise scale.PilotError("Memory differs from the last completed session")
            scale.write(pending, {"input_hash": scale.digest(item)})
            files = (
                await runtime.upload(principal, output, item)
                if args.profile == "living"
                else []
            )
            message = item[args.profile]
            if files:
                message += (
                    "\n\nIk heb deze bestanden meegebracht en opgeslagen:\n"
                    + "\n".join(f"- {f['filename']}: {f['ref']}" for f in files)
                )
            scale.write(
                output / "inputs" / f"{item['id']}.json",
                {"message": message, "files": files},
            )
            prefix = "mcp_servers.reef_local"
            server = runner.Server(
                "reef_local",
                (
                    f"{prefix}.command={json.dumps(sys.executable)}",
                    f"{prefix}.args={json.dumps([str(scale.ROOT / 'scripts/eval/dream_scale_assistant.py'), 'serve', '--database', args.database, '--output', str(output), '--date', item['date'], '--session', item['id']])}",
                    f"{prefix}.cwd={json.dumps(str(scale.ROOT))}",
                    f"{prefix}.env_vars={json.dumps(['DATABASE_URL', 'REEF_EMBEDDING_URL', 'REEF_FILE_TEXT', 'TMPDIR'])}",
                    f"{prefix}.startup_timeout_sec=60",
                ),
                lambda: "Check the local pilot server",
            )
            command = runner.codex_command(
                server, tools=None, session_id=None, workdir=empty
            )
            command[-1:-1] = [
                "--disable",
                "multi_agent",
                "--disable",
                "multi_agent_v2",
                "--ephemeral",
            ]
            env = {
                k: v
                for k, v in os.environ.items()
                if k
                in {
                    "PATH",
                    "HOME",
                    "LANG",
                    "TMPDIR",
                    "DATABASE_URL",
                    "REEF_EMBEDDING_URL",
                    "REEF_FILE_TEXT",
                }
            }
            env["CODEX_HOME"] = str(runner.codex_home())
            started = time.perf_counter()
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            try:
                stdout, _stderr = await asyncio.wait_for(
                    process.communicate(message.encode()), timeout=900
                )
            except TimeoutError:
                process.kill()
                await process.wait()
                raise scale.PilotError(
                    "Assistant timed out; inspect pending session"
                ) from None
            parsed = runner.parse_events(stdout.decode().splitlines())
            # Do not persist private reasoning events or the inherited environment.
            record = {
                **asdict(parsed),
                "seconds": time.perf_counter() - started,
                "input_hash": scale.digest(item),
                "snapshot": await runtime.snapshot(principal),
                "returncode": process.returncode,
            }
            scale.write(
                receipt, json.loads(sys.modules["score"].redact(json.dumps(record)))
            )
            if (
                parsed.error
                or parsed.other_tools
                or process.returncode
                or any(
                    not t.ok and t.output_text == runtime.server.FAILED
                    for t in parsed.tool_calls
                )
                or (output / "service-failure.json").exists()
            ):
                scale.write(
                    output / "failure.json",
                    {
                        "session": item["id"],
                        "error": parsed.error,
                        "other_tools": parsed.other_tools,
                        "returncode": process.returncode,
                    },
                )
                raise scale.PilotError(
                    "Assistant session failed; inspect saved session"
                )
            pending.unlink()
            print(
                f"{args.profile} {item['id']}: {len(parsed.tool_calls)} tools, {record['seconds']:.1f}s",
                flush=True,
            )
            await runtime.export(principal, output)
        await runtime.export(principal, output)
    finally:
        await DB.close_connection_pool()


def main() -> None:
    """Bind the dedicated database before importing any product database code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "serve", "export", "measure"))
    parser.add_argument(
        "--database",
        required=True,
        choices=("reef_dream_a", "reef_dream_b", "reef_dream_c"),
    )
    parser.add_argument("--profile", choices=("many", "living"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--date")
    parser.add_argument("--session")
    args = parser.parse_args()
    if args.action == "run" and args.profile is None:
        parser.error("run needs --profile many or living")
    if args.action == "serve" and (not args.date or not args.session):
        parser.error("serve needs --date and --session")
    scale.configure(args.database)
    import dream_scale_assistant_runtime as runtime

    if args.action == "serve":
        runtime.serve(args)
    elif args.action == "run":
        asyncio.run(run(args))
    else:
        asyncio.run(runtime.finish(args))


if __name__ == "__main__":
    main()
