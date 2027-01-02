"""A startup project behaves like a saved project opened via File > Open."""

import json
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from werkzeug.serving import make_server

from src.python_modelica.app import _startup_project, create_app
from tests.browser.helpers import expect, file_command
from tests.support.circuits import circuit


def test_open_saved_project_on_startup(chromium, tmp_path):
    project = tmp_path / "回路 A & B"
    project.mkdir()
    diagram = circuit("R1")
    diagram["blocks"][0].update(x=4000, y=3000)
    file = project / "diagram.json"
    file.write_text(json.dumps(diagram))
    store, path = _startup_project(None, project)
    editor = create_app(store, initial_project=path)
    with make_server("127.0.0.1", 0, editor, threaded=True) as server:
        worker = Thread(target=server.serve_forever, args=(0.05,))
        worker.start()
        try:
            page = chromium.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#project-name")).to_have_text(project.name)
            expect(page.locator("#status")).to_contain_text("保存済み")
            expect(page.locator("#canvas .block-name")).to_be_in_viewport()
            for link in ("viewer", "mechanism"):
                url = page.locator(f"#{link}-link").get_attribute("href")
                assert parse_qs(urlsplit(url).query)["path"] == [project.name]
            assert not (project / "run.py").exists()
            page.locator("#canvas .block").click()
            page.fill("#block-name", "R_load")
            page.press("#block-name", "Enter")
            page.keyboard.press("Control+s")
            expect(page.locator("#status")).to_contain_text("保存済み")
            assert json.loads(file.read_bytes())[
                "blocks"][0]["name"] == "R_load"
            page.reload()
            expect(page.locator("#canvas .block-name")).to_have_text("R_load")
            file_command(page, "saveAs")
            expect(page.locator("#path")).to_contain_text(project.name)
            expect(page.locator("#parent")).to_be_disabled()
            page.fill("#dirname", "コピー")
            page.click("#submit")
            expect(page.locator("#project-name")).to_have_text("コピー")
            assert (project / "コピー" / "diagram.json").is_file()
        finally:
            server.shutdown()
            worker.join()
