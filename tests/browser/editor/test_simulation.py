"""Simulation execution, progress and errors from the editor."""

import json
from threading import Event

import numpy as np
import pytest

from src.python_modelica import ProjectStore, projects
from src.python_modelica.simulations import cpp_build
from tests.browser.editor.helpers import MODULE, generated_parameters, load_rc, switch_language
from tests.browser.helpers import choose_example, expect, file_command


@pytest.mark.parametrize("accelerator, label", [("numba", "アクセラレータ（Numba）"), ("cpp", "アクセラレータ（C++）")])
def test_simulation_mode_round_trip(page, server, accelerator, label):
    load_rc(page)
    mode = page.get_by_label("シミュレーションモード")
    expect(mode).to_have_value("normal")
    expect(mode.locator("option")).to_have_text(
        ["ノーマル", "アクセラレータ（Numba）", "アクセラレータ（C++）"])
    mode.select_option(label=label)
    page.keyboard.press("Control+z")
    expect(mode).to_have_value("normal")
    page.keyboard.press("Control+y")
    expect(mode).to_have_value(accelerator)
    page.locator("[data-setting=solver_type]").select_option("variable")
    page.locator("[data-setting=solver]").select_option("radau")
    expect(mode).to_have_value(accelerator)

    page.keyboard.press("Control+s")
    name = "simulation-mode-" + accelerator
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    path = server[0] / name / "diagram.json"
    settings = json.loads(path.read_bytes())["settings"]
    assert settings["simulation_mode"] == accelerator
    assert settings["solver"] == "radau"

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text=name).click()
    page.click("#submit")
    expect(mode).to_have_value(accelerator)
    switch_language(page, "en")
    mode = page.get_by_label("Simulation mode")
    expect(mode.locator("option")).to_have_text(
        ["Normal", "Accelerator (Numba)", "Accelerator (C++)"])
    expect(mode).to_have_value(accelerator)
    mode.select_option(label="Normal")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("Saved")
    assert json.loads(path.read_bytes())["settings"] == dict(
        settings, simulation_mode="normal")


@pytest.mark.parametrize("embedded", [False, True], ids=["checkout", "packaged"])
def test_cpp_library_warning_rechecks_without_reloading(page, tmp_path, monkeypatch, embedded):
    names = ("base_utility_cpp", "python_math_to_cpp", "python_numpy_to_cpp")
    for name in names:
        (tmp_path / name).mkdir()
    monkeypatch.setattr(cpp_build, "EXTERNAL_LIBRARIES", tmp_path)
    monkeypatch.setattr(cpp_build, "EMBEDDED", embedded)
    mode = page.locator("[data-setting=simulation_mode]")
    warning = page.locator("#cpp-warning")
    expect(warning).to_be_hidden()
    mode.select_option("cpp")
    expect(warning).to_contain_text(
        "Windows 版の配布ファイルをもう一度展開" if embedded else "git submodule update --init")
    for name in names:
        expect(warning).to_contain_text(name)
    mode.select_option("numba")
    expect(warning).to_be_hidden()
    page.keyboard.press("Control+z")
    expect(mode).to_have_value("cpp")
    expect(warning).to_contain_text("ライブラリ" if embedded else "サブモジュール")
    switch_language(page, "en")
    expect(warning).to_contain_text(
        "Extract the Windows distribution again." if embedded else "submodules")

    for file in cpp_build._REQUIRED_FILES:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).touch()
    warning.get_by_role("button", name="Check again").click()
    expect(warning).to_be_hidden()
    expect(mode).to_have_value("cpp")


def test_domain_sample_times_validate_and_round_trip(page, server):
    load_rc(page)
    mode = page.get_by_label("サンプル時間の指定")
    fields = page.locator("#inspector [data-domain-step]")
    base = page.locator("[data-setting=time_step]")
    motion = page.locator("[data-domain-step=multibody]")
    liquid = page.locator("[data-domain-step=thermalLiquid]")
    expect(mode.locator("option")).to_have_text(["一括", "ドメイン別"])
    expect(fields).to_have_count(0)
    mode.select_option(label="ドメイン別")
    domains = ["electrical", "threePhase", "thermal", "translational", "rotational", "multibody",
               "isothermalLiquid", "thermalLiquid", "twoPhaseFluid", "gas"]
    expect(fields).to_have_count(len(domains))
    for domain in domains:
        expect(page.locator(
            f"[data-domain-step={domain}]")).to_have_value("0.001")

    for value in ("0", "-0.001", "0.0015"):
        motion.fill(value)
        page.keyboard.press("Control+s")
        expect(page.locator("#toast")).to_contain_text("正の整数倍")
        expect(page.locator("#dialog")).to_be_hidden()
    motion.fill("0.003")
    motion.press("Enter")
    base.fill("0.002")
    base.press("Enter")
    expect(base).to_have_attribute("data-error", "editor.invalid.domainStep")
    base.fill("0.0005")
    base.press("Enter")
    expect(page.locator("[data-domain-step=electrical]")
           ).to_have_value("0.0005")
    expect(motion).to_have_value("0.003")
    liquid.fill("0.002")
    liquid.press("Enter")
    page.locator("[data-setting=solver_type]").select_option("variable")
    expect(motion).to_have_value("0.003")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "domain-steps")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    path = server[0] / "domain-steps/diagram.json"
    settings = json.loads(path.read_bytes())["settings"]
    assert settings["domain_time_steps"] == dict.fromkeys(
        domains, .0005) | {"multibody": .003, "thermalLiquid": .002}

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="domain-steps").click()
    page.click("#submit")
    expect(motion).to_have_value("0.003")
    expect(liquid).to_have_value("0.002")
    switch_language(page, "en")
    mode = page.get_by_label("Sampling mode")
    expect(mode.locator("option")).to_have_text(["Uniform", "Per domain"])
    mode.select_option(label="Uniform")
    expect(fields).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(motion).to_have_value("0.003")
    page.keyboard.press("Control+y")
    expect(fields).to_have_count(0)
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("Saved")
    assert "domain_time_steps" not in json.loads(path.read_bytes())["settings"]


def test_variable_solver_controls_round_trip_and_run(page, server):
    load_rc(page)
    mode = page.locator("[data-setting=solver_type]")
    solver = page.locator("[data-setting=solver]")
    maximum = page.locator("[data-setting=max_step]")
    interval = page.locator("[data-setting=output_interval]")
    expect(mode).to_have_value("fixed")
    expect(maximum).to_have_count(0)
    expect(interval).to_have_count(0)
    expect(solver).to_have_value("rk4")
    mode.select_option(label="可変")
    expect(solver).to_have_value("rk45")
    expect(solver.locator("option")).to_have_text(["RK45", "Radau"])
    expect(maximum).to_have_value("0.001")
    expect(interval).to_have_value("0.001")
    # End time + 3 options.
    expect(page.locator("#inspector section").first.locator(
        "input")).to_have_count(4)
    solver.select_option("radau")
    page.fill("[data-setting=end_time]", ".025")
    interval.fill(".01")
    maximum.fill("0")
    page.keyboard.press("Control+s")
    expect(page.locator("#toast")).to_contain_text("0 より大きく")
    expect(page.locator("#dialog")).not_to_be_visible()
    maximum.fill(".002")
    page.fill("[data-setting=rtol]", "1e-8")
    page.fill("[data-setting=atol]", "1e-11")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "variable-rc")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "variable-rc"
    saved = json.loads((folder / "diagram.json").read_bytes())
    assert saved["settings"] == dict(solver="radau", simulation_mode="normal", time_step=.001, end_time=.025,
                                     output_interval=.01, max_step=.002, rtol=1e-8, atol=1e-11)
    file_command(page, "close")
    page.keyboard.press("Control+o")
    page.locator("#folders button", has_text="variable-rc").click()
    page.click("#submit")
    expect(mode).to_have_value("variable")
    expect(solver).to_have_value("radau")
    page.click("#run")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], [0, .01, .02, .025])
        np.testing.assert_allclose(
            result["C1_v"], 12 * (1 - np.exp(-result["time"] / .01)))
    switch_language(page, "en")
    expect(page.get_by_label("Maximum step size")).to_have_value("0.002")
    expect(page.get_by_label("Base period")).to_have_value("0.001")
    expect(page.get_by_label("Output interval")).to_have_value("0.01")
    mode.select_option(label="Fixed")
    expect(maximum).to_have_count(0)
    expect(interval).to_have_count(0)
    expect(solver).to_have_value("rk4")
    page.keyboard.press("Control+z")
    expect(solver).to_have_value("radau")
    expect(maximum).to_have_value("0.002")
    expect(interval).to_have_value("0.01")


def test_variable_log_interval_is_independent_of_base_and_control_periods(page, server):
    choose_example(page, "rotary_inverted_pendulum")
    interval = page.get_by_label("出力間隔")
    base = page.get_by_label("基準周期")
    period = page.get_by_label("制御周期")
    expect(interval).to_have_value("0.0025")
    interval.fill("0")
    interval.press("Enter")
    expect(interval).to_have_attribute(
        "data-error", "editor.invalid.outputInterval")
    interval.fill("0.0017")
    interval.press("Enter")
    expect(base).to_have_value("0.001")
    expect(period).to_have_value("0.005")
    expect(page.locator("[data-setting=max_step]")).to_have_value("0.002")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "sampling")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "sampling"
    settings = json.loads((folder / "diagram.json").read_bytes())["settings"]
    assert settings["time_step"] == .001
    assert settings["controller_time_step"] == .005
    assert settings["output_interval"] == .0017
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="sampling").click()
    page.click("#submit")
    expect(interval).to_have_value("0.0017")
    expect(base).to_have_value("0.001")
    expect(period).to_have_value("0.005")
    base.fill("0.0005")
    base.press("Enter")
    expect(interval).to_have_value("0.0017")


@pytest.mark.parametrize("case", ["saved", "edited", "edited-after-run", "failed"])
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

    def delayed_render(diagram, *, project_name, meshes):
        started.set()
        if not release.wait(timeout=15):
            raise TimeoutError("Timed out waiting to release project save")
        if case == "failed":
            raise ValueError("generation failed")
        return render(diagram, project_name=project_name, meshes=meshes)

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
                if case == "edited-after-run":
                    page.fill("[data-param=V]", "9")
                    page.press("[data-param=V]", "Enter")
                # Repeated requests must coalesce.
                page.keyboard.press("Control+Enter")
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

    if case == "edited-after-run":
        expect(status).to_contain_text("未保存", timeout=15000)
        expect(page.locator("[data-param=V]")).to_have_value("9")
    else:
        expect(status).to_contain_text("実行完了", timeout=15000)
    expect(run).to_be_enabled()
    latest = ProjectStore(server[0]).load(name)
    voltage = 9 if case == "edited" else 7
    source = next(b for b in latest["diagram"]["blocks"] if b["name"] == "V1")
    assert source["parameters"]["V"] == voltage
    assert saved.value.json(
    )["revision"] != saved.value.request.post_data_json["revision"]
    if case == "edited":
        assert latest["revision"] != saved.value.json()["revision"]
    saves = [("save", 200)] * (2 if case == "edited" else 1)
    run_id = events[-1][1]["runId"]
    assert isinstance(run_id, str) and run_id
    assert events == saves + \
        [("run", {"path": name, "revision": latest["revision"], "runId": run_id})]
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
    marker = "        # <<< 制御処理"
    assert marker in source
    delay = "        from time import sleep\n        sleep(0.1)\n"
    script.write_text(source.replace(marker, delay + marker), encoding="utf-8")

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


def test_cancel_running_simulation_keeps_previous_result_and_allows_rerun(page, server):
    load_rc(page)
    run = page.locator("#run")
    cancel = page.locator("footer #run-meter #cancel-run")
    status = page.locator("footer #status")
    page.fill("[data-setting=end_time]", "0.001")
    page.click('#canvas [data-id="R1"]')
    page.check('input[data-read="v"]')
    run.click()
    page.fill("#dirname", "実行キャンセル")
    page.click("#submit")
    expect(status).to_contain_text("実行完了", timeout=15000)
    expect(cancel).to_be_hidden()
    duration = page.locator("footer #last-run-time")
    expect(duration).to_be_visible()
    previous_time = duration.inner_text()
    folder = server[0] / "実行キャンセル"
    archive = folder / "result.npz"
    previous = archive.read_bytes()

    # Publish the initial progress sample, then block inside a real controller step.
    script = folder / "controller.py"
    source = script.read_text(encoding="utf-8")
    delay = "        if time > 0:\n            from time import sleep\n            sleep(15)\n"
    marker = "        # <<< 制御処理"
    script.write_text(source.replace(marker, delay + marker), encoding="utf-8")
    run.click()
    expect(cancel).to_be_visible()
    expect(cancel).to_have_text("キャンセル")
    expect(page.locator("#run-percent")).to_have_text("0%", timeout=10000)
    cancel.click()
    expect(run).to_be_enabled(timeout=5000)
    expect(page.locator("#run-meter")).to_be_hidden()
    expect(page.locator("#dialog")).to_be_hidden()
    expect(status).not_to_contain_text("実行完了")
    expect(duration).to_have_text(previous_time)
    assert archive.read_bytes() == previous

    script.write_text(source, encoding="utf-8")
    page.click('#canvas [data-id="V1"]')
    page.fill("[data-param=V]", "7")
    run.click()
    expect(status).to_contain_text("実行完了", timeout=15000)
    with np.load(archive, allow_pickle=False) as result:
        np.testing.assert_allclose(result["V1_v"], 7)


def test_run_saves_then_executes_and_reports_python_errors(page, server, monkeypatch):
    load_rc(page)
    run = page.locator('[data-action="run"]')
    status = page.locator("footer #status")
    duration = page.locator("footer #last-run-time")
    expect(duration).to_be_hidden()
    # Include the exact one-second boundary without relying on runner speed.
    clock = iter([10., 11., 20., 23.25, 30.])
    monkeypatch.setattr(projects, "perf_counter", lambda: next(clock))
    page.fill("[data-setting=end_time]", "0.002")
    run.click()
    page.fill("#dirname", "実行テスト")
    page.click("#submit")
    expect(status).to_contain_text("実行完了", timeout=15000)
    expect(duration).to_have_text("前回処理時間: 1秒以下")
    expect(duration).to_be_visible()
    assert status.bounding_box()["x"] < duration.bounding_box(
    )["x"] < page.locator("#block-count").bounding_box()["x"]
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
    expect(duration).to_have_text("前回処理時間: 3.25秒")
    switch_language(page, "en")
    expect(duration).to_have_text("Last run: 3.25 s")
    switch_language(page, "ja")
    assert all(script.is_file() for script in scripts)
    assert json.loads((folder / "diagram.json").read_bytes()
                      )["settings"]["end_time"] == 0.001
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
    expect(duration).to_have_text("前回処理時間: 3.25秒")
    assert archive.read_bytes() == before
    page.click("#dismiss-error")
    expect(run).to_be_enabled()
    file_command(page, "close")
    expect(run).to_be_disabled()
    expect(duration).to_be_hidden()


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
