"""Build reviewed public articles into the existing static site; never publish them.

Run with ``uv run python scripts/build_publications.py``. ``--check`` fails on
missing, stale or orphaned outputs and is also exercised by the site tests.
Draft metadata and source files stay outside the served site tree.
"""

import argparse
import json
import re
from datetime import UTC, date, datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://reefwith.me"
BASE_PATHS = ("/", "/docs", "/changelog", "/privacy", "/terms")
ENTRIES = {
    "home",
    "guide-claude",
    "guide-chatgpt",
    "guide-shared-context",
    "guide-pdf",
    "example-trip",
    "compare-native-memory",
    "compare-alternative",
    "directory-claude",
    "directory-chatgpt",
    "directory-mcp",
    "invitation",
}
SECTIONS = {"guides": "Guides", "comparisons": "Comparisons"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def action_path(entry: str) -> str:
    """Use the activation contract, without private or user-supplied URL data."""
    destination = {"guide-pdf": "add", "example-trip": "example-trip"}.get(
        entry, "connect"
    )
    return f"/app/{destination}?entry={entry}"


def public_link(value: str) -> bool:
    """Allow crawlable local links or HTTPS sources, never executable URLs."""
    url = urlsplit(value)
    return (
        value.startswith("/") and not value.startswith("//") and not url.netloc
    ) or (url.scheme == "https" and bool(url.netloc) and not url.username)


def load_pages(root: Path) -> list[dict]:
    """Validate all entries before writing any output; drafts never render."""
    records = json.loads((root / "content/publications/pages.json").read_text())
    pages = []
    known = set()
    required = (
        "title",
        "description",
        "audience",
        "result",
        "author",
        "reviewer",
        "verification",
        "action",
        "body",
    )
    for page in records:
        section, slug = page.get("section"), page.get("slug", "")
        if section not in SECTIONS or not SLUG.fullmatch(slug) or slug == "index":
            raise ValueError(f"Invalid publication route: {section}/{slug}")
        route = f"/{section}/{slug}"
        if route in known:
            raise ValueError(f"Duplicate route: {route}")
        known.add(route)
        if page.get("status") not in {"draft", "published"}:
            raise ValueError(f"Invalid status: {route}")
        if page["status"] == "draft":
            continue
        if any(
            not isinstance(page.get(key), str) or not page[key].strip()
            for key in required
        ):
            raise ValueError(f"Missing editorial metadata: {route}")
        for field in ("verified_on", "updated_on"):
            if date.fromisoformat(page[field]) > datetime.now(UTC).date():
                raise ValueError(f"Future {field}: {route}")
        if page.get("entry") not in ENTRIES:
            raise ValueError(f"Unsupported entry: {route}")
        if not page.get("limits") or not all(
            isinstance(item, str) and item.strip() for item in page["limits"]
        ):
            raise ValueError(f"Missing supported-client/plan limits: {route}")
        if not page.get("sources") or not all(
            item.get("title") and public_link(item.get("url", ""))
            for item in page["sources"]
        ):
            raise ValueError(f"Missing or unsafe sources: {route}")
        source = (root / "content/publications" / page["body"]).resolve()
        if (
            not source.is_relative_to((root / "content/publications").resolve())
            or source.suffix != ".md"
        ):
            raise ValueError(f"Unsafe source path: {route}")
        body = source.read_text()
        if len(re.findall(r"^## .+", body, re.MULTILINE)) < 2:
            raise ValueError(f"A published page needs a useful body: {route}")
        pages.append({**page, "route": route, "markdown": body})
    return pages


def render_body(markdown: str) -> tuple[str, str]:
    """Render safe Markdown with stable heading anchors and an accessible outline."""
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    tokens = md.parse(markdown)
    outline = []
    ids = set()
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            if token.tag != "h2":
                raise ValueError("Article bodies use h2 headings; the template owns h1")
            title = tokens[index + 1].content
            anchor = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            if (
                not anchor
                or anchor in ids
                or anchor in {"limits", "sources", "next", "content"}
            ):
                raise ValueError(f"Duplicate or reserved heading: {title}")
            ids.add(anchor)
            token.attrSet("id", anchor)
            outline.append(f'<li><a href="#{anchor}">{escape(title)}</a></li>')
    rendered = md.renderer.render(tokens, md.options, {})
    rendered = rendered.replace(
        "<table>",
        '<div class="table-scroll" role="region" aria-label="Comparison checklist" tabindex="0"><table>',
    ).replace("</table>", "</table></div>")
    return rendered, "".join(outline)


class Links(HTMLParser):
    """Collect internal references and reject images with no useful alternative."""

    def __init__(self):
        super().__init__()
        self.links: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            if attrs["id"] in self.ids:
                raise ValueError(f"Duplicate id: {attrs['id']}")
            self.ids.add(attrs["id"])
        if tag in {"a", "link"} and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag in {"img", "script"} and attrs.get("src"):
            self.links.append(attrs["src"])
        if tag == "img" and (
            "alt" not in attrs
            or (not attrs["alt"] and attrs.get("src") != "/favicon.svg")
        ):
            raise ValueError("Content images need descriptive alt text")


def outputs(root: Path) -> dict[Path, str]:
    """Generate deterministic HTML, route/search inventory and sitemap together."""
    pages = load_pages(root)
    template = Template((root / "content/templates/publication.html").read_text())
    generated: dict[Path, str] = {}
    routes = {}
    sections = {page["section"] for page in pages} | ({"guides"} if pages else set())

    def write(
        route: str, section: str, title: str, description: str, intro: str, content: str
    ):
        filename = (
            f"publications{route}{'/index' if route.count('/') == 1 else ''}.html"
        )
        routes[route] = filename
        generated[Path("site") / filename] = template.substitute(
            title=escape(title),
            description=escape(description, quote=True),
            canonical=ORIGIN + route,
            intro=intro,
            content=content,
            **{
                name + "_link": f'<a href="/{name}"'
                + (' aria-current="page"' if name == section else "")
                + f">{label}</a>"
                if name in sections
                else ""
                for name, label in SECTIONS.items()
            },
        )

    for page in pages:
        body, outline = render_body(page["markdown"])
        limits = "".join(f"<li>{escape(item)}</li>" for item in page["limits"])
        sources = "".join(
            f'<li><a href="{escape(item["url"], quote=True)}">{escape(item["title"])}</a></li>'
            for item in page["sources"]
        )
        intro = (
            f"<p><strong>For:</strong> {escape(page['audience'])}</p>"
            f"<p><strong>What you can check:</strong> {escape(page['result'])}</p>"
            f'<p class="meta">By {escape(page["author"])}<br>Reviewed by {escape(page["reviewer"])}<br>'
            f'Last verified <time datetime="{page["verified_on"]}">{page["verified_on"]}</time></p>'
            f'<p class="scope">{escape(page["verification"])}</p>'
        )
        content = (
            '<div class="article-layout"><aside><details open><summary>On this page</summary><nav aria-label="On this page"><ol>'
            + outline
            + '<li><a href="#limits">Client and plan limits</a></li><li><a href="#sources">Sources</a></li></ol></nav></details></aside>'
            f'<article class="article-body">{body}<h2 id="limits">Client and plan limits</h2><ul>{limits}</ul>'
            f'<h2 id="sources">Sources</h2><ul>{sources}</ul><section class="next" aria-label="Next step">'
            f'<a class="button" href="{action_path(page["entry"])}">{escape(page["action"])}</a>'
            '<p class="muted">Sign in to continue. New accounts depend on current access availability; an invitation may be needed.</p></section></article></div>'
        )
        write(
            page["route"],
            page["section"],
            page["title"],
            page["description"],
            intro,
            content,
        )

    for section, title in SECTIONS.items():
        selected = (
            pages
            if section == "guides"
            else [page for page in pages if page["section"] == section]
        )
        if not selected:
            # Do not publish an indexable empty category or link to a draft.
            continue
        listing = "".join(
            f'<li data-publication data-search-text="{escape(page["markdown"], quote=True)}"><h2><a href="{page["route"]}">{escape(page["title"])}</a></h2>'
            f'<p>{escape(page["description"])}</p><p class="meta">{SECTIONS[page["section"]]} · Verified {page["verified_on"]}</p></li>'
            for page in selected
        )
        description = (
            "Practical ways to save context, inspect a source and check whether an answer helped. Start small, with one assistant."
            if section == "guides"
            else "Choose a memory workflow by testing the task you need to repeat. Separate observed results from product claims."
        )
        context = (
            '<section class="hub-context"><h2>Choose a starting point</h2><p>Begin with a fact you already know, then inspect the source behind the answer. '
            'For connection details, use the <a href="/docs#connect">assistant reference</a>. '
            'For a document, <a href="/app/add?entry=guide-pdf">add a file</a> and wait until it is readable.</p>'
            "<p>Each page names its evidence and limits. A simulated browser check is not a live assistant trial, and these pages do not certify every client or paid plan.</p></section>"
            if section == "guides"
            else '<section class="hub-context"><h2>Compare only what matters to your task</h2><p>If you stay in one assistant, test the features already available there. '
            "If you move between assistants or people, test the same source, an edit and the access boundary in each option.</p>"
            "<p>These pages provide a method, not a product leaderboard. No competitor speed, accuracy or price ranking has been established here. "
            '<a href="/guides/check-an-answer">Run one source check</a> before moving a larger collection.</p></section>'
        )
        content = (
            '<label class="search" hidden><span>Find a guide or comparison</span><input type="search" data-publication-search autocomplete="off" placeholder="Try source, note or compare"></label>'
            f'<p class="muted" data-search-count role="status" aria-live="polite" hidden>{len(selected)} pages</p>'
            f'<ul class="reading-list">{listing}</ul><p data-search-empty hidden>No matching page. Try a broader word, or clear the search to see all pages.</p>{context}'
        )
        write(f"/{section}", section, f"Reef {title.lower()}", description, "", content)

    generated[Path("site/publications/routes.json")] = (
        json.dumps(routes, indent=2, sort_keys=True) + "\n"
    )
    urls = [f"  <url><loc>{ORIGIN}{path}</loc></url>" for path in BASE_PATHS]
    dates = {page["route"]: page["updated_on"] for page in pages}
    for route in sorted(routes):
        lastmod = f"<lastmod>{dates[route]}</lastmod>" if route in dates else ""
        urls.append(f"  <url><loc>{ORIGIN}{route}</loc>{lastmod}</url>")
    generated[Path("site/sitemap.xml")] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!-- Generated by scripts/build_publications.py; dates are editorial, never build time. -->\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )
    validate_links(root, generated, routes)
    return generated


def validate_links(root: Path, generated: dict[Path, str], routes: dict[str, str]):
    """Catch broken public links/anchors, private indexing and unsafe entry actions."""
    documents = {}
    for path in BASE_PATHS:
        filename = "index" if path == "/" else path[1:]
        parser = Links()
        parser.feed((root / f"site/{filename}.html").read_text())
        documents[path] = parser
    for route, filename in routes.items():
        parser = Links()
        parser.feed(generated[Path("site") / filename])
        documents[route] = parser
    for route in routes:
        for href in documents[route].links:
            target = urlsplit(href)
            if target.scheme or target.netloc:
                if target.scheme != "https" or target.username:
                    raise ValueError(f"Unsafe URL on {route}: {href}")
                continue
            path = target.path or route
            if path.startswith("/app"):
                if href not in {"/app", *(action_path(entry) for entry in ENTRIES)}:
                    raise ValueError(f"Unrecognized activation link: {href}")
            elif path == "/guides/samples/lantern-practice.pdf":
                sample = root / "site/publications/samples/lantern-practice.pdf"
                if "/guides/pdf-later-answer" not in routes or not sample.is_file():
                    raise ValueError(f"Unavailable public sample: {href}")
            elif path in documents:
                if target.fragment and target.fragment not in documents[path].ids:
                    raise ValueError(f"Missing anchor: {href}")
            elif path.startswith("/site/") and (root / path.lstrip("/")).is_file():
                continue
            elif path != "/favicon.svg":
                raise ValueError(f"Broken public link on {route}: {href}")


def build(root: Path = ROOT, *, check: bool = False) -> list[str]:
    """Write generated files or return every stale output; prune withdrawn pages."""
    generated = outputs(root)
    old = set((root / "site/publications").rglob("*.html"))
    old.add(root / "site/publications/routes.json")
    stale = [
        str(path)
        for path, body in generated.items()
        if not (root / path).exists() or (root / path).read_text() != body
    ]
    orphaned = old - {root / path for path in generated}
    stale += [str(path.relative_to(root)) for path in orphaned if path.exists()]
    if not check:
        for path, body in generated.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(body)
        for path in orphaned:
            path.unlink(missing_ok=True)
    return stale


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    changes = build(check=args.check)
    if args.check and changes:
        parser.exit(
            1, "Stale public outputs; run the builder:\n" + "\n".join(changes) + "\n"
        )
    print(
        "Publications are current."
        if args.check
        else "Built public pages, route inventory and sitemap."
    )
