# Search

**Status:** live. Words since before November; meaning and the reranker
since 19 November 2026; `rrf_k` 10 and typed codes first since
2 December 2026.

## What it does for a person

A person asks their assistant something. The assistant calls `recall`
(or `brief`, or the connector's `search`). Reef returns the engrams and
files that answer it best, each with a passage: the part that fits the
question. It finds a note when the wording differs from the question, in
English or Dutch, and it finds text inside stored files.

## How it works

One function serves every caller: `search.search_engrams`
(`src/reef/search.py`). It runs these steps.

1. **Read the person's choices.** `memory_settings.for_search` reads the
   person's Memory settings (see below) once per search.
2. **Embed the question**, if search by meaning is on and the question has
   no quoted phrase or `-exclusion`: `embedding.embed_question`. It waits
   at most `REEF_EMBEDDING_SECONDS` (2 s); on failure, search uses words
   only.
3. **Words.** Postgres full-text search over a stored `search_vector`
   column, parsed under the English and the Dutch configuration and ORed
   (`_QUERY_SQL`, `_hits_sql`). Any word may match; engrams that hold every
   word come first. Files match on name and description, and with reading
   on, on any of their pages.
   Tags count as words of the title. A typed `#tag` keeps only what has
   exactly that tag, and then words alone decide the order. Every tag is
   cleaned in one place, `tags.clean_tags`, when stored and when typed.
4. **Meaning.** `_closest` compares the question's vector with the stored
   vectors of every engram piece: one piece for the whole engram and one
   per level 2 or 3 heading, each embedded with title, description and
   heading path in front (`sections.split`). An engram counts for its
   closest piece. With reading on, files are ranked by their closest chunk.
5. **Merge.** `fuse` merges the two rankings by reciprocal rank fusion. A
   row scores `1 / (k + place)` for its place in each ranking. The meaning
   place counts `REEF_SEARCH_SEMANTIC_WEIGHT` (2) times. Two exceptions:
   - In a question of at most `REEF_SEARCH_SURE_WORDS` (3) words, an engram
     that holds every word and is missing from the meaning ranking counts
     there at its word place.
   - **Typed codes first:** a word hit that holds a code typed in the
     question counts in the meaning ranking at its word place or its real
     place, whichever is better. Which words are codes is decided by
     `codes.is_code` (ticket, policy or customer numbers, number plates,
     e-mail addresses; not years, dates or numbers with short units).
6. **Files beside engrams.** With reading on, `spread` lets every block of
   five results hold at most `REEF_SEARCH_FILES_IN_FIVE` (3) files while
   engrams remain. It runs after the merge, after the reranker and after
   replacements.
7. **Rerank.** If there is a reranker and the memory searched holds at
   least `REEF_RERANK_MIN_ENGRAMS` (1,000) engrams, the first
   `REEF_RERANK_CANDIDATES` (15) are read again next to the question and
   reordered (`rerank.rerank`, `reorder`).
8. **Lift** (off by default): priming, spreading and the reader's own
   activation. See [priming-spreading.md](priming-spreading.md).
9. **Replaced engrams step back.** `_replacement_order` moves an engram
   that another engram replaces behind current ones, and inserts the
   replacing engram at its place. A replaced engram that holds a typed code
   does not step back. See [links.md](links.md).
10. **Passages.** For `recall`, each engram gets its closest piece, or its
    word snippet widened to the paragraph (`_widen`, `_by_words`), cut to
    `PASSAGE_CHARS` (1,500). A file's passage is cut around the words
    Postgres marks in its closest chunk (`_file_passage`).
    When parts are enabled, engrams over 6,000 body characters retain their
    passage format and gain a versioned part ref;
    see [parts](#reading-parts-of-long-engrams).
11. **Log** the search in the person's search log (see
    [usage-and-logs.md](usage-and-logs.md)).

**No database connection waits on a model.** The question is embedded
first; then one short transaction reads; then the reranker runs; then a
second short transaction reads the results.

**Never fails because of a model.** Without the embedding service or the
reranker, or when either is slow or down, search answers in the order it
had without them. After `REST_AFTER_FAILURES` (3) failures in a row,
searches leave that service alone for `REST_SECONDS` (60 s).

### Artifacts

Artifacts never enter this ranking. `recall` and `search` ask for them
separately and put at most three after the ordinary results. See
[artifacts.md](artifacts.md).

### Data

| Table | Holds |
|---|---|
| `engrams` | Body, title, description, generated `search_vector` (English and Dutch) |
| `engram_embeddings` | One vector per piece and model, with a digest of the text embedded |
| `embedding_spend` | Pieces embedded per person per day, for the daily cap |
| `attachments`, `file_pages`, `file_embeddings` | Files, their pages and chunk vectors (see [files.md](files.md)) |

### Jobs

The worker embeds engrams (`embed_page` job, `embedding.embed_engram`)
`REEF_EMBEDDING_DELAY_SECONDS` (120 s) after a save, so five quick edits
embed once. Each piece stores a hash of the exact text embedded; an
unchanged piece is not sent again. `backfill_embeddings` fills in engrams
that lack vectors.

### Services

Both run on Railway's private network, on Reef's own machines (runbook,
"The worker"):

| Service | Model | Runtime |
|---|---|---|
| `reef-embed` | EmbeddingGemma 300m | Ollama |
| `reef-rerank` | BAAI bge-reranker-v2-m3, 8-bit | llama.cpp; sleeps when idle |

## Switches and limits

### Reading parts of long engrams

`REEF_SEARCH_PARTS` is a server-only switch, **off by default**. Off preserves
main-branch recall/open behavior, including whole-open hints and unrecognized
part fragments. The protocol, tool descriptions and open schema also retain
the main surface; the outline argument is registered only when parts are on.
Restart the server after changing the switch. On, partial passages from
engrams above 6,000 body characters add only
`heading_path` and a part-opening `read_more`. There are no matching-part
suggestions or separate body digests on recall hits. Headings are capped at
80 characters; a title repeated by H1 is omitted.
Recall retains its title, heading, gap marker and piece boundary. When a
short merged section matches beyond the first passage, its match selects a
window inside that piece. Lexical passages carry their widening coordinates;
no short-tail search guesses their source. An unlocatable passage, or a
legacy engram whose path does not end in `.md`, retains its plain ref.
Short engrams retain their existing payloads. No SQL statement or embedding
call is added: the parser uses the full authorized bodies already read.

The ref format is `<space>/<path>.md#part=1:<digest>:12000-17000`. The digest
is the first 16 hexadecimal characters of SHA-256 of the exact UTF-8 body,
including whitespace. Each endpoint is an absolute Unicode character offset;
the end is exclusive. Offsets allow a 30,000-character
paragraph, table or fence to remain one block without forcing a huge read.
The fragment is reserved for parts and cannot occur in a normalized engram
path. Files retain `#page=N`. Assistants copy refs; they do not count characters.

`parts.py` uses the repository's CommonMark parser with tables for heading and
table context, never for addressing. A parser upgrade cannot change the text
an existing ref names. Parsing runs in a thread, once per engram per open call,
after computing its digest. Only block tokens are parsed, never inline
content. A stale digest parses at most a 16,384-character source prefix for
the capped outline, with truncation explicit. At most eight part refs are
accepted per call.
Search pieces carry their own source start through merging and splitting;
synthetic heading labels and repeated tails cannot redirect a semantic hit.

The fixed body budget is **6,000 characters**: at most 5,000 core characters
and at most 500 context characters on either side. This gives roughly four
recall passages of reading space and caps a pathological block. The budget
was chosen before measuring questions and remains unchanged. The core can
snap back to a nearby line; the returned context start snaps forward to a
line within the context allowance, or to the core start if no such line fits.
Detached table fragments carry a separate `table_header` of at most 500
characters, paid from the before-context allowance. `body` always remains
literal source. Headers are not attached to unrelated prose after a table.
The normal payload includes no outline. Request `outline=true` for at most
32 entries and 4,096 JSON characters, with labels capped at 80 characters.
Dense trees fall back to `##` headings, then truncate in source order;
`outline_truncated` makes omissions explicit. Every entry includes a ready
part ref within the budget; retain `as_of` when following historical refs.
Neither an outline nor a heading path is evidence text.
Following `read_before` or `read_after` covers adjacent cores without gaps
or repeated core text. A plain ref still returns exactly the original payload.

Each valid current part records a read weight of core characters divided by
body characters, using the existing real-valued usage column. A complete walk
therefore totals one read, including when refs share a per-call source cache.
Invalid/stale refs record no read. Historical reads retain their existing
no-usage behavior. Part reads do not query links that their payload omits.

Any body digest mismatch returns `engram_changed` and the selected current
outline, even when the requested paragraph itself is unchanged, moved or
duplicated. No diff or nearest-match guessing is used. With `as_of`, the
selected body and outline are historical. The digest versions the text;
the regular numeric `version` is supplied only by whole current reads.
Parts are positional windows and can start or end mid-sentence. Missing text
does not establish a missing fact: follow a read-on ref or read the whole
engram before concluding absence. Use the plain ref for comparisons, lists,
all/every questions, before `write`, and when a second part would be needed.
`correct` only needs exact old source text, not synthetic repeated context.

| Variable | Default | What it does |
|---|---|---|
| `REEF_EMBEDDING_URL` | empty | The embedding service. Empty: words only, nothing embedded |
| `REEF_EMBEDDING_MODEL` | `embeddinggemma:300m` | Stored with each vector; a change re-embeds everything |
| `REEF_EMBEDDING_DAILY_CAP` | 2,000 | Pieces embedded per person per day |
| `REEF_EMBEDDING_PIECE_MIN_CHARS` / `_MAX_CHARS` | 200 / 2,000 | Section joined / cut. Measured |
| `REEF_EMBEDDING_ENGRAM_CHARS` | 8,000 | How much the whole-engram piece holds |
| `REEF_SEARCH_RRF_K` | 10 | The merge constant. Measured |
| `REEF_SEARCH_SEMANTIC_WEIGHT` | 2 | Weight of the meaning place. Measured |
| `REEF_SEARCH_FUSION_DEPTH` | 50 | How many of each ranking take part in the merge |
| `REEF_SEARCH_SURE_WORDS` | 3 | Longest question in which "holds every word" keeps its place. Measured |
| `REEF_SEARCH_CODES_FIRST` | on | Default for typed codes first |
| `REEF_SEARCH_FILES_IN_FIVE` | 3 | Most files per five results, with reading on |
| `REEF_SEARCH_MAX_RESULTS` | 50 | Most results one search returns |
| `REEF_RERANK_URL` | empty | The reranker. Empty: none |
| `REEF_RERANK_ENABLED` | on | Off switch that keeps the address |
| `REEF_RERANK_MIN_ENGRAMS` | 1,000 | Rerank only a memory at least this large. A judgement, not a measurement |
| `REEF_RERANK_CANDIDATES` / `_PASSAGES` | 15 / 2 | How many results, and pieces of each, are read again |

**Production overrides** (runbook): `REEF_RERANK_PASSAGES=1`,
`REEF_RERANK_PASSAGE_CHARS=1000`, `REEF_RERANK_SECONDS=5`. Two passages of
2,000 characters took 32 seconds on Railway without a graphics chip.

### Memory settings per account (RUG-103, 1 December 2026)

Each person can open **Memory** in the web app's account menu and switch
six things for their own searches: priming, spreading, search by meaning,
reranking, searching inside files, and typed codes first
(`memory_settings.NAMES`). The choices are nullable columns on `persons`
(`search_<name>`); null inherits the deployment default. Reading and
reranking stay bounded by the deployment: a person cannot switch on what
the deployment lacks. Measurement scripts refuse an account with saved
choices (`require_defaults`), so a baseline is never skewed.

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 15 Nov 2026 | Embedding and reranking run on Reef's own machines | Wouter | A hosted API would send engram text to another company |
| 17 Nov 2026 | No index on the search columns | Wouter, on measurement | Under row security Postgres cannot use a text index: `@@` is not leakproof |
| 18 Nov 2026 | Search by meaning ships only if it beats words by 10 points on the benchmark | Wouter | Numbers decide |
| 18 Nov 2026 | EmbeddingGemma 300m | Wouter, on measurement | At least as good as Qwen3-Embedding-0.6B at half the size |
| 19 Nov 2026 | Rerank only memories of 1,000+ engrams | Wouter | Over 32 real engrams the reranker added nothing; over 18,000 benchmark engrams it added ten points |
| 24 Nov 2026 | At most three files in every five results | Wouter | With reading on, files crowded engrams out (RUG-77) |
| 1 Dec 2026 | `rrf_k` stays 60 | Wouter | A lower `k` let a typed identifier fall behind |
| 2 Dec 2026 | `rrf_k` 20, then 10, with typed codes first on by default | Wouter, on measurement | The code family showed no cost; `k` 10 finds 23 of 26 cross-language questions against 10 at 60 |
| 2 Dec 2026 | A typed code keeps a replaced engram from stepping back | Wouter | Someone who types the old contract's number wants the old contract |

## Measurements

| What | Set | Result | Bar |
|---|---|---|---|
| Words alone / + meaning / + reranker (2 passages) | LongMemEval-S, 470 questions, 19 Nov | 37.5% / 46.8% / 56.8% in the first five | Meaning +10 points: met |
| Reranker as run in production (1 passage of 1,000 chars) | Benchmark, 19 Nov | 51.5% against 46.8% | |
| Words alone / + meaning | Private set, locally, 19 Nov | 80% / 100% | |
| Semantic weight 1 / 2 / 3 | Benchmark / private | 47.0 / 46.8 / 46.0% and 92.5 / 100 / 100% | Chose 2 |
| Production, reading on, 25 Nov | Private set | 37 of 40 engram questions, 18 of 20 file questions | 38 of 40 (accepted at 37) |
| `rrf_k` 60 / 20 / 10 / 5 | Eval world, 284 questions, 1 Dec | 244 / 253 / 261 / 259 in the first five; cross-language 10 / 16 / 23 / 23 of 26 | |
| `rrf_k` 20 / 10 / 5 with the code family | Eval world, 305 questions, 2 Dec | 274 / 282 / 280; codes 18 of 21 first at every `k` | No loss on codes |

Reports: [`docs/eval/2026-11-18-keyword-search.md`](../eval/2026-11-18-keyword-search.md),
[`2026-12-01-fusion-eval-world.md`](../eval/2026-12-01-fusion-eval-world.md),
[`2026-12-02-typed-codes.md`](../eval/2026-12-02-typed-codes.md),
`scripts/eval/README.md` ("Results").

## Known limits and open work

- **Recall says when text is missing (RUG-149).** Each engram result includes
  `engram_chars`, the full body length in characters, and `passage_is_partial`.
  The flag is explicitly false when the whole body is present (ignoring
  whitespace presentation). When true, `read_more` supplies the existing
  `open` call with that result's own ref. The protocol asks assistants to
  open relevant partial results before saying a detail is missing or giving
  a complete list/comparison the passage does not establish. Recall still
  returns one passage of at most 1,500 characters; it never opens automatically.
  Files retain their existing fields. The blind comparison selected V2:
  19/24 majority passes versus 6/24 before. See the
  [result and limits](../research/recall-long-engrams-2026-12-13.md#blind-result-and-choice).
  The eval-only opening decision does not guarantee real assistants follow it.

- **Search scans every row a person may see.** No text index and no vector
  index under row security. Fine at today's size; the first thing to
  revisit for a company-sized memory. A vector index would need
  `hnsw.iterative_scan = strict_order`.
- **Search by meaning never comes back empty.** The closest engrams return
  however far they are. A distance limit was left open (RUG-35).
- **The reranker threshold is a guess.** Nothing was measured between 32
  and 18,000 engrams.
- **The full benchmark at `k` 10** was not rerun; only the 24-question
  slice and the private set.
- A code of four digits or fewer, a phone number with spaces, or a word in
  capitals without a digit is not treated as a code, on purpose.

## Where docs and code disagree

- [`2026-12-02-codes-keep-their-place-design.md`](../specs/2026-12-02-codes-keep-their-place-design.md)
  opens with a status that says `rrf_k` is 20 and the switch is off. The
  code has `rrf_k` 10 and `codes_first` on (`config.SearchSettings`).
- [`memory-engine.md`](../specs/memory-engine.md) section 2.2 says `k` is
  10 in step 3, then "`k` went to 20" in the measurements below it. 10 is
  current.
- `memory-engine.md` says the reranker reads two passages of each result.
  That is the code default; production reads one passage of 1,000
  characters.

## Links

- Specs: [`memory-engine.md`](../specs/memory-engine.md) section 2.2,
  [`2026-11-24-files-beside-engrams-design.md`](../specs/2026-11-24-files-beside-engrams-design.md),
  [`2026-12-02-codes-keep-their-place-design.md`](../specs/2026-12-02-codes-keep-their-place-design.md).
- PRs: #131, #135, #136, #138, #140, #144, #145, #163, #168, #177, #211,
  #213–#221.
- Tickets: RUG-35, RUG-43, RUG-44, RUG-64, RUG-77, RUG-103, RUG-104.

### Dream-written overviews

A generated overview carries `dreaming`: `written_by`, generation `date`,
`source_count`, readable source references with recorded/current versions, and
`out_of_date`. This is checked against live source versions under row security,
not a cached freshness flag. Human-edited former overviews are ordinary engrams.

Recall's `limit` counts ordinary results. It computes those without generated
overviews, then may append one current overview whose ordinary match ranking is
in the first five. The appended passage is at most 1,500 characters and has the
same length, partial and open-call fields. Stale overviews are never appended.
Plain search and web search retain ordinary ranking for current overviews; stale
overviews follow their already-matching sources, or sort last if none match. No
non-matching source is inserted. Overview links do not spread weight.

Search, recall, open, brief and the index expose provenance where applicable.
Assistant reads withhold stale overview claims and point to available sources.
The web view keeps the stored text available with an out-of-date notice.

Gather attribution lives in a separate space-secured table, keyed by engram and
version. With no current overview, reads add at most one indexed existence
probe. Spreading probes all readable spaces so generated edges elsewhere cannot
fill the shared neighbourhood cap; without spreading, only searched spaces are
probed. A negative probe leaves the neighbourhood SQL unchanged. With overviews,
recall collects two bounded candidate populations in one pipeline and shares one
query embedding and one rerank request, preserving the ordinary results exactly.
