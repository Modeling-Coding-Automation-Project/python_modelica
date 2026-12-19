"""Continue editing during a run and save the latest requested version afterwards."""

import json
from contextlib import contextmanager
from threading import Event

import numpy as np
import pytest

from src.python_modelica import ProjectStore, projects
from tests.browser.editor.helpers import load_rc
from tests.browser.helpers import expect, file_command


def save_rc(page, server, name):
    load_rc(page)
    page.fill("[data-setting=end_time]", "0.002")
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    return server[0] / name


def voltage(folder):
    diagram = json.loads((folder / "diagram.json").read_bytes())
    return next(b for b in diagram["blocks"] if b["name"] == "V1")["parameters"]["V"]


@contextmanager
def held_run(page, monkeypatch, *, fail=False):
    """Pause after the server has marked the project busy, before starting Python."""
    started, release = Event(), Event()
    execute = ProjectStore._execute

    def delayed(store, folder, active):
        started.set()
        if not release.wait(timeout=20):
            raise TimeoutError("Timed out waiting to release simulation")
        if fail:
            raise projects.SimulationError("simulation failed")
        return execute(store, folder, active)

    monkeypatch.setattr(ProjectStore, "_execute", delayed)
    try:
        page.click("#run")
        assert started.wait(timeout=5)
        expect(page.locator("#run-meter")).to_be_visible()
        expect(page.locator("#run")).to_be_disabled()
        yield
    finally:
        release.set()


def test_run_keeps_canvas_active_and_saves_only_the_last_requested_edit(page, server, monkeypatch):
    folder = save_rc(page, server, "queue-latest")
    status = page.locator("#status")
    source = page.locator('#canvas [data-id="V1"]')
    field = page.locator("[data-param=V]")
    requests = []

    def observe(request):
        if request.method == "PUT" or request.url.endswith("/api/projects/run"):
            requests.append(request.method)

    page.on("request", observe)
    with held_run(page, monkeypatch):
        page.keyboard.press("Control+Enter")
        page.click("#zoom [data-action=in]")
        source.click()
        page.keyboard.press("ArrowRight")
        expect(source).to_have_attribute("transform", "translate(-170 0)")
        field.fill("7")
        page.keyboard.press("Control+s")
        expect(status).to_contain_text("保存待ち")
        field.fill("8")
        file_command(page, "save")
        field.fill("9")
        field.press("Enter")
        assert requests == ["POST"]
        assert voltage(folder) == 12

    expect(status).to_contain_text("未保存", timeout=15000)
    expect(field).to_have_value("9")
    assert requests == ["POST", "PUT"]
    assert voltage(folder) == 8
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["V1_v"], 12)
    page.keyboard.press("Control+s")
    expect(status).to_contain_text("保存済み")
    assert voltage(folder) == 9


@pytest.mark.parametrize("outcome", ["cancel", "fail"])
def test_waiting_save_as_survives_run_cancel_or_failure(page, server, monkeypatch, outcome):
    source = save_rc(page, server, "source-" + outcome)
    destination = server[0] / ("copy-" + outcome)
    with held_run(page, monkeypatch, fail=outcome == "fail"):
        page.click('#canvas [data-id="V1"]')
        page.fill("[data-param=V]", "7")
        page.keyboard.press("Control+Shift+s")
        page.fill("#dirname", destination.name)
        page.click("#submit")
        expect(page.locator("#status")).to_contain_text("保存待ち")
        page.fill("[data-param=V]", "8")
        page.keyboard.press("Control+s")
        assert not destination.exists()
        if outcome == "cancel":
            with page.expect_response("**/api/projects/cancel"):
                page.click("#cancel-run")

    if outcome == "fail":
        expect(page.locator("#run-error")).to_contain_text("simulation failed")
        page.click("#dismiss-error")
    expect(page.locator("#status")).to_contain_text("保存済み")
    expect(page.locator("#project-name")).to_have_text(destination.name)
    assert voltage(source) == 12
    assert voltage(destination) == 8
    assert not (source / "result.npz").exists()


def test_deferred_save_reports_revision_conflict_after_run_error(page, server, monkeypatch):
    folder = save_rc(page, server, "queue-conflict")
    with held_run(page, monkeypatch, fail=True):
        page.click('#canvas [data-id="V1"]')
        page.fill("[data-param=V]", "7")
        page.keyboard.press("Control+s")
        # Simulate an external edit while the save is queued.
        path = folder / "diagram.json"
        changed = json.loads(path.read_bytes())
        changed["settings"]["end_time"] = .003
        path.write_text(json.dumps(changed), encoding="utf-8")

    expect(page.locator("#run-error")).to_contain_text("simulation failed")
    expect(page.locator("#status")).to_contain_text("未保存")
    page.click("#dismiss-error")
    expect(page.locator("#toast")).to_contain_text("他の操作で変更")
    expect(page.locator("[data-param=V]")).to_have_value("7")
    assert json.loads(path.read_bytes()) == changed
