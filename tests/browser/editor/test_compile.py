"""Generate and prepare a model for execution without running the simulation."""

import json
from threading import Event

from src.python_modelica import projects
from tests.browser.editor.helpers import MODULE, generated_parameters, load_rc, switch_language
from tests.browser.helpers import expect, file_command


def test_compile_button_and_shortcut_generate_scripts_without_running(page, server):
    load_rc(page)
    button = page.get_by_role("button", name="コンパイル", exact=True)
    expect(button).to_have_attribute("aria-keyshortcuts", "Control+B Meta+B")
    expect(page.locator(".actions #compile + #run")).to_be_visible()
    requests = []

    def observe(request):
        if "/api/projects" in request.url:
            requests.append(request)

    page.on("request", observe)
    page.click('#canvas [data-id="R1"]')
    page.check('input[data-read="v"]')
    button.click()
    expect(page.locator("#submit")).to_have_text("保存してコンパイル")
    folder = server[0] / "コンパイル"
    page.fill("#dirname", folder.name)
    page.click("#submit")
    expect(page.locator("#toast")).to_contain_text("コンパイルが完了", timeout=15000)
    expect(page.locator("#status")).to_have_text("保存済み")
    runner = folder / "run.py"
    module = folder / MODULE
    assert runner.is_file() and module.is_file()
    assert (folder / "sympy_physical_simulator.py").is_file()
    assert any((folder / "__pycache__").glob("sympy_physical_simulator.*.pyc"))
    result = folder / "result.npz"
    assert not result.exists()

    # Compile again with an uncommitted parameter and a hand-edited controller.
    result.write_bytes(b"previous result")
    controller = folder / "controller.py"
    custom = controller.read_bytes() + b"\n# User-written controller extension\n"
    controller.write_bytes(custom)
    page.fill("[data-param=R]", "220")
    with page.expect_response("**/api/projects/compile", timeout=15000) as compiled:
        page.keyboard.press("Control+b")
    assert compiled.value.json()["compiled"]
    expect(page.locator("#status")).to_have_text("保存済み")
    assert "220" in generated_parameters(module)
    assert controller.read_bytes() == custom

    # A clean project must also rebuild missing scripts.
    switch_language(page, "en")
    runner.unlink()
    module.unlink()
    page.get_by_role("button", name="Compile", exact=True).click()
    expect(page.locator("#toast")).to_contain_text(
        "Compilation complete", timeout=15000)
    assert runner.is_file() and module.is_file()
    assert result.read_bytes() == b"previous result"
    writes, builds = requests[::2], requests[1::2]
    assert [request.method for request in writes] == ["POST", "PUT", "PUT"]
    assert all(request.url.endswith("/api/projects") for request in writes)
    assert all(request.post_data_json["beforeRun"] for request in writes[1:])
    assert all(request.url.endswith("/api/projects/compile")
               and request.method == "POST" for request in builds)
    assert len({request.post_data_json["runId"] for request in builds}) == 3
    for write, build in zip(writes, builds, strict=True):
        assert build.post_data_json["path"] == folder.name
        assert build.post_data_json["revision"] == write.response().json()[
            "revision"]
    expect(page.locator("#run-meter")).to_be_hidden()
    expect(page.locator("#last-run-time")).to_be_hidden()

    simulator = folder / "sympy_physical_simulator.py"
    stamp = simulator.stat().st_mtime_ns
    with page.expect_response("**/api/projects/run", timeout=15000) as run:
        page.click("#run")
    assert run.value.json()["result"] == result.name
    assert simulator.stat().st_mtime_ns == stamp
    assert result.read_bytes() != b"previous result"
    expect(page.locator("#last-run-time")).to_be_visible()

    file_command(page, "close")
    expect(page.locator("#compile")).to_be_disabled()
    page.keyboard.press("Control+b")
    expect(page.locator("#dialog")).to_be_hidden()


def test_compile_validates_edits_and_recovers_from_generation_error(page, server, monkeypatch):
    load_rc(page)
    step = page.locator("[data-setting=time_step]")
    step.fill("0")
    page.keyboard.press("Control+b")
    expect(step).to_be_focused()
    expect(page.locator("#dialog")).to_be_hidden()
    step.fill("0.001")
    page.keyboard.press("Control+s")
    folder = server[0] / "compile-retry"
    page.fill("#dirname", folder.name)
    page.click("#submit")
    expect(page.locator("#status")).to_have_text("保存済み")
    previous = (folder / "diagram.json").read_bytes()

    started, release = Event(), Event()

    def fail_generation(folder):
        started.set()
        assert release.wait(timeout=10)
        raise ValueError("generation failed")

    with monkeypatch.context() as patch:
        patch.setattr(projects, "render_runner", fail_generation)
        page.fill("[data-setting=end_time]", "0.002")
        try:
            page.keyboard.press("Control+b")
            assert started.wait(timeout=5)
            expect(page.locator("#status")).to_contain_text("コンパイル中")
            expect(page.locator("#compile")).to_be_disabled()
            expect(page.locator("#run")).to_be_disabled()
            page.keyboard.press("Control+Enter")
        finally:
            release.set()
        expect(page.locator("#compile-error")
               ).to_have_text("generation failed")
        page.click("#dismiss-error")
    expect(page.locator("#status")).to_contain_text("未保存")
    expect(page.locator("#run")).to_be_enabled()
    assert (folder / "diagram.json").read_bytes() == previous
    page.route("**/api/projects/compile",
               lambda route: route.fulfill(status=422, json={"error": "warmup failed"}))
    page.click("#compile")
    expect(page.locator("#compile-error")).to_have_text("warmup failed")
    page.click("#dismiss-error")
    expect(page.locator("#status")).to_have_text("保存済み")
    expect(page.locator("#compile")).to_be_enabled()
    assert json.loads((folder / "diagram.json").read_bytes()
                      )["settings"]["end_time"] == 0.002
    assert not (folder / "result.npz").exists()


def test_cancel_compile_preserves_the_last_save_request_and_newer_edits(page, server):
    load_rc(page)
    pending = []
    page.route("**/api/projects/compile", pending.append)
    page.route("**/api/projects/cancel",
               lambda route: route.fulfill(json={"cancelled": True}))
    page.keyboard.press("Control+b")
    folder = server[0] / "compile-cancel"
    page.fill("#dirname", folder.name)
    with page.expect_request("**/api/projects/compile") as build:
        page.click("#submit")
    expect(page.locator("#compile")).to_have_attribute("aria-busy", "true")
    expect(page.locator("#run")).to_be_disabled()
    expect(page.locator("#cancel-run")).to_be_visible()
    page.keyboard.press("Control+b")
    page.keyboard.press("Control+Enter")

    duration = page.locator("[data-setting=end_time]")
    duration.fill("0.01")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("コンパイル中・保存待ち")
    duration.fill("0.02")
    duration.press("Enter")
    with page.expect_response("**/api/projects/cancel") as cancel:
        page.click("#cancel-run")
    assert cancel.value.request.post_data_json == {
        "path": folder.name, "runId": build.value.post_data_json["runId"]}
    route, = pending
    route.fulfill(json={"cancelled": True})
    expect(page.locator("#toast")).to_contain_text("コンパイルをキャンセル")
    expect(page.locator("#status")).to_contain_text("未保存")
    expect(page.locator("#run-meter")).to_be_hidden()
    expect(page.locator("#run")).to_be_enabled()
    expect(page.locator("#compile")).to_be_enabled()
    expect(duration).to_have_value("0.02")
    assert json.loads((folder / "diagram.json").read_bytes()
                      )["settings"]["end_time"] == 0.01
    assert not (folder / "result.npz").exists()


def test_compile_is_disabled_during_a_run(page):
    load_rc(page)
    pending = []
    page.route("**/api/projects/run", pending.append)
    page.click("#run")
    page.fill("#dirname", "compile-during-run")
    with page.expect_request("**/api/projects/run"):
        page.click("#submit")
    expect(page.locator("#compile")).to_be_disabled()
    page.keyboard.press("Control+b")
    expect(page.locator("#status")).to_have_text("実行中…")
    run, = pending
    run.fulfill(json={"cancelled": True})
    expect(page.locator("#compile")).to_be_enabled()
    expect(page.locator("#status")).to_have_text("保存済み")
