"""Generate the portable Help site from the repository's Markdown files."""

import argparse
from functools import lru_cache
from html import escape, unescape
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import mistune
from latex2mathml.converter import convert


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build/help"
HOME = "documents/README.html"


@lru_cache(maxsize=4096)
def formula(text, display):
    # MathML works in local files without loading fonts or scripts from a CDN.
    text = re.sub(r"\\arg\b", r"\\mathrm{arg}", text)
    return convert(text, display=display)


class HelpRenderer(mistune.HTMLRenderer):
    def __init__(self):
        super().__init__(escape=True)
        self.assets = set()

    def heading(self, text, level, **attrs):
        label = unescape(re.sub(r"<[^>]*>", "", text))
        slug = re.sub(r"[^\w -]", "", label.lower()).replace(" ", "-")
        fragment = slug
        i = 1
        while fragment in self.fragments:
            fragment = f"{slug}-{i}"
            i += 1
        self.fragments.add(fragment)
        if level == 1:
            self.title = label
        if level == 2:
            self.outline.append(f'<a href="#{fragment}">{escape(label)}</a>')
        return super().heading(text, level, id=fragment)

    def inline_math(self, text):
        return formula(text, "inline")

    def block_math(self, text):
        return f'<div class="equation">{formula(text, "block")}</div>\n'

    def table_cell(self, text, align=None, head=False):
        # Keep alignment without inline styles under the application's CSP.
        tag = "th" if head else "td"
        attrs = f' class="{align}"' if align else ""
        return f"<{tag}{attrs}>{text}</{tag}>\n"

    def local_url(self, url):
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or not parts.path:
            return url
        source = (self.page.parent / unquote(parts.path)).resolve()
        if not source.is_relative_to(ROOT):
            return None
        name = source.relative_to(ROOT)
        if source.suffix == ".md":
            return parts._replace(path=parts.path[:-3] + ".html").geturl()
        # Only copy explicitly linked assets. Directory names and files in
        # personal reference folders are labels, never local server paths.
        if (name.parts[0] not in {"documents", "src", "bin", "tests", ".github", "docker", "LICENSE.txt"}
                or not source.is_file()):
            return None
        if source.suffix in {".png", ".jpg", ".jpeg", ".json", ".txt"}:
            suffix = ""
        elif source.suffix in {".py", ".ts", ".hpp", ".cs", ".yml", ".jinja", ".html"}:
            suffix = ".txt"
        else:
            return None
        self.assets.add((name, suffix))
        return parts._replace(path=parts.path + suffix).geturl()

    def link(self, text, url, title=None):
        target = self.local_url(url)
        if target is None:
            return f'<span title="{escape(url)}">{text}</span>'
        link = super().link(text, target, title)
        if target.endswith(".json") and self.page == ROOT / "documents/README.md":
            return link.replace("<a ", "<a download ", 1)
        return link

    def image(self, text, url, title=None):
        target = self.local_url(url)
        if not target:
            raise ValueError(f"Missing Help image in {self.page}: {url}")
        return super().image(text, target, title)

    def render_page(self, page, markdown):
        self.page = page
        self.title = ""
        self.fragments = set()
        self.outline = []
        body = markdown(page.read_text(encoding="utf-8"))
        prefix = "../" * len(page.relative_to(ROOT).parent.parts)
        contents = "".join(self.outline)
        return f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{escape(self.title)} · Python Modelica Help</title>
  <link rel="stylesheet" href="{prefix}help.css">
</head>
<body>
<header><nav aria-label="ヘルプ">
  <a class="brand" href="{prefix}{HOME}">
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1Zm0 0v14"/></svg>
    Python Modelica <span>Help</span>
  </a>
  <a href="{prefix}{HOME}">目次</a>
  <a href="{prefix}documents/reference/blocks.html">ブロック一覧</a>
  <a href="{prefix}documents/reference/python-api.html">Python API</a>
</nav></header>
<main>
  <article>{body}</article>
  <aside><nav aria-label="ページ内の目次"><strong>このページ</strong>{contents}<a class="top" href="#">↑ ページの先頭へ</a></nav></aside>
</main>
</body>
</html>
"""


def write_asset(path, data):
    # Several local servers may share the same output and browser cache.
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def build(output=OUTPUT):
    """Mirror paths so links work with file:// and on any of the three local ports."""
    renderer = HelpRenderer()
    markdown = mistune.create_markdown(
        renderer=renderer, plugins=["table", "math"])
    for page in [ROOT / "README.md", *sorted((ROOT / "documents").rglob("*.md"))]:
        target = output / page.relative_to(ROOT).with_suffix(".html")
        write_asset(target, renderer.render_page(page, markdown).encode())
    for name, suffix in sorted(renderer.assets):
        target = output / (name.as_posix() + suffix)
        write_asset(target, (ROOT / name).read_bytes())
    write_asset(output / "help.css",
                Path(__file__).with_name("help.css").read_bytes())
    return output / HOME


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    print(build(parser.parse_args().output))
