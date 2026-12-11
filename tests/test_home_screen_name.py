"""The name a phone shows under reef's icon on its home screen.

Without ``apple-mobile-web-app-title``, iOS uses the page's ``<title>``,
which on the site is a whole sentence that gets cut off.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted((ROOT / "site").glob("*.html")) + [ROOT / "frontend" / "index.html"]
NAME = '<meta name="apple-mobile-web-app-title" content="reef">'


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_every_page_names_reef_for_the_home_screen(page: Path) -> None:
    """Every page with a home-screen icon also gives the short name.

    :param page: a static HTML page that can be added to a home screen
    """
    html = page.read_text(encoding="utf-8")
    if 'rel="apple-touch-icon"' in html:
        assert NAME in html
