"""Exercise the offline pages and all three local Help entry points."""

from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

import pytest

from src.python_modelica import app
from tests import ROOT


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            assert attrs["id"] not in self.ids
            self.ids.add(attrs["id"])
        for key in ("href", "src"):
            if key in attrs:
                self.urls.append(attrs[key])


def test_portable_help_contains_all_pages_and_resolves_links():
    # The Windows test run uses the files actually extracted from the EXE.
    site = app._help_root()
    pages = {}
    for source in [ROOT / "README.md", *(ROOT / "documents").rglob("*.md")]:
        path = site / source.relative_to(ROOT).with_suffix(".html")
        links = Links()
        links.feed(path.read_text(encoding="utf-8"))
        links.close()
        pages[path] = links
    for page, links in pages.items():
        for url in links.urls:
            parts = urlsplit(url)
            if parts.scheme in {"http", "https"}:
                continue
            assert not parts.scheme and not parts.netloc and not parts.path.startswith(
                "/"), url
            file = (page.parent / unquote(parts.path)
                    ).resolve() if parts.path else page
            assert file.is_relative_to(site) and file.is_file(), (page, url)
            if parts.fragment:
                assert unquote(parts.fragment) in pages[file].ids, (page, url)


def test_every_block_links_to_its_own_reference_page():
    site = app._help_root()
    pages = set()
    for block in app.EDITOR_CATALOG:
        url = block["helpPath"]
        page = site / url.removeprefix("/help/")
        assert block["modelicaClass"] in page.read_text(encoding="utf-8"), url
        pages.add(page)
    assert len(pages) == len(app.EDITOR_CATALOG)
    assert pages == set((site / "documents/reference/blocks").rglob("*.html"))


@pytest.mark.parametrize("create", [app.create_app, app.create_viewer_app, app.create_mechanism_app])
def test_help_from_each_local_server(create, tmp_path, monkeypatch):
    monkeypatch.setattr(app, "build_frontend", lambda: None)
    client = create(tmp_path).test_client()
    home = client.get("/help/documents/README.html")
    assert home.mimetype == "text/html"
    assert "Python Modelica ドキュメント" in home.text
    assert 'href="guides/editor.html"' in home.text
    assert 'href="guides/dc-motor.json"' in home.text
    assert client.get("/help/help.css").mimetype == "text/css"
    assert client.get("/help/documents/guides/dc-motor.json").json["blocks"]
    manual = client.get(
        "/help/documents/reference/physical-equations.html").text
    assert "<table" in manual and "<math" in manual and "<pre>" in manual
    for name in ("documents/README.md", "../README.md", "%2e%2e/app.py",
                 "src/python_modelica/app.py", "missing.html"):
        assert client.get("/help/" + name).status_code == 404
