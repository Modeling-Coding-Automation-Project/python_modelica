"""Save the same project's view settings from any of the three windows."""

import json
import math

from src.python_modelica.projects import ProjectStore
from tests.browser.helpers import expect, file_command
from tests.browser.viewer.helpers import signal
from tests.support.circuits import circuit


def body_project(root, path):
    store = ProjectStore(root)
    diagram = circuit("Body1")
    diagram["settings"].update(time_step=.01, end_time=.02)
    project = store.create("", path, diagram)
    store.run(path, project["revision"])
    return root / path / "diagram.json"


def save_editor(page):
    with page.expect_response(lambda r: r.url.endswith("/api/projects") and r.request.method == "PUT") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.ok
    expect(page.locator("#status")).to_contain_text("保存済み")


def selected_signals(diagram):
    return [s["key"] for s in diagram["waveforms"]["sheets"][0]["selected"]]


def test_editor_mechanism_and_waveform_saves_share_view_settings(page, server):
    root, _, results, mechanism = server
    path = "shared-views"
    file = body_project(root, path)
    file_command(page, "open")
    page.locator("#folders button", has_text=path).dblclick()
    expect(page.locator("#dialog")).to_be_hidden()
    viewer = page.context.new_page()
    viewer.goto(results + "?path=" + path)
    camera = page.context.new_page()
    camera.goto(mechanism + "?path=" + path)
    expect(camera.locator("#save-camera")).to_be_enabled()
    camera.click("#look-y")
    signal(viewer, "Body1_z").check()
    viewer.locator("#tabs button[aria-pressed]").dblclick()
    viewer.fill("#tabs input", "高さ")
    viewer.press("#tabs input", "Enter")
    save_editor(page)
    data = json.loads(file.read_bytes())
    assert data["camera"]["yaw"] == math.pi / 2
    assert selected_signals(data) == ["Body1_z"]
    assert data["waveforms"]["sheets"][0]["name"] == "高さ"

    signal(viewer, "Body1_x").check()
    camera.click("#look-x")
    with camera.expect_response("**/api/mechanism/camera") as saved:
        camera.click("#save-camera")
    assert saved.value.ok
    data = json.loads(file.read_bytes())
    assert data["camera"]["yaw"] == 0
    assert selected_signals(data) == ["Body1_z", "Body1_x"]
    assert data["waveforms"]["sheets"][0]["name"] == "高さ"
    with page.expect_download() as download:
        file_command(page, "export")
    assert json.loads(download.value.path().read_bytes())[
        "waveforms"] == data["waveforms"]
    expect(page.locator("#status")).to_contain_text("保存済み")

    # Even when the camera hasn't moved, the shortcut must save waveform edits.
    signal(viewer, "Body1_z").uncheck()
    with camera.expect_response("**/api/mechanism/camera") as saved:
        camera.keyboard.press("Control+s")
    assert saved.value.ok
    assert selected_signals(json.loads(file.read_bytes())) == ["Body1_x"]

    # A view-only save must neither commit nor discard unsaved model edits.
    page.fill("[data-setting=end_time]", "7")
    page.press("[data-setting=end_time]", "Enter")
    expect(page.locator("#status")).to_contain_text("未保存")
    camera.click("#look-negative-y")
    viewer.click("#side")
    with viewer.expect_response("**/api/results/waveforms") as saved:
        viewer.keyboard.press("Control+s")
    assert saved.value.status == 204
    current = json.loads(file.read_bytes())
    assert current["settings"] == data["settings"]
    assert current["camera"]["yaw"] == -math.pi / 2
    assert current["waveforms"]["sheets"][0]["layout"] == "side"
    expect(page.locator("#status")).to_contain_text("未保存")
    viewer.close()
    camera.close()
    save_editor(page)
    final = json.loads(file.read_bytes())
    assert final["settings"]["end_time"] == 7
    assert final["waveforms"] == current["waveforms"]
    assert final["camera"] == current["camera"]


def test_editor_ignores_waveforms_for_another_project_with_the_same_signals(page, server):
    root, _, results, _ = server
    file = body_project(root, "reference-model")
    other = body_project(root, "comparison-model")
    file_command(page, "open")
    page.locator("#folders button", has_text="reference-model").dblclick()
    expect(page.locator("#dialog")).to_be_hidden()
    viewer = page.context.new_page()
    viewer.goto(results + "?path=reference-model")
    signal(viewer, "Body1_x").check()
    save_editor(page)
    original = json.loads(file.read_bytes())["waveforms"]

    viewer.select_option("#project", "comparison-model")
    expect(signal(viewer, "Body1_x")).not_to_be_checked()
    signal(viewer, "Body1_y").check()
    save_editor(page)
    assert json.loads(file.read_bytes())["waveforms"] == original
    assert "waveforms" not in json.loads(other.read_bytes())
    with viewer.expect_response("**/api/results/waveforms") as saved:
        viewer.click("#save-project")
    assert saved.value.status == 204
    assert json.loads(file.read_bytes())["waveforms"] == original
    assert selected_signals(json.loads(other.read_bytes())) == ["Body1_y"]
    viewer.select_option("#project", "reference-model")
    expect(signal(viewer, "Body1_x")).to_be_checked()
    expect(signal(viewer, "Body1_y")).not_to_be_checked()
