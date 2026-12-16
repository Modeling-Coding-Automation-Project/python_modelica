"""Language selection for Python validation and the simulation subprocess."""

import pytest

from src.python_modelica import app
from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.i18n import COOKIE, use_language
from tests.support.circuits import circuit


@pytest.fixture
def editor(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "build_frontend", lambda: None)
    return app.create_app(tmp_path).test_client()


def test_nested_validation_uses_active_language():
    diagram = circuit("C1")
    diagram["blocks"][0]["initial"] = {"v": "bad", "i": 0}
    with use_language("ja"):
        with use_language("en"), pytest.raises(ValueError, match="initial voltage of C1"):
            validate_diagram(diagram)
        with pytest.raises(ValueError, match="C1 の初期電圧"):
            validate_diagram(diagram)


def test_editor_and_viewer_errors_follow_the_request_cookie(editor, tmp_path):
    viewer = app.create_viewer_app(tmp_path, build=False).test_client()
    for code, block, command, result in (
        ("en", "block name", "view command", "project"),
        ("ja", "ブロック名", "表示コマンド", "プロジェクト"),
    ):
        editor.set_cookie(COOKIE, code)
        viewer.set_cookie(COOKIE, code)
        invalid = circuit("R1")
        invalid["blocks"][0]["name"] = "1R"
        assert block in editor.post("/api/validate", json=invalid).json["error"]
        assert command in editor.post("/api/commands", json={}).json["error"]
        assert result in viewer.get("/api/results/data").json["error"]


def test_ground_error_uses_run_language_even_after_saving_in_another_language(editor):
    floating = circuit("V1", "R1", wires=[("V1.p", "R1.p"), ("V1.n", "R1.n")])
    body = {"parent": "", "name": "回路", "diagram": floating}
    editor.set_cookie(COOKIE, "ja")
    saved = editor.post("/api/projects", json=body).json
    for code, prefix, ground in (("en", "Simulation failed", "ground"),
                                 ("ja", "シミュレーションに失敗", "グラウンド")):
        editor.set_cookie(COOKIE, code)
        response = editor.post("/api/projects/run", json=saved)
        assert response.status_code == 422
        error = response.json["error"]
        assert error.startswith(prefix) and ground in error and "GND" in error


def test_user_controller_error_is_preserved_verbatim(editor, tmp_path):
    diagram = circuit("V1", "R1", "GND1", wires=[
        ("V1.p", "R1.p"), ("V1.n", "R1.n"), ("V1.n", "GND1.p")])
    diagram["blocks"][1]["controller"] = {"read": ["R"]}
    saved = editor.post("/api/projects", json={"parent": "", "name": "demo", "diagram": diagram}).json
    message = "利用者のメッセージ {R1_R}"
    (tmp_path / "demo/controller.py").write_text(
        f"class Controller:\n    def step(self, time, R1_R):\n        raise ValueError({message!r})\n",
        encoding="utf-8")
    editor.set_cookie(COOKIE, "en")
    response = editor.post("/api/projects/run", json=saved)
    assert response.status_code == 422
    assert response.json["error"] == "Simulation failed. " + message
