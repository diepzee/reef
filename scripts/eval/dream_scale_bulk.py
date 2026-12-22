"""Generate fiction in isolation and measure private known-item probes locally."""

import argparse
import asyncio
import contextlib
import os
import random
import re
import sys
import traceback
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import dream_scale as scale

BULK_DB = "reef_scale_bulk_156"
BASE_DB = "reef_scale_base_156"
MIX_DB = "reef_scale_mix_156"
DATABASES = (BULK_DB, BASE_DB, MIX_DB)
PRIVATE = Path.home() / ".reef-eval-private/own-engrams"
SOURCE = PRIVATE / "2026-12-14"
PROTOCOL = scale.ROOT / "eval/dream/scale/BULK-PROTOCOL.md"
LIMIT = 1000
SESSIONS = 3500
HOURS = 30


def configure(database: str) -> None:
    """Bind only this experiment's databases and local services before DB imports.

    :param database: one fixed isolated database name
    """
    from reef.config import DatabaseSettings

    if database not in DATABASES:
        raise scale.PilotError("Unknown scale database")
    inherited = os.environ.get("DATABASE_URL")
    parsed = urlsplit(inherited or DatabaseSettings.model_fields["url"].default)
    if (
        parsed.hostname not in scale.LOCAL
        or parsed.port != 5433
        or parsed.query
        or parsed.fragment
    ):
        raise scale.PilotError("Use localhost:5433 without connection overrides")
    if inherited and parsed.path != "/" + database:
        raise scale.PilotError("Inherited database differs from this action")
    if os.environ.get("REEF_MIGRATION_DATABASE_URL") or any(
        k.startswith("RAILWAY_") for k in os.environ
    ):
        raise scale.PilotError("Remove deployment overrides")
    os.environ["DATABASE_URL"] = urlunsplit(parsed._replace(path="/" + database))
    os.environ["REEF_DREAM_ENABLED"] = "0"
    os.environ["REEF_SEARCH_LOG"] = "0"
    os.environ.pop("LOGFIRE_TOKEN", None)
    os.environ["REEF_EMBEDDING_DAILY_CAP"] = "100000"
    os.environ["REEF_RERANK_PASSAGES"] = "1"
    os.environ["REEF_RERANK_PASSAGE_CHARS"] = "1000"
    os.environ["REEF_RERANK_SECONDS"] = "5"


def life() -> list[dict]:
    """Freeze one person's new subjects and dated follow-ups, independent of search.

    :returns: 3,500 short person messages, two conversations per simulated day
    """
    rng = random.Random(1562026)
    prefixes = [
        "Barnsteen",
        "Berken",
        "Blauwe",
        "Brons",
        "Dauw",
        "Duin",
        "Eiken",
        "Gouden",
        "Hazelaar",
        "Iepen",
        "IJsvogel",
        "Kastanje",
        "Koper",
        "Koren",
        "Linde",
        "Maan",
        "Merel",
        "Mos",
        "Oever",
        "Oker",
        "Parel",
        "Riet",
        "Rode",
        "Schemer",
        "Sering",
        "Steen",
        "Sterren",
        "Tin",
        "Varen",
        "Veen",
        "Vlier",
        "Water",
        "Witte",
        "Zand",
        "Zilver",
        "Zomer",
    ]
    suffixes = [
        "akker",
        "anker",
        "boog",
        "brug",
        "cirkel",
        "duin",
        "erf",
        "gaard",
        "haven",
        "hof",
        "kamer",
        "kom",
        "kring",
        "laan",
        "lint",
        "loods",
        "molen",
        "pad",
        "plein",
        "poort",
        "rand",
        "ring",
        "stroom",
        "tafel",
        "veld",
        "ven",
        "venster",
        "werf",
        "wiel",
        "woud",
        "zaal",
        "zijde",
        "zoom",
        "zolder",
    ]
    names = [a + b for a in prefixes for b in suffixes]
    rng.shuffle(names)
    # More names than work projects; non-work entities also name an ordinary object/event.
    tasks = [
        ("een vrijwilligersavond", "een rustige ingang en een pauze halverwege"),
        (
            "de verhuizing van het buurtrek",
            "de dozen eerst tellen en de route vrijhouden",
        ),
        (
            "een cursus repareren",
            "zes deelnemers en gereedschap dat beginners kunnen lenen",
        ),
        (
            "de opening van een kleine tentoonstelling",
            "onderschriften op leeshoogte en vervoer voor twee panelen",
        ),
        (
            "een repetitieweekend",
            "een aparte ruimte voor instrumenten en een vroege lunch",
        ),
        (
            "een sportmateriaalruil",
            "vooraf controleren wat heel is en een eindtijd voor ophalen",
        ),
        (
            "een kinderboekenmiddag",
            "een korte voorleesronde en plaats voor kinderwagens",
        ),
        (
            "een opruimdag voor de werkplaats",
            "afvalscheiding en iemand die de geleende spullen herkent",
        ),
        (
            "een buurtmaaltijd",
            "allergenen bij de gerechten en een rooster voor afwassen",
        ),
        (
            "een fietsonderhoudsdag",
            "banden controleren en een uitleentafel bij de ingang",
        ),
        (
            "een kleinschalige markt",
            "een regenplan en brede doorgangen tussen de kramen",
        ),
        (
            "een kooruitwisseling",
            "gastgezinnen tijdig informeren en een rustige verzamelplek",
        ),
        (
            "een cursus fotografie",
            "een leenstatief en toestemming voordat portretten gedeeld worden",
        ),
        (
            "een tuinworkshop",
            "water dichtbij en planten die deelnemers mee naar huis kunnen nemen",
        ),
        ("een filmavond", "een verduisterbare ruimte en ondertiteling"),
        (
            "een wandelroutepresentatie",
            "grote kaarten en een alternatief bij slecht weer",
        ),
        (
            "een tweedehandsbeurs",
            "een lijst met innamevoorwaarden en een vaste afrekentafel",
        ),
        ("een schaakmiddag", "een beginnershoek en leenborden"),
        ("een naaicursus", "een verlengde proefles en materiaal per deelnemer"),
        (
            "een buurtarchiefgesprek",
            "toestemming voor foto's en iemand die namen kan aanvullen",
        ),
    ]
    home = [
        "deurdranger",
        "leeslamp",
        "keukenlade",
        "tuinhek",
        "regenwaterbak",
        "gordijnrail",
        "fietsaanhanger",
        "boekenkast",
        "rookmelder",
        "trapleuning",
        "tuinstoel",
        "raamhor",
        "badkamerkraan",
        "opbergkrat",
        "dakgoot",
        "deurbel",
        "vloerkleed",
        "werktafel",
        "buitenlamp",
        "wasrek",
    ]
    hobby = [
        "linosoorten proberen",
        "een vogelwandeling",
        "een soeprecept",
        "een keramiekproef",
        "een leesclubboek",
        "een zaaironde",
        "een koorrepetitie",
        "een aquarelles",
        "een bordspelavond",
        "een fietstocht",
        "een sterrenkijkavond",
        "een puzzelruil",
        "een toneelbezoek",
        "een compostles",
        "een jamrecept",
        "een houtverbinding",
        "een naaipatroon",
        "een paddenstoelenexcursie",
        "een luistermiddag",
        "een kruidenproef",
    ]
    journeys = [
        "een dagwandeling",
        "een museumbezoek",
        "een kampeerweekend",
        "een treinuitstap",
        "een familielunch",
        "een ponttocht",
        "een weekend aan het water",
        "een concertreis",
        "een stadswandeling",
        "een natuurhuisbezoek",
    ]
    admin = [
        "de inschrijving voor een cursus",
        "de tijdelijke stalling van een fiets",
        "een reservering voor een buurtzaal",
        "de terugbetaling van een voorschot",
        "een afspraak voor onderhoud",
        "de verlenging van een lidmaatschap",
        "de borg van geleend materiaal",
        "een aanvraag voor een kleine activiteit",
        "de afmelding van een abonnement",
        "het terugbrengen van een huurvoorwerp",
    ]
    people = [
        "Fenne",
        "Joris",
        "Maud",
        "Timo",
        "Yara",
        "Niek",
        "Esra",
        "Daan",
        "Lotte",
        "Ivo",
        "Mira",
        "Sander",
        "Noor",
        "Abel",
        "Cato",
        "Rune",
        "Selma",
        "Finn",
        "Ilse",
        "Wout",
    ]
    events, subjects = [], []
    for day_index in range(SESSIONS // 2):
        day = date(2022, 1, 3) + timedelta(days=day_index)
        due = day + timedelta(days=rng.randint(8, 24))
        name = names[day_index % len(names)]
        person = people[day_index % len(people)]
        amount = rng.randrange(45, 490, 5)
        hour = rng.choice(["09:30", "10:00", "13:30", "14:00", "15:30"])
        kind = (
            "work",
            "home",
            "work",
            "hobby",
            "travel",
            "work",
            "admin",
            "hobby",
            "work",
            "home",
        )[day_index % 10]
        if kind == "work":
            topic, need = tasks[(day_index // 2) % len(tasks)]
            label = f"{name} — {topic}"
            message = f"Nieuwe opdracht bij de fictieve vereniging {name}: ik help met {topic} op {due.isoformat()}. {person} is mijn contact. Ze hebben € {amount} voor materiaal, niet voor catering. Belangrijk: {need}. Mijn eerste afspraak is om {hour}; daarna stuur ik de taakverdeling. Onthoud dit voor als ik terugkom op de voorbereiding."
        elif kind == "home":
            item = home[(day_index // 3) % len(home)]
            label = f"{item} via werkplaats {name}"
            message = f"Thuis gaat het om de {item}. Werkplaats {name} heeft op {due.isoformat()} om {hour} tijd om ernaar te kijken; {person} belt vooraf. De raming is € {amount}, maar ik wil eerst weten of repareren nog zinvol is. Mats regelt de toegang, ik beoordeel het voorstel. Wil je dit onthouden? We hebben nog geen vervanging besteld."
        elif kind == "hobby":
            item = hobby[(day_index // 3) % len(hobby)]
            label = f"{item} bij {name}"
            message = f"Ik ga op {due.isoformat()} naar {name} voor {item}, samen met {person}. Start {hour}. Ik neem mijn eigen basisbenodigdheden mee; wat ontbreekt kan ik daar lenen. Mijn budget voor extra materiaal is € {amount // 5}. Ik wil vooral kunnen uitproberen, niet meteen een hele set kopen. Bewaar dit voor de voorbereiding."
        elif kind == "travel":
            item = journeys[(day_index // 4) % len(journeys)]
            label = f"{item} naar {name}"
            message = f"Voor {item} naar het verzonnen {name} op {due.isoformat()} spreken we om {hour} af met {person}. We rekenen op € {amount} voor vervoer en toegang voor het gezin. Mats neemt de rugzak met lunch, ik neem de bevestiging mee. Bij slecht weer overleggen we de avond voordien; er is nog niets geannuleerd. Onthoud de afspraak."
        else:
            item = admin[(day_index // 3) % len(admin)]
            label = f"{item} bij {name}"
            message = f"Ik heb bij de fictieve organisatie {name} gevraagd naar {item}. {person} verwacht mijn bevestiging uiterlijk {due.isoformat()}. Het gaat om € {amount}; ik betaal pas nadat de voorwaarden bevestigd zijn. Ik heb een kopie van mijn aanvraag, maar nog geen akkoord. Wil je dit onthouden zodat ik een open aanvraag niet als afgerond beschouw?"
        # English work conversations bring new information, not repeated translations.
        if kind == "work" and day_index % 3 == 0:
            message = f"New assignment for the fictional association {name}: I am coordinating a small public workshop on {due.isoformat()}. {person} is the contact and the materials allowance is EUR {amount}, excluding refreshments. We meet at {hour}. They need a quiet arrival area and a clear handover for the volunteer who closes. Please remember this; the final room booking is still pending."
            label = f"{name} public workshop"
        intro = (
            "Ik ben Nora, een fictieve freelance projectcoördinator in Dauwdam, met Mats, Liv en Bo. "
            if day_index == 0
            else ""
        )
        subjects.append(
            {
                "label": label,
                "kind": kind,
                "name": name,
                "amount": amount // 5 if kind == "hobby" else amount,
                "person": person,
                "due": due.isoformat(),
                "introduced": day.isoformat(),
            }
        )
        events.append(
            {
                "id": f"session-{len(events) + 1:04}",
                "date": day.isoformat(),
                "subject": day_index,
                "message": f"Het is {day.isoformat()}. {intro}{message}",
            }
        )
        if day_index >= 28:
            old_index = day_index - 28
            old = subjects[old_index]
            variants = [
                f"Update over {old['label']}: het is doorgegaan. De werkelijke uitgave was € {old['amount'] - 5}; de eerdere raming was geen factuur. {old['person']} bevestigde dat er niets meer van mij nodig is. Onthoud de uitkomst.",
                f"Over {old['label']}: {old['person']} heeft de vervolgstap verschoven naar {(day + timedelta(days=9)).isoformat()}. Het eerdere tijdstip geldt niet meer; het bedrag blijft voorlopig gelijk. Kun je dit bijhouden?",
                f"Terugkoppeling over {old['label']}: we zijn gestopt voordat er kosten gemaakt werden. {old['person']} bevestigde de annulering. Er is geen bedrag betaald. Onthoud dat dit geen open afspraak meer is.",
                f"Bij {old['label']} is de praktische afhandeling klaar, maar ik wacht nog op € {old['amount'] // 2} terugbetaling van {old['person']}. Dat moet dus nog niet als ontvangen gelden. Wil je dat onthouden?",
            ]
            follow = variants[day_index % len(variants)]
            if day_index % 7 == 0:
                follow += " Wat was de oorspronkelijke afspraak ook alweer?"
        else:
            old_index = day_index
            follow = f"Nog iets over {label}: {person} heeft bevestigd dat een bericht de dag tevoren voldoende is. Ik hoef niet tussendoor te bellen. Wil je dat onthouden?"
        events.append(
            {
                "id": f"session-{len(events) + 1:04}",
                "date": day.isoformat(),
                "subject": old_index,
                "message": f"Het is {day.isoformat()}. {follow}",
            }
        )
    return events


def middle_heading(body: str) -> str | None:
    """Choose the fixed middle ATX heading outside fenced code.

    :param body: private or fictional Markdown, never logged
    :returns: heading text or None, never a result-selected substitute
    """
    headings, fence = [], None
    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            fence = None if fence == marker else marker if fence is None else fence
            continue
        if fence is None and (
            match := re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        ):
            headings.append(match[1])
    return headings[len(headings) // 2] if headings else None


def private_path(path: Path) -> Path:
    """Require text-bearing private results to remain under the approved root.

    :param path: requested private output
    :returns: resolved contained path
    """
    resolved = path.expanduser().resolve()
    if not resolved.is_relative_to(PRIVATE.resolve()):
        raise scale.PilotError(
            "Private output must stay under the approved private root"
        )
    return resolved


def main() -> None:
    """Select an isolated process role before importing product database modules."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "generate", "serve", "measure"))
    parser.add_argument(
        "--output", type=Path, default=scale.ROOT / "eval/dream/build/scale-bulk"
    )
    parser.add_argument("--private-output", type=Path, default=PRIVATE / "scale-156")
    parser.add_argument("--checkpoint", type=int, default=0)
    parser.add_argument("--date")
    parser.add_argument("--session")
    args = parser.parse_args()
    args.output = args.output.resolve()
    if not args.output.is_relative_to(scale.ROOT):
        parser.error("Fiction output must stay in the worktree")
    args.private_output = private_path(args.private_output)
    configure(
        BULK_DB
        if args.action != "measure"
        else BASE_DB
        if args.checkpoint == 0
        else MIX_DB
    )
    # Private imports and all diagnostics are captured before product modules load.
    if args.action == "measure":
        args.private_output.mkdir(parents=True, exist_ok=True)
        with (
            (args.private_output / f"process-{args.checkpoint}.log").open("a") as log,
            contextlib.redirect_stdout(log),
            contextlib.redirect_stderr(log),
        ):
            import dream_scale_bulk_measure as measure

            try:
                asyncio.run(measure.run(args))
            except Exception:
                traceback.print_exc(file=log)
                raise

    else:
        import dream_scale_bulk_runtime as runtime

        if args.action == "serve":
            if not args.date or not args.session:
                parser.error("serve needs --date and --session")
            runtime.serve(args)
        else:
            asyncio.run(runtime.run(args))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 — private text must never reach stdout
        print(
            f"Scale run stopped: {type(error).__name__}; inspect the role's local log",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
