"""Shared message catalog for the UI, desktop dialogs and Python runtime."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
import json
import os
from pathlib import Path

DEFAULT = "ja"
LANGUAGES = ("ja", "en")
COOKIE = "pm_language"
current_language = ContextVar(
    "current_language", default=os.environ.get("PYTHON_MODELICA_LANG", DEFAULT))


def language() -> str:
    code = current_language.get()
    return code if code in LANGUAGES else DEFAULT


@contextmanager
def use_language(code: str):
    token = current_language.set(code)
    try:
        yield
    finally:
        current_language.reset(token)


@cache
def messages() -> dict[str, dict[str, str]]:
    catalog = {}
    for path in sorted(Path(__file__).with_name("locales").glob("*.json")):
        catalog.update(json.loads(path.read_text(encoding="utf-8")))
    return catalog


def tr(key: str, /, **values) -> str:
    return messages()[key][language()].format(**values)
