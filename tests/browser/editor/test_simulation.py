"""Simulation execution, progress and errors from the editor."""

import json
from threading import Event

import numpy as np
import pytest

from src.python_modelica import ProjectStore, projects
from tests.browser.editor.helpers import MODULE, generated_parameters, load_rc
from tests.browser.helpers import expect, file_command


@pytest.mark.parametrize("case", ["saved", "edited", "failed"])
def test_run_waits_for_manual_save(page, server, monkeypatch, case):
    name = "queued-run-" + case
    status = page.locator("footer #status")
    run = page.locator("#run")
    load_rc(page)
    page.fill("[data-setting=end_time]", "0.002")
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(status).to_contain_text("保存済み")
    page.click('#canvas [data-id="V1"]')
    page.fill("[data-param=V]", "7")

    started, release = Event(), Event()
    render = projects.render_physical_module

    def delayed_render(diagram, *, project_name):
        started.set()
        if not release.wait(timeout=15):
            raise TimeoutError("Timed out waiting to release project save")
        if case == "failed":
            raise ValueError("generation failed")
        return render(diagram, project_name=project_name)

    events = []

    def observe_response(response):
        if response.request.method == "PUT" and response.url.endswith("/api/projects"):
            events.append(("save", response.status))

    def observe_request(request):
        if request.method == "POST" and request.url.endswith("/api/projects/run"):
            events.append(("run", request.post_data_json))

    page.on("response", observe_response)
    page.on("request", observe_request)
    with monkeypatch.context() as patch:
        patch.setattr(projects, "render_physical_module", delayed_render)
        with page.expect_response("**/api/projects", timeout=12000) as saved:
            try:
                page.keyboard.press("Control+s")
                assert started.wait(timeout=5)
                if case == "edited":
                    page.fill("[data-param=V]", "9")
                run.click()
                expect(status).to_contain_text("実行待ち")
                expect(run).to_be_disabled()
                page.keyboard.press("Control+Enter")  # Repeated requests must coalesce.
                assert events == []
            finally:
                release.set()

    archive = server[0] / name / "result.npz"
    if case == "failed":
        expect(page.locator("#run-error")).to_contain_text("generation failed")
        page.click("#dismiss-error")
        expect(run).to_be_enabled()
        expect(status).to_contain_text("未保存")
        assert events == [("save", 400)]
        assert not archive.exists()
        # A later save must not revive the cancelled run.
        events.clear()
        with page.expect_response("**/api/projects") as saved:
            page.keyboard.press("Control+s")
        expect(status).to_contain_text("保存済み")
        assert events == [("save", 200)]
        run.click()

    expect(status).to_contain_text("実行完了", timeout=15000)
    expect(run).to_be_enabled()
    latest = ProjectStore(server[0]).load(name)
    voltage = 9 if case == "edited" else 7
    source = next(b for b in latest["diagram"]["blocks"] if b["name"] == "V1")
    assert source["parameters"]["V"] == voltage
    assert saved.value.json()["revision"] != saved.value.request.post_data_json["revision"]
    if case == "edited":
        assert latest["revision"] != saved.value.json()["revision"]
    saves = [("save", 200)] * (2 if case == "edited" else 1)
    assert events == saves + [("run", {"path": name, "revision": latest["revision"]})]
    with np.load(archive, allow_pickle=False) as result:
        np.testing.assert_allclose(result["V1_v"], voltage)


def test_long_run_shows_increasing_progress_until_completion(page, server):
    load_rc(page)
    status = page.locator("footer #status")
    progress = page.locator("footer progress#run-progress")
    percent = page.locator("footer #run-percent")
    page.fill("[data-setting=end_time]", "0.03")
    page.click('#canvas [data-id="R1"]')
    page.check('input[data-read="v"]')
    page.keyboard.press("Control+s")
    page.fill("#dirname", "進捗テスト")
    page.click("#submit")
    expect(status).to_contain_text("保存済み")

    # Slow down the 31 control ticks, including time zero, without mocking progress.
    script = server[0] / "進捗テスト/controller.py"
    source = script.read_text(encoding="utf-8")
    assert "        return None" in source
    delay = "        from time import sleep\n        sleep(0.1)\n"
    script.write_text(source.replace("        return None", delay + "        return None"), encoding="utf-8")

    expect(progress).to_be_hidden()
    expect(percent).to_be_hidden()
    page.click("#run")
    expect(progress).to_be_visible()
    expect(progress).to_have_attribute("max", "100")
    expect(percent).to_be_visible()
    previous = 0
    for _ in range(2):
        previous = page.wait_for_function("""last => {
            const bar = document.querySelector('footer #run-progress')
            const text = document.querySelector('#run-percent').textContent
            return bar.value > last && bar.value < 100 && text.includes('%') &&
                Math.abs(parseFloat(text) - bar.value) < 1 && bar.value
        }""", arg=previous, timeout=15000).json_value()
    expect(status).to_contain_text("実行完了", timeout=15000)
    expect(progress).to_be_hidden()
    expect(percent).to_be_hidden()


def test_run_saves_then_executes_and_reports_python_errors(page, server):
    load_rc(page)
    run = page.locator('[data-action="run"]')
    status = page.locator("footer #status")
    page.fill("[data-setting=end_time]", "0.002")
    run.click()
    page.fill("#dirname", "実行テスト")
    page.click("#submit")
    expect(status).to_contain_text("実行完了", timeout=15000)
    folder = server[0] / "実行テスト"
    scripts = [folder / MODULE, folder / "run.py"]
    assert all(script.is_file() for script in scripts)
    archive = folder / "result.npz"
    with np.load(archive, allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], [0, 0.001, 0.002])
        np.testing.assert_allclose(result["GND1_v"], 0)
        assert result["C1_v"][-1] > 0

    # Running a pending edit must regenerate both scripts before execution.
    for script in scripts:
        script.unlink()
    page.fill("[data-setting=end_time]", "0.001")
    page.click('#canvas [data-id="R1"]')
    page.fill("[data-param=R]", "150")
    page.keyboard.press("Control+Enter")
    expect(status).to_contain_text("実行中")
    expect(run).to_be_disabled()
    expect(status).to_contain_text("実行完了", timeout=15000)
    assert all(script.is_file() for script in scripts)
    assert json.loads((folder / "diagram.json").read_bytes())["settings"]["end_time"] == 0.001
    assert "150" in generated_parameters(folder / MODULE)
    with np.load(archive, allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], [0, 0.001])
    before = archive.read_bytes()

    # A real short circuit gives the Python solver an inconsistent equation.
    page.click('#canvas [data-id="V1"] [data-pin=p]')
    page.click('#canvas [data-id="V1"] [data-pin=n]')
    expect(status).to_contain_text("未保存")
    page.keyboard.press("Control+Enter")
    expect(page.locator("#dialog")).to_be_visible(timeout=15000)
    expect(page.locator("#run-error")).to_contain_text("矛盾")
    expect(page.locator("footer #run-progress")).to_be_hidden()
    expect(page.locator("footer #run-percent")).to_be_hidden()
    expect(status).not_to_contain_text("実行完了")
    assert archive.read_bytes() == before
    page.click("#dismiss-error")
    expect(run).to_be_enabled()
    file_command(page, "close")
    expect(run).to_be_disabled()


def test_run_without_ground_shows_error(page, server):
    load_rc(page)
    ground = page.locator("#canvas .block", has_text="GND1")
    ground.locator(".block-name").click()
    page.keyboard.press("Delete")
    expect(ground).to_have_count(0)
    page.keyboard.press("Control+Enter")
    page.fill("#dirname", "グラウンドなし")
    page.click("#submit")
    expect(page.locator("#run-error")).to_be_visible(timeout=15000)
    expect(page.locator("#run-error")).to_contain_text("グラウンド")
    assert not (server[0] / "グラウンドなし/result.npz").exists()
    page.click("#dismiss-error")
    expect(page.locator("#run")).to_be_enabled()
