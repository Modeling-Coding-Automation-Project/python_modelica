"""Exercise desktop project commands with a substitute for the OS dialog."""

import json
from threading import Thread
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from werkzeug.serving import make_server

from src.python_modelica.app import build_frontend, create_app
from src.python_modelica.projects import DesktopProjectStore
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS
from tests.browser.helpers import choose_example, expect, file_command


@pytest.fixture(scope="module")
def desktop_server():
    # The desktop package normally contains prebuilt JavaScript.
    build_frontend()
    picker = Mock()

    def move_to_trash(folder):
        trash = folder.parent / "テスト用ゴミ箱"
        trash.mkdir(exist_ok=True)
        folder.rename(trash / folder.name)
        return True

    app = create_app(DesktopProjectStore(
        pick_folder=picker, move_to_trash=move_to_trash))
    with make_server("127.0.0.1", 0, app, threaded=True) as server:
        worker = Thread(target=server.serve_forever, args=(0.05,))
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", picker
        finally:
            server.shutdown()
            worker.join()


@pytest.fixture
def desktop(desktop_server, chromium):
    url, picker = desktop_server
    picker.reset_mock()
    page = chromium.new_page()
    requests = []
    errors = []
    page.on("request", lambda request: requests.append(
        urlsplit(request.url).path))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    yield page, picker
    assert "/api/folders" not in requests
    assert not errors


def test_native_create_save_as_and_reopen(desktop, tmp_path):
    page, picker = desktop
    parent = tmp_path / "作業 & 検証"
    parent.mkdir()
    picker.return_value = parent
    file_command(page, "new")
    expect(page.locator("#path")).to_have_text(parent.as_posix())
    picker.assert_called_once_with("parent")
    expect(page.locator("#folders")).to_have_text("保存先にプロジェクトはありません。")
    page.fill("#dirname", "回路 1")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("回路 1")
    page.click("[data-type=Resistor]")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    picker.assert_called_once_with("parent")
    original = parent / "回路 1"
    assert json.loads((original / "diagram.json").read_bytes()
                      )["blocks"][0]["name"] == "R1"

    picker.return_value = tmp_path
    page.keyboard.press("Control+Shift+s")
    expect(page.locator("#dirname")).to_have_value("回路 1")
    expect(page.locator("#path")).to_have_text(tmp_path.as_posix())
    page.fill("#dirname", "コピー")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("コピー")
    assert (tmp_path / "コピー/diagram.json").is_file()

    picker.return_value = original
    page.keyboard.press("Control+o")
    expect(page.locator("#path")).to_have_text(original.as_posix())
    picker.assert_called_with("open")
    expect(page.locator("#picker")).to_contain_text("Python コード")
    page.click("#cancel")
    expect(page.locator("#project-name")).to_have_text("コピー")
    file_command(page, "open")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("回路 1")
    expect(page.locator("#canvas .block-name")).to_have_text("R1")


def test_desktop_open_can_trash_the_picked_project(desktop, tmp_path):
    page, picker = desktop
    project = tmp_path / "整理する回路"
    project.mkdir()
    empty = dict(version=1, blocks=[], connections=[],
                 settings=DEFAULT_SETTINGS)
    (project / "diagram.json").write_text(json.dumps(empty))
    picker.return_value = project
    file_command(page, "open")
    remove = page.get_by_role("button", name="「整理する回路」を削除")
    remove.click()
    picker.assert_called_once_with("open")
    expect(page.locator("#delete-message")).to_contain_text("ゴミ箱")
    page.click("#cancel-delete")
    expect(page.locator("#submit")).to_be_enabled()
    assert project.is_dir()
    remove.click()
    page.click("#confirm-delete")
    expect(page.locator("#dialog")).not_to_be_visible()
    assert not project.exists()
    assert (tmp_path / "テスト用ゴミ箱/整理する回路/diagram.json").is_file()


@pytest.mark.parametrize("action", ["new", "saveAs"])
def test_desktop_destination_moves_existing_project_to_trash(desktop, tmp_path, action):
    page, picker = desktop
    picker.return_value = tmp_path
    project = tmp_path / "古い回路"
    project.mkdir()
    (project / "diagram.json").write_text(
        '{"version":1,"blocks":[],"connections":[],"settings":{}}')
    (tmp_path / "通常フォルダ").mkdir()
    file_command(page, action)
    expect(page.locator("#folders")).to_contain_text(project.name)
    picker.assert_called_once_with("parent")
    page.fill("#dirname", "新しい回路")
    page.click("#folders .delete-project")
    expect(page.locator("#picker")).to_contain_text("ゴミ箱")
    with page.expect_response("**/api/projects") as response:
        page.click("#confirm-delete")
    assert response.value.ok
    expect(page.locator("#folders")).not_to_contain_text(project.name)
    assert not project.exists()
    assert (tmp_path / "テスト用ゴミ箱/古い回路/diagram.json").is_file()
    expect(page.locator("#dirname")).to_have_value("新しい回路")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("新しい回路")
    assert (tmp_path / "新しい回路/diagram.json").is_file()


def test_cancel_native_picker_then_save_and_run(desktop, tmp_path):
    page, picker = desktop
    choose_example(page)
    picker.return_value = None
    with page.expect_response("**/api/desktop/pick") as response:
        page.keyboard.press("Control+Enter")
    assert response.value.json() == {"path": None}
    expect(page.locator("#dialog")).not_to_be_visible()
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    expect(page.locator("#canvas .block")).to_have_count(8)

    picker.return_value = tmp_path
    page.click("#run")
    expect(page.locator("#submit")).to_have_text("保存して実行")
    page.fill("#dirname", "初回実行")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=20000)
    assert (tmp_path / "初回実行/result.npz").is_file()
