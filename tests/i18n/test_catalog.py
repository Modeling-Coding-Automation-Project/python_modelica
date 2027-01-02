"""Shared catalog invariants and language selection at the Flask boundary."""

import json
from string import Formatter

import pytest

from src.python_modelica import i18n
from src.python_modelica.app import HERE, create_app, create_viewer_app
from src.python_modelica.projects import DesktopProjectStore


def test_catalog_keys_have_both_languages_and_consistent_placeholders():
    def unique(pairs):
        values = dict(pairs)
        assert len(values) == len(
            pairs), "A duplicate key would shadow another translation"
        return values

    def fields(value):
        return {name for _, name, _, _ in Formatter().parse(value) if name is not None}

    for path in (HERE / "locales").glob("*.json"):
        catalog = json.loads(path.read_text(
            encoding="utf-8"), object_pairs_hook=unique)
        assert catalog
        for key, entry in catalog.items():
            assert key.startswith(path.stem + "."), key
            assert set(entry) == set(i18n.LANGUAGES), key
            assert all(entry.values()), key
            assert fields(entry["ja"]) == fields(entry["en"]), key


@pytest.mark.parametrize("viewer", [True, False])
def test_request_language_uses_only_explicit_preference(viewer):
    store = DesktopProjectStore(lambda mode: None)
    app = create_viewer_app(
        store, build=False) if viewer else create_app(store)
    app.testing = True
    client = app.test_client()
    for code, expected in [(None, "ja"), ("en", "en"), ("unknown", "ja"), ("ja", "ja")]:
        if code:
            client.set_cookie(i18n.COOKIE, code)
        html = client.get(
            "/", headers={"Accept-Language": "en-US"}).get_data(as_text=True)
        assert f'<html lang="{expected}" data-theme="light">' in html
        assert f'data-lang="{expected}" aria-checked="true"' in html
        denied = client.post(
            "/api/validate", headers={"Origin": "https://example.org"})
        assert denied.status_code == 403
        assert denied.json["error"] == i18n.messages()["app.origin"][expected]
        assert i18n.language() == "ja"
