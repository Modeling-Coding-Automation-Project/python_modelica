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


def test_mechanical_velocity_and_incompatible_domains_are_named_in_both_languages():
    # The electrical and translational domains share the variable name v.
    diagram = circuit("M1", "J1", wires=[("M1.p", "J1.p")])
    for code, velocity, domains in [
        ("ja", "M1 の初期速度", "回転運動端子と並進運動端子"),
        ("en", "initial velocity of M1", "Rotational and Translational"),
    ]:
        with use_language(code):
            diagram["blocks"][0]["initial"] = {"v": "bad"}
            with pytest.raises(ValueError, match=velocity):
                validate_diagram(diagram)
            del diagram["blocks"][0]["initial"]
            with pytest.raises(ValueError, match=domains):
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
        assert block in editor.post(
            "/api/validate", json=invalid).json["error"]
        assert command in editor.post("/api/commands", json={}).json["error"]
        assert result in viewer.get("/api/results/data").json["error"]


def test_body_shape_error_names_the_box_in_both_languages():
    diagram = circuit("Body1")
    diagram["blocks"][0]["parameters"]["shape"] = 4
    for code, label in [("ja", "直方体"), ("en", "box")]:
        with use_language(code), pytest.raises(ValueError, match=rf"{label} \(0\)"):
            validate_diagram(diagram)


def test_duty_error_identifies_the_generator_and_range(editor):
    diagram = circuit("Pulse1")
    diagram["blocks"][0]["parameters"]["duty"] = 50
    for code, message in [("ja", "0 以上 1 以下"), ("en", "between 0 and 1 inclusive")]:
        editor.set_cookie(COOKIE, code)
        response = editor.post("/api/validate", json=diagram)
        assert response.status_code == 400
        assert all(term in response.json["error"]
                   for term in ("Pulse1", "duty", message))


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
    saved = editor.post(
        "/api/projects", json={"parent": "", "name": "demo", "diagram": diagram}).json
    message = "利用者のメッセージ {R1_R}"
    (tmp_path / "demo/controller.py").write_text(
        f"class Controller:\n    def step(self, time, R1_R):\n        raise ValueError({message!r})\n",
        encoding="utf-8")
    editor.set_cookie(COOKIE, "en")
    response = editor.post("/api/projects/run", json=saved)
    assert response.status_code == 422
    assert response.json["error"] == "Simulation failed. " + message


def test_thermal_liquid_preview_reports_invalid_temperature_and_fraction(editor):
    url = "/api/thermal-liquid/properties"
    for lang, temperature, concentration in [("ja", "温度", "濃度"), ("en", "temperature", "concentration")]:
        editor.set_cookie(COOKIE, lang)
        for inputs, message in [
            ({"temperature": 100}, temperature), ({
                "concentration": .65}, concentration),
            ({"concentration": None}, concentration),
        ]:
            result = editor.post(
                url, json={"fluid": "Glycerol", "temperature": 293.15} | inputs)
            assert result.status_code == 400
            assert message in result.json["error"]
    warm = editor.post(
        url, json={"fluid": "Water", "temperature": 383.15}).json
    assert warm["minPressure"] > 101325
    assert warm["density"] == pytest.approx(950.95, rel=.001)


def test_isothermal_preview_uses_absolute_pressure_and_validates_settings(editor):
    url = "/api/isothermal-liquid/properties"
    config = {"fluid": "Water",
              "atmospheric_pressure": 95000, "air_fraction": 0}
    preview = editor.post(url, json={"config": config, "pressure": 95000})
    assert preview.status_code == 200
    assert preview.json["density"] == 998.21
    for lang, message in [("ja", "絶対圧力"), ("en", "absolute")]:
        editor.set_cookie(COOKIE, lang)
        failure = editor.post(url, json={"config": config, "pressure": 0})
        assert failure.status_code == 400
        assert message in failure.json["error"]
    for invalid in [None, {"fluid": "Water", "air_fraction": 2}, {"fluid": "Missing"}]:
        assert editor.post(
            url, json={"config": invalid, "pressure": 95000}).status_code == 400
        data = circuit("Chamber1")
        data["settings"]["isothermal_liquid"] = invalid
        assert editor.post("/api/validate", json=data).status_code == 400
