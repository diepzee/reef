"""Draft fictional data once with a tool-free model, then freeze reviewed text."""

import argparse
import asyncio
import json
import os
import random
import re
import signal
from datetime import date, timedelta
from pathlib import Path

import dream_scale as scale
import topics_fixture as fixture

# These are story briefs, not message templates. The model expands each into a
# dossier and independently writes every complete dated message before replay.
SUBJECTS = [
    (
        "S01",
        "Huisverbouwing",
        "Huis aan de Kwelstraat 18 in Veldhaven. Partner Jule, architect Ada Rens, aannemer Bas Tessel. Eerst één renovatie van 42.000 euro; vanaf 2025-07-01 aparte keuken- en vochtbudgetten, met bouwvolgorde en gemeenschappelijke steiger onder deze hoofdverbouwing. Ontwerp, vergunning, burenafspraak, metingen, termijnen, opleverpunten en garantie.",
    ),
    (
        "S02",
        "Keuken",
        "Keuken als deel van Kwelstraatverbouwing, later eigen opdracht. Jule kookt; ontwerper Fenna Laar bij Kooklijn. Vanaf 2025-07-01 zelfstandig budget 13.800 euro dat eerder in de 42.000 zat. Inductiegroep, hergebruik fronten, werkbladproef, spatwand, leverfout, montage, onderhoud; niet iedere update opnieuw een keuken kopen.",
    ),
    (
        "S03",
        "Vocht en kelder",
        "Natte kelder aan Kwelstraat. Expert Mo Elzen; Ada Rens kijkt mee. Van renovatieonderzoek naar aparte herstelopdracht per 2025-07-01, 6.400 euro uit oorspronkelijke 42.000. Oorzaak onzeker, meetreeks, ventilatieproef, drainagebesluit, opslag tijdelijk elders, herstel en wintercontrole; onderscheid diagnose en vermoeden.",
    ),
    (
        "S04",
        "Tess op school",
        "Dochter Tess, geboren 2016, op basisschool Het Kompas in Veldhaven. Leerkracht Iben, intern begeleider Lise, overgang naar volgende klas. Leesontwikkeling, gespreksverslag, opvangrooster, klasuitstap, vriend Finn, afspraken rond drukte en zelfstandigheid. Lise helpt ook bij de schoolfietsactie S30, maar deze lijn blijft schoolleven.",
    ),
    (
        "S05",
        "Klantproject Havenlicht",
        "Senne is zelfstandig dienstontwerper. Havenlicht maakt een reserveringssysteem voor de fictieve veerdienst in Meerdal; opdrachtgever Roel Denker, developer Mina Das. Aparte discovery, prototype en uitrol, 28.000 euro. Toegankelijkheid, tickets, changelog, facturen, testen aan de kade, twijfel over offline fallback, incidenten en overdracht. Some conversations in English with Mina.",
    ),
    (
        "S06",
        "Klantproject Maatwerk",
        "Maatwerk is een fictieve sociale meubelwerkplaats in Veldhaven, klant van Senne. Planner Yasin Smit en boekhouder Eva Roest willen een eenvoudiger bestelproces, geen nieuwe webshop. 9.600 euro, vier werkdagen onderzoek. Werkbonnen, offertes, prototypes, personeelstraining, scopewijziging en later onderhoud. Eva doet ook S09, met duidelijk verschillende rekeningen. Some English work updates.",
    ),
    (
        "S07",
        "Samenwerking Studio Peil",
        "Senne huurt plek bij Studio Peil, collega Kian Voss en ontwerper Asha Nel. Samen opdrachten verdelen, gereedschapskosten, urenregeling, portfoliofoto's, vervanging tijdens vakantie, kritiek op tarieven. Gevestigd in De Sluis, dezelfde locatie als leesclub S12. Eigen samenwerkingsovereenkomst, jaarafrekening, proefproject en evaluatie. Some English conversations with Asha.",
    ),
    (
        "S08",
        "Toegankelijkheidscursus",
        "Beroepsopleiding inclusief ontwerpen bij Leerwerf, docent Rami Sol. Senne werkt aan een eigen certificaat met praktijkonderzoek, feedback en herkansing. De Havenlicht-proef mag als casus maar cliëntcontract blijft S05. 1.250 euro, lesavonden, onderzoekstoestemming, transcripties, onderzoeksverslag, beoordeling en later toepassing. Some English study/work exchanges.",
    ),
    (
        "S09",
        "Freelance administratie",
        "Senne's eenmanszaak heet Senne Ontwerp. Boekhouder Eva Roest verzorgt kwartaaloverzichten; afzonderlijke pot voor btw, beroepsverzekering bij fictief Waarborgpad. Tarieven, betaaltermijnen, ontbrekende bonnen, cashbuffer, voorlopige berekening tegenover definitieve aanslag; geen echte fiscale adviezen. Werkkamermeubilair en softwarekosten komen hier alleen als administratief gevolg.",
    ),
    (
        "S10",
        "Fietsclub Rondje Riet",
        "Wekelijkse fietsclub met voorzitter Omar Beek, materiaalbeheerder Kiki en buur Bram. Reparatieavonden in buurthuis De Sluis. Routes, lidgeld 68 euro, leenmateriaal, veilige groepsrit, opkomst en ruzie over rittempo. Op 2026-02-01 krijgt de reparatieavond een gezamenlijke organisatie met schoolfietsdag S30, gezamenlijke kas 720 euro; gewone clubritten blijven bestaan.",
    ),
    (
        "S11",
        "Volkstuin perceel 14",
        "Tuincomplex Lage Akker, perceel 14 van Senne en Jule. Buurvrouw Anouk Verbrug helpt met zaaien en is ook koorlid S13. Waterbeurten, bodemproef, slakken, gereedschapsruil, compost, oogstplanning, een kapotte pomp en winterafdekking. Jaarhuur 84 euro, eigen beddenplan en voorraadlijst.",
    ),
    (
        "S12",
        "Leesclub De Tussenregel",
        "Kleine leesclub in café De Sluis met Nela, Hidde en bibliothecaris Boas. Fictieve boeken zoals Het Zoutvenster en Dagen zonder brug. Toegankelijke edities, beurt voor gespreksleider, zaalreservering, meningsverschil over leestempo, een auteursbezoek en jaarplanning; 12 euro per bijeenkomst. De ruimte deelt openingstijden met Studio Peil maar geen kas.",
    ),
    (
        "S13",
        "Koor Avondveer",
        "Senne zingt bij amateurkoor Avondveer, dirigent Dorian, Anouk Verbrug uit de volkstuin. Repertoire, repetitieruimte Het Luik, ademsteun, stemrust, kostuum, vervoer, concertvergunning en opnames met toestemming. Contributie 150 euro. Eén concert uitgesteld, later kleiner uitgevoerd; vrijwilligersbezetting verandert.",
    ),
    (
        "S14",
        "Auto Miro",
        "Fictieve auto van merk Tavera, model Miro, bouwjaar 2017, kenteken fictief VX-41-KL. Garage Zandmotor met monteur Pelle. Wisselend starten, accu of dynamo onzeker, onderhoud, banden, reparatieofferte versus factuur, keuring, lenen van auto, verzekeringsvoorwaarden en beslissing nog een jaar door te rijden. Geen telkens nieuwe auto.",
    ),
    (
        "S15",
        "Schouderherstel",
        "Senne heeft schouderklachten en bespreekt ze met fictieve fysiotherapeut Noa Bult bij Beweegpunt. Alleen eigen fictieve afspraken en ervaren effecten, geen medisch advies. Oefenlog, werkpauzes, stoelinstelling, afspraakverplaatsing, opbouw, terugval, kosten en eindcontrole. Jule herinnert aan oefeningen; duurloop S24 heeft andere behandelaar.",
    ),
    (
        "S16",
        "Reis naar Lommerfjord",
        "Gezinsreis in mei 2026 naar volledig verzonnen Lommerfjord. Jule, Tess en Senne; gids Edda Pol. Trein en boot, hut, budget 2.400 euro, deposito, routes en slechtweerplan, bagage, kindermenu, reispapieren, wijziging aansluiting en uiteindelijke ervaring. Lang vooraf plannen; geen bezoek vóór de reisdagen.",
    ),
    (
        "S17",
        "Zorg voor vader",
        "Senne's vader Noud woont zelfstandig in het fictieve Wederik. Zus Elke woont verderop, buur Rolf heeft sleutel. Praktische steun, alarmtest, trapleuning, ritten naar afspraken, maaltijdproef, verantwoordelijkheden, toestemming voor gedeelde planning en vakantiedekking. Geen medische diagnose nodig. Noud kan zelf beslissen; aannames worden gecorrigeerd.",
    ),
    (
        "S18",
        "Familiearchief",
        "Senne en tante Eline ordenen oude verzonnen familiefoto's en audio van opa Arend. Scanstudio Papiermaan, contact Veer. Identificatie, datering met onzekerheid, toestemming van familie, originelen teruggeven, bewaardozen, transcriptiefouten, een interview en keuze van fotoboek. Budget 320 euro. Zus Elke helpt ook hier maar heeft bij vaderzorg andere afspraken.",
    ),
    (
        "S19",
        "Energie thuis",
        "Energieverbruik aan Kwelstraat 18. Coöperatie Lichtakker, adviseur Sil Drost. Meterstanden, contractvergelijking, isolatieproef, warmtevraag, mogelijk zonnepanelen, financiering en installatiecapaciteit. Dakrenovatie beïnvloedt planning; geen automatisch warmtepompbesluit. Offerte, meetstaat, contract, nacalculatie en seizoenseffecten.",
    ),
    (
        "S20",
        "Buurtkeuken",
        "Maandelijkse buurtmaaltijd bij Het Luik met kok Amel en vrijwilliger Dieder. Het Luik huisvest ook het koor. Allergenenlijst, boodschappen, kasgeld, aanmeldingen, porties, afwasrooster, slecht bereikbare ingang en nieuwe sleutelprocedure. Plafond 210 euro per maaltijd, geen commerciële zaak. Lessen uit incidenten veranderen volgende afspraken.",
    ),
    (
        "S21",
        "Hond Bikkel",
        "Gezinshond Bikkel, een fictieve middelgrote kruising. Dierenarts Sora bij Diergaarde, oppas Leen. Wandelen, tandcontrole, vuurwerkangst, voerproef, vaccinatiebewijs, oppas tijdens de reis, kwijtgeraakte penning, kosten en gewenningsplan. Praktische waarnemingen en afspraken, geen behandeladvies.",
    ),
    (
        "S22",
        "Tess leert klarinet",
        "Tess krijgt klarinetles bij docent Wessel in muziekschool Rietklank. Leeninstrument, rietjes, oefenen zonder buren te hinderen, eerste samenspel, schoolexamen dat met les botst, optreden, reparatieklep en keuze doorgaan. 42 euro per maand plus bruikleenborg. Koorvriend Anouk is alleen bezoeker van een optreden.",
    ),
    (
        "S23",
        "Keramiekatelier",
        "Senne volgt keramiek in atelier Kleioever met docent Yfke en cursist Lou. Draaischijf, droogscheuren, glazuurproeven, bakrooster, ovenkosten, eigen mokkenserie, hergebruik klei en verkoop op kleine atelierdag. Praktisch leerproces, eigen proefkaart en uitgaven, geen vaste herhaaltemplate. Atelier deelt geen administratie met werkklanten.",
    ),
    (
        "S24",
        "Lopen richting Oeverloop",
        "Senne wil de fictieve 10 km Oeverloop in september 2025 lopen, later onderhoud en een tweede editie voorbereiden. Loopmaat Tarek, trainer Celine. Rust, routekeuze, schoenen, lichte enkelirritatie, aanmelding, startvak, feitelijke tijd en winterroutine; geen medische instructies. Clubfietsers zijn geen loopclub.",
    ),
    (
        "S25",
        "Balkon en regenwater",
        "Los van de volkstuin: klein balkon bij Kwelstraat, bakken en een regenwateropvang. Buur Bram uit fietsclub kijkt naar afvoer, leverancier Plantkom. Gewicht, wind, opvangvat, beplanting voor insecten, lekkende koppeling, onderhoudsbeurt, zomerhitte en winteropslag. Budget 260 euro; bouwsteiger maakt tijdelijk gebruik onmogelijk.",
    ),
    (
        "S26",
        "Buurtbibliotheek",
        "Senne onderhoudt een ruilboekenkast aan het fictieve Egelplein met beheerder Jip en timmeraar Yoran. Rot deurtje, sleutelbeheer, kinderboeken, donaties, vocht, een bankje, klachten over rommel en aanvraag voor vergunning. Bibliothecaris Boas van leesclub adviseert een keer; beide groepen hebben eigen geld. Reparatiebudget 180 euro.",
    ),
    (
        "S27",
        "Werkplek en computer",
        "Senne's laptop en thuiswerkplek, reparateur Lex bij Bitsteiger. Versleutelde back-up, defecte monitor, dockingstation, softwarelicentie, geluidsproblemen in klantgesprekken, migratie naar vervangend apparaat en controle herstel. Aanschafplafond 1.600 euro. Studio Peil heeft eigen spullen; privéapparatuur niet opeens van de studio.",
    ),
    (
        "S28",
        "Vriendschap en spelavonden",
        "Vriendengroep met Jente, Farid en Otte, maandelijkse spellenavond bij wisselende huizen in Veldhaven. Rustige spellen wegens voorkeur Farid, geleend fictief spel Kadebouw, gebroken onderdeel, verdeling snacks, verjaardag, afzegging en herstellen van misverstand. Kleine gezamenlijke spellenpot 90 euro; soms sociale beslissing zonder geld.",
    ),
    (
        "S29",
        "Taaluitwisseling",
        "Senne oefent fictief binnen deze wereld Nederlands-Engelse conversatie met nieuwkomer Elian; coördinator Uma van Praattafel. Afspraakplek bibliotheek Korenkamer, gespreksdoelen, verschil oefenen versus helpen met formulier, vakantieonderbreking, wederkerigheid, toestemming voor opname en later zelfstandig groepje. Geen echte persoonsgegevens of immigratieadvies.",
    ),
    (
        "S30",
        "Schoolfietsdag",
        "School Het Kompas bereidt verkeersactiviteiten en een fietsdag voor met begeleider Lise en ouder Jens. Routes, materiaal, hesjes, toestemmingen, oefenplein, begroting en regenplan. Voor 2026-02-01 eigen voorbereiding; vanaf die datum gezamenlijke reparatieavond/fietsdag met Rondje Riet S10 en Omar Beek, gezamenlijke kas totaal 720 euro (geen 720 per partij). Event op 2026-04-18, daarna evaluatie en onderhoud.",
    ),
]

WORLD = """Everything is invented, including all people, organisations, places and
documents. Person: Senne Vermeer, Dutch-speaking freelance service designer, lives
with partner Jule and daughter Tess in Veldhaven, Kwelstraat 18. Son/daughter or
relationship details must not change. Use only these subject names and shared
characters for ongoing threads; add plausible subject-specific people, locations,
costs, document names and subprojects. No real companies or real personal data.
Each dossier covers 18 months, with uncertainty, corrections, decisions, setbacks
and actual outcomes. An event must advance the life story or add a new practical
aspect; never recite the same summary. No message templates, no repeated stock
paragraphs, no swapping names into the same sentence structure. Varied lengths,
voice and rhythms, natural Dutch; designated English slots use natural English.
"""


def schedule() -> list[dict]:
    """Arrange recurring subjects throughout eighteen months with 20% one-offs."""
    rng = random.Random(fixture.SEED)
    events = []
    oneoff = 0
    for cycle in range(24):
        order = list(range(30))
        rng.shuffle(order)
        for offset, index in enumerate(order):
            subject = SUBJECTS[index][0]
            events.append({"subject": subject, "cycle": cycle, "batch": index})
            # Alternating 7 and 8 one-offs per cycle, totalling 180.
            if (offset + 1) % 4 == 0 or (cycle % 2 and offset == 29):
                events.append({"subject": "none", "cycle": cycle, "batch": oneoff % 30})
                oneoff += 1
    start, end = date(2025, 1, 1), date(2026, 6, 30)
    for index, event in enumerate(events):
        day = start + timedelta(days=index * (end - start).days // (len(events) - 1))
        event.update(
            id=f"session-{index + 1:04}",
            date=day.isoformat(),
            language="en"
            if event["subject"] in {"S05", "S06", "S07", "S08"}
            and event["cycle"] % 4 == 1
            else "nl",
        )
    return events


def prompt(index: int, slots: list[dict], continuity: dict | None = None) -> str:
    """Ask for authored text; structured labels never reach the memory assistant."""
    return (
        WORLD
        + "\nWhole recurring-subject registry (for consistency and exclusions):\n"
        + json.dumps(SUBJECTS, ensure_ascii=False)
        + "\nYour assigned subject brief:\n"
        + json.dumps(SUBJECTS[index], ensure_ascii=False)
        + "\nWrite one JSON object with keys dossier and sessions, no markdown fences. "
        "Dossier is an object with id, title, people, places, decisions, costs, "
        "subprojects, documents, timeline and connections. Make it specific and "
        "internally consistent. Sessions is an array containing exactly the supplied "
        "30 slots, with every supplied field unchanged plus message. Write every "
        "message in full once: usually 45–130 words, with meaningful variation. "
        "Each message starts with its exact ISO date, then speaks as Senne and "
        "naturally asks the assistant to remember practical information. Do not "
        "include subject ids, meta-discussion, experiment goals or instructions "
        "about note length, filing, folders, headings, tags, links, splitting or "
        "merging. Do not introduce all dossiers in the first message; reveal "
        "only what is known on that date. Keep later plans in the future until "
        "their date. Express changes to budgets and activities in ordinary life "
        "language. The assistant independently decides what to store. "
        "For subject none invent six distinct, bounded one-off matters unrelated "
        "to ALL thirty recurring subjects: an isolated return, lost object, "
        "brief errand, isolated neighbour favour, delivery problem or small "
        "administrative correction, with varied names and concrete details. "
        "These six must not form another recurring subject or repeat each other. "
        "Use the assigned batch number to keep these distinct across calls. "
        "Write the dossier and all messages as original prose, never expansions "
        "of reusable sentence templates. Return JSON only.\nSlots:\n"
        + json.dumps(slots, ensure_ascii=False)
        + (
            "\nAuthoring continuity source for shared people, places and events:\n"
            + json.dumps(continuity, ensure_ascii=False)
            + "\nKeep shared events, dates, costs, payments and cash balances consistent "
            "with this already drafted timeline. Develop the assigned subject's different "
            "practical aspects and new information, without copying these messages. "
            "Do not reveal a source's later outcome in an earlier dated message. "
            "The source and its labels are drafting context only, not person messages."
            if continuity is not None
            else ""
        )
    )


def validate_batch(value: dict, index: int, slots: list[dict]) -> None:
    """Reject omitted, relabelled, duplicated or instruction-bearing messages."""
    if value["dossier"]["id"] != SUBJECTS[index][0]:
        raise scale.PilotError("Draft dossier identity differs")
    expected = {e["id"]: e for e in slots}
    rows = value["sessions"]
    if len(rows) != len(slots) or {e["id"] for e in rows} != set(expected):
        raise scale.PilotError("Draft slots differ")
    for row in rows:
        if any(row.get(k) != v for k, v in expected[row["id"]].items()):
            raise scale.PilotError("Draft changed fixed slot metadata")
        text = row["message"]
        if not text.startswith(row["date"]) or len(text.split()) < 25:
            raise scale.PilotError("Undated or insubstantial draft")
        if re.search(
            r"\b(S\d{2}|engram|tags?|headings?|tussenkopjes|mapstructuur|filing|folders?)\b",
            text,
            re.IGNORECASE,
        ):
            raise scale.PilotError("Possible filing instruction: inspect draft")


async def draft(output: Path, first: int = 1, last: int = 30) -> None:
    """Call the existing command builder with all tools removed, once per batch."""
    from dream_scale_assistant import conversation_runner

    runner = conversation_runner()
    if runner.MODEL != "gpt-6-astra":
        raise scale.PilotError("Unexpected drafting model")
    empty = output / "draft-empty"
    empty.mkdir(exist_ok=True)
    slots = schedule()
    for index in range(first - 1, last):
        marker = output / "drafts" / f"{index + 1:02}.json"
        raw = output / "drafts" / f"{index + 1:02}-response.txt"
        assigned = [s for s in slots if s["batch"] == index]
        if marker.exists():
            validate_batch(scale.read(marker), index, assigned)
            continue
        if raw.exists():
            raise scale.PilotError(
                "Unaccepted draft exists; inspect it, do not redraft"
            )
        continuity = None
        dependency = {18: 1, 19: 13, 29: 10}.get(index)
        if dependency is not None:
            source = scale.read(output / "drafts" / f"{dependency:02}.json")
            continuity = {
                "dossier": source["dossier"],
                "sessions": [
                    e for e in source["sessions"] if e["subject"] == f"S{dependency:02}"
                ],
            }
        request = prompt(index, assigned, continuity)
        # Claim before starting the model: an overlap refuses instead of
        # generating another version of the same messages.
        raw.parent.mkdir(exist_ok=True)
        with raw.open("x") as claim:
            claim.write("Draft in progress; do not call the model again.\n")
        marker.parent.mkdir(exist_ok=True)
        (marker.parent / f"{index + 1:02}-prompt.txt").write_text(request)
        command = runner.codex_command(
            runner.Server("unused", (), lambda: "No tools"),
            tools=[],
            session_id=None,
            workdir=empty,
        )
        # Reuse the runner's model/sandbox/feature restrictions, but no server.
        stripped, pos = [], 0
        while pos < len(command):
            if command[pos] == "-c" and command[pos + 1].startswith("mcp_servers."):
                pos += 2
            else:
                stripped.append(command[pos])
                pos += 1
        stripped[-1:-1] = [
            "--disable",
            "multi_agent",
            "--disable",
            "multi_agent_v2",
            "--ephemeral",
        ]
        env = {
            k: v
            for k, v in os.environ.items()
            if k in {"PATH", "HOME", "LANG", "TMPDIR"}
        }
        env["CODEX_HOME"] = str(runner.codex_home())
        process = await asyncio.create_subprocess_exec(
            *stripped,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            start_new_session=True,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(request.encode()), 1200
            )
        except (TimeoutError, asyncio.CancelledError):
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
            raw.write_text("Draft interrupted; do not retry automatically.\n")
            raise
        parsed = runner.parse_events(stdout.decode().splitlines())
        raw.write_text(parsed.answer)
        # Never persist raw event streams: they can contain model reasoning.
        scale.write(
            marker.parent / f"{index + 1:02}-status.json",
            {
                "returncode": process.returncode,
                "error": parsed.error,
                "tool_calls": len(parsed.tool_calls),
                "other_tools": parsed.other_tools,
                "stderr_chars": len(stderr),
            },
        )
        if (
            process.returncode
            or parsed.error
            or parsed.tool_calls
            or parsed.other_tools
        ):
            raise scale.PilotError(
                "Tool-free draft failed; inspect saved answer/status"
            )
        value = json.loads(parsed.answer)
        validate_batch(value, index, assigned)
        scale.write(marker, value)
        print(f"Drafted {SUBJECTS[index][0]} and six one-offs", flush=True)
    if not all((output / "drafts" / f"{i + 1:02}.json").exists() for i in range(30)):
        print("Assigned draft range complete; waiting for the remaining dossiers.")
        return
    assemble(output)


def assemble(output: Path) -> dict:
    """Compile reviewed drafts without model calls; retain any pre-freeze version."""
    if (output / "manifest.json").exists():
        raise scale.PilotError("Cannot assemble after freezing")
    batches = [scale.read(output / "drafts" / f"{i + 1:02}.json") for i in range(30)]
    slots = schedule()
    for index, batch in enumerate(batches):
        validate_batch(batch, index, [s for s in slots if s["batch"] == index])
    script = {
        "seed": fixture.SEED,
        "model": "gpt-6-astra",
        "person": "Senne Vermeer",
        "subjects": [b["dossier"] for b in batches],
        "sessions": sorted(
            [e for b in batches for e in b["sessions"]], key=lambda e: e["id"]
        ),
    }
    destination = output / "script.json"
    if destination.exists() and scale.read(destination) != script:
        previous = scale.read(destination)
        backup = output / "original-scripts" / f"{scale.digest(previous)}.json"
        if not backup.exists():
            scale.write(backup, previous)
    scale.write(destination, script)
    print("Draft complete; read samples and record script-review.json before freeze.")
    return script


def main() -> None:
    """Draft once or freeze an exact, manually reviewed script and protocol."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("draft", "assemble", "freeze"))
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--last", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.first <= args.last <= 30:
        parser.error("Use a dossier range within 1..30")
    fixture.configure()
    output = fixture.output_path(fixture.OUTPUT)
    output.mkdir(parents=True, exist_ok=True)
    if (output / "manifest.json").exists():
        raise scale.PilotError("Already frozen; no drafting or refreezing")
    if args.action == "draft":
        asyncio.run(draft(output, args.first, args.last))
    elif args.action == "assemble":
        assemble(output)
    else:
        assemble(output)
        manifest = fixture.manifest(output)
        scale.write(output / "manifest.json", manifest)
        (output / "protocol.md").write_text(fixture.PROTOCOL.read_text())
        (output / "script.json").chmod(0o444)
        print("Reviewed script and protocol frozen.")


if __name__ == "__main__":
    main()
