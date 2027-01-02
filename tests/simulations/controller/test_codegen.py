import inspect
from runpy import run_path

import pytest
from flask import Flask

from src.python_modelica import projects
from src.python_modelica.controller_codegen import extract_controller_code, render_controller
from src.python_modelica.simulations.controller import controller_spec
from tests.support.circuits import series


EMPTY_CONTROLLER = {"log": {}, "simulation": {"end_flag": False}}


def circuit(**options):
    data = series("R1", "C1")
    for block in data["blocks"]:
        if block["name"] in options:
            block["controller"] = options[block["name"]]
    return data


def controller(path):
    return run_path(str(path))["Controller"]()


def contents(folder):
    return {file.name: file.read_bytes() for file in folder.iterdir()}


def test_extract_edited_controller_preserves_source_without_running_it():
    diagram = circuit(V1={"write": ["v"]})
    diagram["controller_code"] = "V1_v = 3"
    source = render_controller(controller_spec(diagram))
    code = ('# 手動で変更\nif time == 0:\n    self.note = """運転\n# <<< 制御処理\n"""\n\n'
            'V1_v = 7\ncontroller["log"]["V"] = V1_v')
    source = source.replace("V1_v = 3", code.replace("\n", "\n        "))
    source = 'raise RuntimeError("do not import")\n' + \
        source + '\n# >>> 制御処理\n'
    assert extract_controller_code(
        "\ufeff" + source.replace("\n", "\r\n")) == code


def test_extract_empty_and_locally_populated_controller_can_be_saved():
    diagram = circuit(V1={"write": ["v"]})
    placeholder = render_controller(controller_spec(diagram))
    assert extract_controller_code(placeholder) == ""
    edited = placeholder.replace(
        "        # <<<", "        V1_v = time\n        # <<<")
    diagram["controller_code"] = extract_controller_code(edited)
    assert diagram["controller_code"] == "V1_v = time"
    spec = controller_spec(diagram)
    updated = render_controller(spec, edited)
    assert updated == render_controller(spec)

    cleared = updated.replace("        V1_v = time\n", "")
    diagram["controller_code"] = extract_controller_code(cleared)
    assert diagram["controller_code"] == ""
    assert render_controller(controller_spec(diagram), cleared) == placeholder
    with pytest.raises(ValueError, match="controller_code"):
        render_controller(controller_spec(diagram),
                          updated.replace("V1_v = time", "V1_v = 7"))


@pytest.mark.parametrize("replacement", ["", "# >>> 制御処理", "# <<< 制御処理\n        # <<< 制御処理",
                                         "# <<< 制御処理\n        if :"])
def test_extract_rejects_missing_duplicate_or_broken_control_section(replacement):
    source = render_controller(controller_spec(circuit(V1={"write": ["v"]})))
    with pytest.raises(ValueError, match="controller.py"):
        extract_controller_code(source.replace("# <<< 制御処理", replacement))


def test_json_controller_code_round_trip_and_execution(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]}, R1={"read": ["i"]})
    diagram["controller_code"] = (
        "        # 電流を積算 {{ literal }}\r\n"
        "        if time == 0:\r\n"
        "            self.total = 0\r\n\r\n"
        "        self.total += R1_i\r\n"
        "        V1_v = self.total\r\n"
    )
    saved = store.create("", "demo", diagram)
    assert store.load("demo")["diagram"] == diagram
    path = tmp_path / "demo/controller.py"
    generated = path.read_bytes()
    assert "# 電流を積算 {{ literal }}" in generated.decode()
    instance = controller(path)
    assert instance.step(0, 3) == (EMPTY_CONTROLLER, 3)
    assert instance.step(0.1, 2) == (EMPTY_CONTROLLER, 5)
    store.save(**saved)
    assert path.read_bytes() == generated

    path.unlink()
    store.save(**saved)
    assert path.read_bytes() == generated


def test_json_controller_code_is_not_evaluated_on_load_or_save(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(R1={"read": ["i"]})
    diagram["controller_code"] = 'raise RuntimeError("only when running")'
    store.create("", "demo", diagram)
    store.save(**store.load("demo"))
    instance = controller(tmp_path / "demo/controller.py")
    with pytest.raises(RuntimeError, match="only when running"):
        instance.step(0, 1)


@pytest.mark.parametrize("code", [None, 1, ["pass"], {}, "if True:", "pass\f\nvalue = 0", "\x00"])
def test_invalid_json_controller_code_cannot_replace_a_project(tmp_path, code):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]})
    saved = store.create("", "demo", diagram)
    before = contents(tmp_path / "demo")
    with pytest.raises(ValueError, match="controller_code"):
        store.save(
            "demo", {**diagram, "controller_code": code}, saved["revision"])
    assert contents(tmp_path / "demo") == before


def test_replacing_generated_json_controller_code_preserves_helpers(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]})
    saved = store.create("", "demo", diagram)
    path = tmp_path / "demo/controller.py"
    source = "import math\n" + path.read_text(encoding="utf-8")
    path.write_bytes(source.replace("\n", "\r\n").encode())
    for code, voltage in [("V1_v = 3", 3), ("V1_v = math.sqrt(16)", 4), ("", 12)]:
        diagram["controller_code"] = code
        saved = store.save("demo", diagram, saved["revision"])
        assert controller(path).step(0) == (EMPTY_CONTROLLER, voltage)
        assert path.read_bytes().startswith(b"import math\r\n")
        assert b"\n" not in path.read_bytes().replace(b"\r\n", b"")


def test_example_with_identical_local_correction_updates_controller_marker(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]})
    diagram["controller_code"] = "V1_v = 3"
    saved = store.create("", "demo", diagram)
    path = tmp_path / "demo/controller.py"
    edited = path.read_bytes().replace(b"V1_v = 3", b"V1_v = 4")
    path.write_bytes(edited)

    diagram["controller_code"] = "V1_v = 4"
    saved = store.save("demo", diagram, saved["revision"])
    assert controller(path).step(0) == (EMPTY_CONTROLLER, 4)
    # A later example can now replace the unedited, synchronized block.
    diagram["controller_code"] = "V1_v = 5"
    store.save("demo", diagram, saved["revision"])
    assert controller(path).step(0) == (EMPTY_CONTROLLER, 5)


def test_json_controller_code_conflict_protects_local_edits_and_allows_save_as(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]})
    diagram["controller_code"] = "V1_v = 3"
    saved = store.create("", "demo", diagram)
    path = tmp_path / "demo/controller.py"
    path.write_bytes(path.read_bytes().replace(b"V1_v = 3", b"V1_v = 4"))
    diagram.update(circuit(V1={"write": ["v"]}, R1={"read": ["i"]}))
    saved = store.save("demo", diagram, saved["revision"])
    assert controller(path).step(0, 0) == (EMPTY_CONTROLLER, 4)
    store.create("", "copy", diagram, source_path="demo")
    assert controller(tmp_path / "copy/controller.py").step(0,
                                                            0) == (EMPTY_CONTROLLER, 4)

    before = contents(path.parent)
    diagram["controller_code"] = "V1_v = 5"
    with pytest.raises(ValueError, match="controller_code"):
        store.save("demo", diagram, saved["revision"])
    store.create("", "replacement", diagram, source_path="demo")
    assert controller(
        tmp_path / "replacement/controller.py").step(0, 0) == (EMPTY_CONTROLLER, 5)
    assert contents(path.parent) == before


def test_generated_defaults_argument_order_and_return_shape(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]}, R1={"read": ["i", "R"], "write": ["R"]},
                      C1={"read": ["v"]})
    saved = store.create("", "demo", diagram)
    path = tmp_path / "demo/controller.py"
    step = controller(path).step
    assert list(inspect.signature(step).parameters) == [
        "time", "R1_i", "R1_R", "C1_v"]
    assert step(0, 0, 7, 0) == (EMPTY_CONTROLLER, 12, 7)
    assert "R1_R =" not in path.read_text()

    diagram = circuit(V1={"write": ["v"]})
    diagram["blocks"][0]["parameters"]["V"] = 3
    saved = store.save("demo", diagram, saved["revision"])
    assert controller(path).step(0) == (EMPTY_CONTROLLER, 3)
    assert path.read_text().count("V1_v =") == 1
    store.save("demo", circuit(C1={"read": ["v"]}), saved["revision"])
    assert controller(path).step(0, 2) == EMPTY_CONTROLLER
    assert "V1_v" not in path.read_text()


def test_step_returns_fresh_controller_without_write_targets(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(R1={"read": ["i"]})
    diagram["controller_code"] = (
        'if time == 0:\n'
        '    controller["log"]["current"] = R1_i\n'
        '    controller["simulation"]["end_flag"] = True'
    )
    store.create("", "demo", diagram)
    step = controller(tmp_path / "demo/controller.py").step
    first = step(0, 12)
    assert step(.01, 5) == EMPTY_CONTROLLER
    assert first == {"log": {"current": 12}, "simulation": {"end_flag": True}}


@pytest.mark.parametrize("wrap", ["", "\n            "])
def test_old_controller_initializer_is_replaced_once_after_formatting(wrap):
    spec = controller_spec(circuit(V1={"write": ["v"]}))
    old = '''"""Python Modelica controller.py"""

class Controller:
    def step(self, time):
        controller = {"log": {}, "simulation": {
            "end_flag": False}}  # 自動生成 9f17322e311c
        V1_v = time
'''.replace('\n            "end_flag"', wrap + '"end_flag"')
    updated = render_controller(spec, old)
    assert updated.count("controller = ") == 1
    assert "V1_v = time" in updated
    assert render_controller(spec, updated) == updated
    # An edited default belongs to the user even if its old tag is still present.
    edited = old.replace("False", "True")
    assert '"end_flag": True' in render_controller(spec, edited)


def test_updating_legacy_controller_adds_alias_once_and_preserves_local_edits(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]})
    saved = store.create("", "demo", diagram)
    path = tmp_path / "demo/controller.py"
    path.write_text('''"""Python Modelica controller.py"""

class Controller:
    def step(self, time):
        V1_v = 12.0  # 自動生成 72cde8845072
        # >>> 制御処理
        V1_v = 6 + time
        controller_log["command"] = V1_v
        # <<< 制御処理
        return V1_v  # 自動生成 df7eb57e74dd
''', encoding="utf-8")
    saved = store.save(**saved)
    updated = path.read_text(encoding="utf-8")
    assert updated.count('controller_log = controller["log"]') == 1
    assert updated.index("controller = ") < updated.index(
        "controller_log = ") < updated.index("V1_v = 12.0")
    assert controller(path).step(.5) == (
        {"log": {"command": 6.5}, "simulation": {"end_flag": False}}, 6.5)
    store.save(**saved)
    assert path.read_text(encoding="utf-8") == updated


def test_legacy_json_log_is_preserved_only_while_needed(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = circuit(V1={"write": ["v"]})
    diagram["controller_code"] = 'controller_log["v"] = time'
    saved = store.create("", "demo", diagram)
    path = tmp_path / "demo/controller.py"
    assert controller(path).step(.5) == (
        {"log": {"v": .5}, "simulation": {"end_flag": False}}, 12)

    old = '''"""Python Modelica controller.py"""

class Controller:
    # 波形に残す数値は step の呼び出しごとに controller_log["変数名"] に代入してください。
    def step(self, time):
        controller_log = {}  # 自動生成 e293091f3324
        V1_v = 12.0  # 自動生成 72cde8845072
        # >>> 制御処理  # 自動生成 6373d440603d
        controller_log["v"] = time
        # <<< 制御処理
        return controller_log, V1_v  # 自動生成 8a473e64e207
'''
    path.write_bytes(old.replace("\n", "\r\n").encode("utf-8-sig"))
    saved = store.save(**saved)
    assert controller(path).step(.5) == (
        {"log": {"v": .5}, "simulation": {"end_flag": False}}, 12)
    assert store.load("demo")["diagram"] == diagram
    diagram["controller_code"] = 'controller_log = {"v": time * 3}'
    saved = store.save("demo", diagram, saved["revision"])
    generated = path.read_bytes()
    assert controller(path).step(.5) == (
        {"log": {"v": 1.5}, "simulation": {"end_flag": False}}, 12)
    saved = store.save(**saved)
    assert path.read_bytes() == generated
    diagram["controller_code"] = 'controller["log"]["v"] = time * 2'
    store.save("demo", diagram, saved["revision"])
    updated = path.read_bytes()
    assert updated.startswith(
        b"\xef\xbb\xbf") and b"\n" not in updated.replace(b"\r\n", b"")
    assert b"controller_log" not in updated
    assert controller(path).step(.5) == (
        {"log": {"v": 1}, "simulation": {"end_flag": False}}, 12)


def test_multiline_signature_preserves_processing(tmp_path):
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit(
        V1={"write": ["v"]}, R1={"read": ["R"]}))
    path = tmp_path / "demo/controller.py"
    source = path.read_text().replace(
        "self, time, R1_R", "\n        self, time,\n        R1_R,\n    ")
    path.write_text(source.replace("        # <<<",
                    "        V1_v = R1_R / 10\n        # <<<"))
    store.save("demo", circuit(V1={"write": ["v"]}, R1={
               "read": ["R", "v"]}), saved["revision"])
    assert controller(path).step(0, 80, 0) == (EMPTY_CONTROLLER, 8)


def test_private_signal_names_cannot_silently_alias(tmp_path):
    diagram = circuit(V1={"write": ["v"]}, C1={"read": ["v"]})
    diagram["blocks"][0]["name"] = "__signal"
    diagram["blocks"][3]["name"] = "_Controller__signal"
    with pytest.raises(ValueError, match="重複"):
        projects.ProjectStore(tmp_path).create("", "demo", diagram)


def test_keep_user_source_and_state_when_interface_changes(tmp_path):
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit(V1={"write": ["v"]}))
    path = tmp_path / "demo/controller.py"
    helpers = '''    def __init__(self):
        self.count = 0

    def sample(self, time):
        return floor(100 * time)

'''
    logic = '''        # 制御メモ
        self.note = """return V1_v
        # <<< 制御処理
        """
        self.count += 1
        V1_v = 5 if time < 0.01 else self.sample(time)
'''
    source = "from math import floor\n" + path.read_text().replace("    def step",
                                                                   helpers + "    def step")
    source = source.replace("        # <<<", logic +
                            "        # <<<") + "\n# 末尾のコメント\n"
    path.write_bytes(source.replace("\n", "\r\n").encode())
    diagram = circuit(V1={"write": ["v"]}, R1={"read": ["R"], "write": ["R"]})
    saved = store.save("demo", diagram, saved["revision"])
    updated = path.read_bytes()
    assert b"\n" not in updated.replace(b"\r\n", b"")
    for part in ("from math import floor", helpers, logic, "# 末尾のコメント"):
        assert part in path.read_text()
    instance = controller(path)
    assert instance.step(0, 17) == (EMPTY_CONTROLLER, 5, 17)
    assert instance.step(0.125, 19) == (EMPTY_CONTROLLER, 12, 19)
    assert instance.count == 2
    store.save(**saved)
    assert path.read_bytes() == updated


@pytest.mark.parametrize("ending", ["", "        return V1_v * 2\n"])
def test_replace_whole_method_body(tmp_path, ending):
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit(V1={"write": ["v"]}))
    path = tmp_path / "demo/controller.py"
    body = '        """User method."""\n        V1_v = 5 if time < 0.01 else 0\n' + ending
    path.write_text(path.read_text().split("        controller =")[0] + body)
    diagram = circuit(V1={"write": ["v"]}, C1={"read": ["v"]})
    store.save("demo", diagram, saved["revision"])
    step = controller(path).step
    assert step.__doc__ == "User method."
    assert step(0, 3) == (10 if ending else (EMPTY_CONTROLLER, 5))
    assert step(1, 3) == (0 if ending else (EMPTY_CONTROLLER, 0))
    assert body.split("\n", 1)[1] in path.read_text()


def test_disabling_retains_source_and_saving_never_executes_it(tmp_path):
    store = projects.ProjectStore(tmp_path)
    active = circuit(V1={"write": ["v"]})
    saved = store.create("", "demo", circuit())
    path = tmp_path / "demo/controller.py"
    assert not path.exists()
    saved = store.save("demo", active, saved["revision"])
    edited = 'raise RuntimeError("do not import")\n' + \
        path.read_text().replace("V1_v = 12.0", "V1_v = 9")
    path.write_text(edited)
    disabled = store.save("demo", circuit(), saved["revision"])
    assert path.read_text() == edited
    store.save("demo", active, disabled["revision"])
    assert "V1_v = 9" in path.read_text()
    path.unlink()
    store.load("demo")
    assert not path.exists()


def test_save_as_reuses_logic_in_nested_project(tmp_path):
    app = Flask(__name__)
    app.register_blueprint(projects.create_projects_blueprint(tmp_path))
    client = app.test_client()
    (tmp_path / "lab").mkdir()
    body = {"parent": "lab", "name": "回路",
            "diagram": circuit(V1={"write": ["v"]})}
    original = client.post("/api/projects", json=body).json
    path = tmp_path / "lab/回路/controller.py"
    edited = path.read_text().replace(
        "        return", "        V1_v = 7\n        return")
    path.write_text(edited)
    body.update(name="copy", sourcePath=original["path"],
                diagram=circuit(V1={"write": ["v"]}, C1={"read": ["v"]}))
    assert client.post("/api/projects", json=body).status_code == 201
    assert controller(tmp_path / "lab/copy/controller.py").step(0,
                                                                0) == (EMPTY_CONTROLLER, 7)
    assert path.read_text() == edited
    body.update(name="invalid", sourcePath="../outside")
    assert client.post("/api/projects", json=body).status_code == 400
    assert not (tmp_path / "lab/invalid").exists()


@pytest.mark.parametrize("bad", [
    b"\xff", b"class Controller:\n    def step(self, time):\n        return 9\n",
    b'"""Python Modelica controller.py"""\nclass Controller: pass\n',
    b'"""Python Modelica controller.py"""\nclass Controller:\n    def step(self, time):\n',
])
def test_never_overwrite_unrecognized_controller(tmp_path, bad):
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit())
    folder = tmp_path / "demo"
    (folder / "controller.py").write_bytes(bad)
    before = contents(folder)
    with pytest.raises(ValueError, match="controller.py"):
        store.save("demo", circuit(V1={"write": ["v"]}), saved["revision"])
    assert contents(folder) == before


def test_controller_symlinks_and_directories_are_rejected(tmp_path):
    store = projects.ProjectStore(tmp_path / "work")
    diagram = circuit(V1={"write": ["v"]})
    saved = store.create("", "demo", diagram)
    path = tmp_path / "work/demo/controller.py"
    outside = tmp_path / "outside.py"
    path.rename(outside)
    path.symlink_to(outside)
    with pytest.raises(ValueError, match="controller.py"):
        store.save(**saved)
    with pytest.raises(ValueError, match="controller.py"):
        store.create("", "copy", diagram, source_path="demo")
    assert path.is_symlink() and not (tmp_path / "work/copy").exists()
    path.unlink()
    path.mkdir()
    with pytest.raises(ValueError, match="controller.py"):
        store.save(**saved)


def test_external_edits_while_saving_are_never_overwritten(tmp_path, monkeypatch):
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit(V1={"write": ["v"]}))
    folder = tmp_path / "demo"
    before = contents(folder)
    edited = before["controller.py"] + b"# latest edit\n"
    render = projects.render_controller

    def edit_while_generating(spec, previous):
        (folder / "controller.py").write_bytes(edited)
        return render(spec, previous)

    monkeypatch.setattr(projects, "render_controller", edit_while_generating)
    with pytest.raises(projects.RevisionConflict, match="controller.py"):
        store.save("demo", circuit(R1={"write": ["R"]}), saved["revision"])
    assert contents(folder) == {**before, "controller.py": edited}


@pytest.mark.parametrize("target", ["controller.py", "diagram.json"])
def test_controller_publication_rolls_back_with_project(tmp_path, monkeypatch, target):
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit(V1={"write": ["v"]}))
    folder = tmp_path / "demo"
    path = folder / "controller.py"
    path.write_text(path.read_text() + "# user code\n")
    before = contents(folder)
    replace = projects.os.replace

    def fail(source, destination):
        if destination.name == target:
            raise OSError("disk failure")
        replace(source, destination)

    monkeypatch.setattr(projects.os, "replace", fail)
    diagram = circuit(R1={"write": ["R"]})
    with pytest.raises(OSError, match="disk failure"):
        store.save("demo", diagram, saved["revision"])
    assert contents(folder) == before
    with pytest.raises(OSError, match="disk failure"):
        store.create("", "new", diagram)
    assert not (tmp_path / "new").exists()
