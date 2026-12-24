"""The website builds offline, and says what the server can do today."""

import re
import tomllib

import pytest

from benchmark.questions import QUESTIONS
from scripts.build_site import SITE, build


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "site"
    build(out)
    return {
        "en": (out / "index.html").read_text(),
        "es": (out / "es" / "index.html").read_text(),
        "out": out,
    }


@pytest.mark.parametrize("lang", ["en", "es"])
def test_page_is_complete(pages, lang):
    page = pages[lang]
    assert not re.search(r"\{\{|\{(en|es|/)\}", page)
    ids = set(re.findall(r'\bid="([^"]+)"', page))
    assert set(re.findall(r'href="#([^"]+)"', page)) <= ids
    folder = pages["out"] if lang == "en" else pages["out"] / "es"
    for path in re.findall(r'(?:href|src)="((?:\.\./)?assets/[^"]+)"', page):
        assert (folder / path).exists(), path


def test_every_source_is_described():
    """A new agency needs a [[sources]] block in site/content.toml."""
    content = tomllib.loads((SITE / "content.toml").read_text())
    described = {source["prefix"].rstrip("_") for source in content["sources"]}
    agencies = {
        folder.name
        for folder in (SITE.parent / "unitedstats").iterdir()
        if (folder / "constants.py").exists() and (folder / "tools.py").exists()
    }
    assert agencies == described


def test_every_question_is_in_spanish():
    content = tomllib.loads((SITE / "content.toml").read_text())
    assert set(content["questions"]) == {str(q.number) for q in QUESTIONS}
