"""Build fictional dense-heading fixtures, without measuring any tool output."""

import json
from pathlib import Path


def scenarios() -> list[dict]:
    """Return six fixed questions over two fictional manuals.

    :returns: 24,000/80,000-character bodies with 18 H2 and 50 H3 headings
    """
    result = []
    for size, name in ((24000, "Amber"), (80000, "Violet")):
        sections = []
        facts = {}
        for chapter in range(18):
            text = f"## Station {chapter + 1}: {name} relay operations\n\n"
            for detail in range(3 if chapter < 14 else 2):
                text += f"### Checklist {chapter + 1}.{detail + 1}\n\n"
                text += "- **Inventory:** count the spare labels.\n- **Inspection:** record the cabinet colour.\n\n"
                text += f"Station {chapter + 1} has its own {name.lower()} relay. Read the local decision before applying any setting.\n\n"
            if chapter in (2, 8, 15):
                facts[chapter] = (
                    f"At station {chapter + 1}, the {name.lower()} relay cooldown is {31 + chapter} minutes."
                )
                text += facts[chapter] + "\n\n"
            sections.append(text)
        remaining = size - sum(map(len, sections))
        filler = "A fictional inspector records **cabinet condition**, checks the handwritten labels, and files the observation. No setting changes in this entry.\n\n"
        for index in range(18):
            count = remaining // (18 - index)
            sections[index] += (filler * (count // len(filler) + 1))[
                : count - 2
            ] + "\n\n"
            remaining -= count
        body = "".join(sections)
        ref = f"personal/manuals/{name.lower()}-relay.md"
        for chapter in (2, 8, 15):
            result.append(
                {
                    "id": f"dense-{size}-station-{chapter + 1}",
                    "question": f"How many minutes is the {name.lower()} relay cooldown at station {chapter + 1}?",
                    "engrams": [
                        {"ref": ref, "title": f"{name} relay manual", "body": body}
                    ],
                    "evidence": [{"ref": ref, "text": facts[chapter]}],
                }
            )
    return result


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    known = json.loads((root / "eval/dream/headroom/parts-known.json").read_text())
    (root / "eval/dream/headroom/parts-review.json").write_text(
        json.dumps(known + scenarios(), ensure_ascii=False, indent=2) + "\n"
    )
