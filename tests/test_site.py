"""The website builds offline, and says what the server can do today."""

import asyncio
import json
import re
import shutil
import subprocess
import tomllib

import pytest

from scripts.build_site import SITE, build
from unitedstats.core import search
from unitedstats.server import mcp

PAGES = [
    folder + page.name
    for folder in ("", "es/")
    for page in sorted((SITE / "pages").glob("*.html"))
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "site"
    build(out)
    return out


@pytest.mark.parametrize("name", PAGES)
def test_page_is_complete(site, name):
    path = site / name
    page = path.read_text(encoding="utf-8")
    assert not re.search(r"\{\{|\{(en|es|/)\}", page)
    # What accents and quotes turn into when a file is read in the wrong encoding.
    assert not re.search("Ã|Â|â€|\N{REPLACEMENT CHARACTER}", page)
    ids = re.findall(r'\bid="([^"]+)"', page)
    assert len(ids) == len(set(ids))
    for link in re.findall(r'(?:href|src)="([^":]*)"', page):
        file, _, anchor = link.partition("#")
        target = path.parent / file if file else path
        assert target.exists(), link
        if anchor:
            assert f'id="{anchor}"' in target.read_text(encoding="utf-8"), link


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_search_box_finds_what_search_tools_finds(site):
    """site.js repeats the ranking of core/search.py."""
    page = (site / "tools.html").read_text(encoding="utf-8")
    data = page.split('id="index">')[1].split("</script>")[0]
    script = (SITE / "assets" / "site.js").read_text(encoding="utf-8")
    ranking = script[script.index("function plain") : script.index("const field = ")]
    questions = ["national debt", "deuda pública", "leaving California", "vivienda"]
    code = (
        f"{ranking}\nconst index = {data};\n"
        f"const asked = {json.dumps(questions)};\n"
        "console.log(JSON.stringify(asked.map((q) => best(index, q).slice(0, 5))));"
    )
    done = subprocess.run(
        ["node", "-"], check=False, input=code, capture_output=True, encoding="utf-8"
    )
    assert done.returncode == 0, done.stderr
    tools = list(asyncio.run(mcp._list_tools()))
    ranked = search.Index([search.searchable(tool) for tool in tools])
    expected = [[tools[i].name for i in ranked.best(q, 5)] for q in questions]
    assert json.loads(done.stdout) == expected


def test_the_server_sends_the_logo():
    assert [icon.mime_type for icon in mcp.icons] == ["image/svg+xml", "image/png"]


def test_every_source_is_described():
    """A new agency needs a [[sources]] block in site/content.toml."""
    content = tomllib.loads((SITE / "content.toml").read_text(encoding="utf-8"))
    described = {source["prefix"].rstrip("_") for source in content["sources"]}
    agencies = {
        folder.name
        for folder in (SITE.parent / "unitedstats").iterdir()
        if (folder / "constants.py").exists() and (folder / "tools.py").exists()
    }
    assert agencies == described
