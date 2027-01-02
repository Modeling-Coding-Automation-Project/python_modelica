"""Inspect the saved model, then replay the same project without reloading the tab."""

import json
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from tests import ROOT
from tests.browser.helpers import expect, file_command
from tests.support.circuits import circuit


def test_mechanism_icon_buttons_have_localized_tooltips(page, server):
    ProjectStore(server[0]).create("", "viewer-tools", circuit("Body1"))
    page.goto(server[3] + "?path=viewer-tools")
    focus = page.locator("#focus-body")
    expect(focus).to_be_enabled()
    expand = page.locator("#expand-parts")
    collapse = page.locator("#collapse-parts")
    expect(expand).to_be_disabled()
    expect(collapse).to_be_disabled()
    expect(expand).to_have_accessible_name("すべて展開")
    expect(collapse).to_have_accessible_name("すべて折りたたむ")
    focus.hover()
    expect(focus).to_have_attribute("title", "選択にフォーカス（F）")
    buttons = page.locator(".toolbar > button, .transport > button")

    def tooltips():
        return buttons.evaluate_all("""items => items.map(button => {
            if (button.textContent.trim() || !button.querySelector('svg')) return null;
            return button.title === button.getAttribute('aria-label') && button.title;
        })""")

    japanese = tooltips()
    assert all(japanese)
    assert japanese[japanese.index("選択したパーツの移動に追従") + 1] == "選択したパーツの回転に追従"
    assert "選択したパーツの輪郭をハイライト" in japanese
    assert "力ベクトルを表示" in japanese and "トルクベクトルを表示" in japanese
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(focus).to_have_attribute("title", "Focus selection (F)")
    expect(expand).to_have_accessible_name("Expand all")
    expect(collapse).to_have_accessible_name("Collapse all")
    assert all(en and en != ja for en, ja in zip(
        tooltips(), japanese, strict=True))


def test_all_mechanism_draws_bind_the_same_vertex_layout(page):
    # Exercise the first grid draw, built-in solids, an imported mesh and contact overlays.
    result = page.evaluate("""async () => {
        const {renderer} = await import('/static/build/mechanism-render.js');
        const {Camera} = await import('/static/build/mechanism-scene.js');
        const canvas = document.createElement('canvas');
        const gl = canvas.getContext('webgl2', {antialias: true});
        const vertices = new Float32Array([[0,0,0], [1,0,0], [0,1,0]].flatMap(
            p => [...p, 0,0,1, 1,0,0]));
        const result = {layouts: [], imported: false, zeroPadding: true};
        const upload = gl.bufferData.bind(gl);
        gl.bufferData = (target, data, usage) => {
            if (data === vertices) result.imported = true;
            else result.zeroPadding &&= data.every((v, i) => i % 9 < 6 || v === 0);
            upload(target, data, usage);
        };
        const draw = gl.drawArrays.bind(gl);
        gl.drawArrays = (mode, first, count) => {
            result.layouts.push([0, 1, 2].map(i => [
                gl.getVertexAttrib(i, gl.VERTEX_ATTRIB_ARRAY_ENABLED),
                gl.getVertexAttrib(i, gl.VERTEX_ATTRIB_ARRAY_SIZE),
                gl.getVertexAttrib(i, gl.VERTEX_ATTRIB_ARRAY_TYPE) === gl.FLOAT,
                gl.getVertexAttrib(i, gl.VERTEX_ATTRIB_ARRAY_STRIDE),
                gl.getVertexAttribOffset(i, gl.VERTEX_ATTRIB_ARRAY_POINTER),
            ]));
            draw(mode, first, count);
        };
        const axes = [[1,0,0], [0,1,0], [0,0,1]], center = [0,0,0];
        const bodies = ['box', 'sphere', 'cylinder', 'import'].map(shape => ({
            name: shape, shape, axes, center, position: center, size: [1,1,1], color: [255,0,0], vertices,
        }));
        const parts = {checked: new Set(bodies.map(b => b.name)), active: 'import'};
        renderer(canvas)(new Camera(), bodies, parts, true,
                         [{body: 0}, {body: 3, points: [center]}, {body: null, center, axes}]);
        return {...result, error: gl.getError()};
    }""")
    assert result["error"] == 0
    assert result["imported"] and result["zeroPadding"]
    layout = [[True, 3, True, 36, offset] for offset in (0, 12, 24)]
    # Grid, axes, selection mask, 4 bodies and 3 proxies.
    assert result["layouts"] == [layout] * 10


def test_contact_mesh_edges_share_vertices_filter_faces_and_release_buffers(page):
    result = page.evaluate("""async () => {
        const {renderer} = await import('/static/build/mechanism-render.js');
        const {Camera} = await import('/static/build/mechanism-scene.js');
        const canvas = document.createElement('canvas');
        const gl = canvas.getContext('webgl2', {antialias: true});
        const draw = renderer(canvas), view = new Camera();
        // A downward-facing floor, a wall and a degenerate face. Shading normals are unrelated.
        const vertices = new Float32Array([
            [0,0,0], [0,1,0], [1,0,0], [0,0,0], [1,0,0], [0,0,1], [0,0,0], [1,0,0], [2,0,0],
        ].flatMap(p => [...p, 0,0,1, 1,0,0]));
        const bodies = ['road', 'mesh'].map(name => ({
            name, shape: 'import', axes: [[1,0,0], [0,1,0], [0,0,1]],
            position: [0,0,0], size: [1,1,1], color: [255,0,0], vertices,
        }));
        const parts = {checked: new Set(['road', 'mesh']), active: ''};
        const proxies = [{body: 0, contactShape: 1}, {body: 1, contactShape: 2}];
        const buffers = [], counts = [], upload = gl.bufferData.bind(gl), elements = gl.drawElements.bind(gl);
        let solids = 0;
        gl.bufferData = (target, data, usage) => {
            if (target === gl.ELEMENT_ARRAY_BUFFER) buffers.push(gl.getParameter(gl.ELEMENT_ARRAY_BUFFER_BINDING));
            else if (data === vertices) solids++;
            upload(target, data, usage);
        };
        gl.drawElements = (mode, count, type, offset) => {
            if (mode === gl.LINES) counts.push(count);
            elements(mode, count, type, offset);
        };
        draw(view, bodies, parts, false, proxies);
        bodies[0].position[0] = 1;
        draw(view, bodies, parts, false, proxies);
        parts.checked.delete('road');
        draw(view, bodies, parts, false, proxies);
        const hidden = buffers.map(b => gl.isBuffer(b));
        draw(view, bodies, parts, false);
        return {solids, counts, hidden, disabled: buffers.map(b => gl.isBuffer(b)), error: gl.getError()};
    }""")
    assert result == {"solids": 1, "counts": [6, 12, 6, 12, 12], "hidden": [False, True],
                      "disabled": [False, False], "error": 0}


def test_outline_follows_only_the_active_body_and_preserves_visibility(page, server):
    store = ProjectStore(server[0])
    path = "outline"
    saved = store.create("", path, circuit("Body1"))
    # A box on the left and a flat imported triangle on the right, seen face-on.
    data = circuit("Body1", "Body2")
    data["camera"] = dict(target=[0, 0, 0], distance=5, yaw=0, pitch=0)
    data["blocks"][0]["initial"] = {"y": .5, "z": -.5}
    (server[0] / path / "plate.obj").write_text(
        "v 0 -0.5 -0.5\nv 0 -0.5 0.5\nv 0 0.5 0\nf 1 2 3\n")
    data["blocks"][1]["initial"] = {"y": -1}
    data["blocks"][1]["mesh"] = "./plate.obj"
    data["blocks"][1]["parameters"]["shape"] = 3
    store.save(path, data, saved["revision"])
    page.goto(server[3] + "?path=" + path)
    toggle = page.locator("#highlight")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    box = page.locator('.part-name[title="Body1"]')
    plate = page.locator('.part-name[title="Body2"]')
    expect(box).to_have_attribute("aria-current", "true")
    page.click("#grid")
    rect = page.locator("#viewport").bounding_box()

    def half(right):
        width = rect["width"] / 2
        return page.screenshot(clip={**rect, "x": rect["x"] + right * width, "width": width})

    left, right = half(0), half(1)
    plate.click()
    assert (half(0), half(1)) == (left, right)
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    assert half(0) == left and half(1) != right
    box.click()
    assert half(0) != left and half(1) == right
    toggle.click()
    assert (half(0), half(1)) == (left, right)
    expect(page.locator("#body-list input:checked")).to_have_count(2)


@pytest.mark.parametrize("shape", [0, 1, 2, None], ids=["box", "cylinder", "ellipsoid", "plane"])
def test_switch_contact_geometry_on_and_off(page, server, shape):
    other, pin = ("Body2", "frame_a") if shape is not None else (
        "Fixed1", "frame_b")
    diagram = circuit("Body1", other, "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"),
        (f"{other}.{pin}", "ContactForce1.frame_b"),
    ])
    if shape is not None:
        for body in diagram["blocks"][:2]:
            body["parameters"].update(shape=shape, lengthY=1.5, lengthZ=.75)
        diagram["blocks"][1]["initial"] = {"x": 2}
    path = f"show-geometry-{shape}"
    ProjectStore(server[0]).create("", path, diagram)
    page.goto(server[3] + "?path=" + path)
    button = page.locator("#proxies")
    expect(button).to_be_visible()
    expect(button).to_have_attribute("aria-pressed", "false")
    viewport = page.locator("#viewport")
    initial = viewport.screenshot()
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    assert viewport.screenshot() != initial
    button.click()
    assert viewport.screenshot() == initial


def test_body_checkboxes_hide_solids_and_contact_outlines_and_skip_picking(page, server):
    data = circuit("Body1", "Body2", "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Body2.frame_a",
                                                     "ContactForce1.frame_b"),
    ])
    data["blocks"][1]["initial"] = {"y": 2}
    data["blocks"][1]["parameters"].update(red=240, blue=40)
    store = ProjectStore(server[0])
    saved = store.create("", "body-visibility", data)
    page.goto(server[3] + "?path=body-visibility")
    front = page.locator('#body-list input[value="Body1"]')
    back = page.locator('#body-list input[value="Body2"]')
    expect(front).to_be_checked()
    expect(back).to_be_checked()

    # Look through both boxes. Sample the face interior to distinguish a hidden
    # solid from a change in selection outline.
    page.click("#look-y")
    page.click("#focus-body")
    viewport = page.locator("#viewport")
    rect = viewport.bounding_box()

    def center():
        return page.screenshot(clip={"x": rect["x"] + rect["width"] / 2 - 10,
                                     "y": rect["y"] + rect["height"] / 2 - 10,
                                     "width": 20, "height": 20})

    front_color = center()
    front.uncheck()
    back_color = center()
    assert back_color != front_color
    viewport.click()
    expect(front).not_to_be_checked()
    expect(back).to_be_checked()
    back.uncheck()
    assert center() != back_color
    expect(page.locator("#empty-model")).to_be_hidden()
    empty = viewport.screenshot()
    page.click("#proxies")
    assert viewport.screenshot() == empty
    front.check()
    assert center() == front_color

    # Newly added bodies start visible without changing the current selection.
    data["blocks"].extend(circuit("Body3")["blocks"])
    store.save("body-visibility", data, saved["revision"])
    expect(page.locator('#body-list input[value="Body3"]')).to_be_checked()
    expect(back).not_to_be_checked()
    expect(page.locator("#pose strong")).to_have_text("Body1")


def test_hidden_roller_can_be_shown_through_playback_and_defaults_off_on_reopen(page, server):
    root, _, _, url = server
    path = "rollers"
    roller = circuit("Body1")
    del roller["settings"]
    roller["blocks"][0].update(name="Roller", visible=False)
    roller["blocks"][0]["parameters"]["shape"] = 1
    data = circuit("Body2")
    data["blocks"].append(dict(id="Track", name="Track", type="Subsystem", parameters={}, diagram=roller,
                               x=200, y=0, rotation=0))
    data["settings"].update(time_step=.01, end_time=.1)
    ProjectStore(root).create("", path, data)
    file_command(page, "open")
    page.locator("#folders button", has_text=path).dblclick()
    expect(page.locator("#dialog")).not_to_be_visible()
    with page.expect_response(lambda r: r.url.endswith("/api/projects") and r.request.method == "PUT") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.ok

    page.goto(url + "?path=" + path)
    box = page.locator('input[value="Track.Roller"]')
    expect(page.locator('#body-list input[value="Body2"]')).to_be_checked()
    expect(box).not_to_be_checked()
    box.check()
    expect(page.locator("#pose strong")).to_have_text("Track.Roller")
    runner.run(root / path)
    expect(page.locator("#play")).to_be_enabled()
    expect(box).to_be_checked()
    page.locator("#seek").fill("0.1")
    expect(page.locator("#pose .position")).to_contain_text("-0.0490")
    page.reload()
    expect(page.locator("#play")).to_be_enabled()
    expect(box).not_to_be_checked()


def test_ellipsoid_picking_and_framing_use_rotated_diameters(page):
    center, picked, distance = page.evaluate("""async () => {
        const {Camera, poses} = await import('/static/build/mechanism-scene.js');
        const camera = new Camera();
        camera.pitch = camera.yaw = 0;
        // Rotate 90 degrees around Z so the longest diameter runs across the screen.
        const q = Math.SQRT1_2;
        const body = {name: 'Ball', shape: 'sphere', size: [4, 2, 1],
                      position: [1, -2, -0.5], quaternion: [q, 0, 0, q]};
        const scene = {bodies: [body], time: [], frames: []};
        const bodies = poses(scene, 0);
        const scale = camera.distance * camera.tangent;
        const pick = (x, y) => camera.pick(bodies, x / scale, y / scale);
        const picked = [pick(0, 0), pick(1.8, 0), pick(0, 0.6), pick(1.8, 0.45)];
        camera.fit(scene);
        return [bodies[0].center, picked, camera.distance];
    }""")
    assert center == pytest.approx([0, 0, 0])
    # The last ray passes through a corner of the bounding box outside the ellipsoid.
    assert picked == ["Ball", "Ball", "", ""]
    assert distance == pytest.approx(1 + 4 * 0.65 / math.tan(math.pi / 8))


def test_imported_body_uses_file_origin_and_triangle_picking(page):
    result = page.evaluate("""async () => {
        const {Camera, poses} = await import('/static/build/mechanism-scene.js');
        const camera = new Camera();
        camera.pitch = camera.yaw = 0;
        const q = Math.SQRT1_2;
        // A triangular vane in the local XZ plane rotates into the world YZ plane.
        const triangle = [[1, 5, 3], [3, 5, 3], [2, 5, 5]];
        const body = {name: 'Vane', shape: 'import', size: [2, .01, 2], centerOffset: [2, 5, 4],
                      position: [1, 2, 3], quaternion: [q, 0, 0, q],
                      vertices: new Float32Array(triangle.flatMap(p => [...p, 0, 1, 0, -1, -1, -1]))};
        const scene = {bodies: [body], time: [], frames: []};
        camera.fit(scene);
        const bodies = poses(scene, 0);
        const scale = camera.distance * camera.tangent;
        return [bodies[0].center, camera.target, camera.pick(bodies, 0, 0),
                camera.pick(bodies, .8 / scale, .8 / scale)];
    }""")
    center, target, inside, outside = result
    assert center == pytest.approx([-4, 4, 7])
    assert target == pytest.approx(center)
    # Inside the bounds but outside the triangle.
    assert inside == "Vane" and outside == ""


def test_imported_body_geometry_and_contact_points_follow_visibility(page, server):
    store = ProjectStore(server[0])
    path = "mesh-view"
    saved = store.create("", path, circuit("Body1"))
    data = circuit("Body1", "Fixed1", "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Fixed1.frame_b",
                                                     "ContactForce1.frame_b"),
    ])
    data["camera"] = dict(target=[0, 0, 0], distance=5, yaw=0, pitch=0)
    # Off-centre tetrahedron with a large triangular face looking towards the camera.
    (server[0] / path / "vane.obj").write_text(
        "v 4 1 -4\nv 4 1 -2\nv 4 3 -3\nv 4.1 2 -3\nf 1 2 3\nf 1 4 2\nf 2 4 3\nf 3 4 1\n")
    data["blocks"][0].update(mesh="./vane.obj")
    data["blocks"][0]["parameters"]["shape"] = 3
    store.save(path, data, saved["revision"])
    page.goto(server[3] + "?path=" + path)
    expect(page.locator("#body-list")).to_contain_text("インポート")
    page.click("#grid")
    page.click("#focus-body")
    viewport = page.locator("#viewport")
    body = page.locator('#body-list input[value="Body1"]')
    visible = viewport.screenshot()
    page.click("#proxies")
    assert viewport.screenshot() != visible
    page.click("#proxies")
    body.uncheck()
    assert viewport.screenshot() != visible
    body.check()
    assert viewport.screenshot() == visible


def test_refresh_reuses_meshes_when_one_download_fails(page, server):
    store = ProjectStore(server[0])
    path = "mesh-retry"
    saved = store.create("", path, circuit("Body1"))
    data = circuit("Body1", "Body2", "Body3")
    for body, name in zip(data["blocks"], ("a.obj", "b.obj", "a.obj"), strict=True):
        (server[0] / path / name).write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        body["mesh"] = "./" + name
        body["parameters"]["shape"] = 3
    store.save(path, data, saved["revision"])

    # Hold the first transfer open across refresh and a tab switch. The second
    # transfer fails once. Only the failed URL should be downloaded again.
    page.add_init_script("""
        const send = window.fetch;
        window.downloads = [];
        window.fetch = async (url, options) => {
            if (String(url).startsWith('/api/mechanism/mesh?')) {
                const file = new URL(url, location.href).searchParams.get('file');
                const attempt = window.downloads.push(file);
                if (attempt === 1) await new Promise(resolve => window.resumeMesh = resolve);
                if (attempt === 2) throw new TypeError();
            }
            return send(url, options);
        };
    """)
    page.goto(server[3] + "?path=" + path)
    page.wait_for_function("downloads.length >= 2")
    page.click("#refresh")
    page.evaluate(
        "document.dispatchEvent(new Event('visibilitychange')); resumeMesh()")
    expect(page.locator("#body-list input")).to_have_count(3)
    expect(page.locator("#warning")).to_be_hidden()
    assert page.evaluate("downloads") == ["./a.obj", "./b.obj", "./b.obj"]

    # Changing one file in place produces a new versioned URL.
    with (server[0] / path / "a.obj").open("a") as file:
        file.write("# new version\n")
    page.click("#refresh")
    page.wait_for_function("downloads.length >= 4")
    assert page.evaluate("downloads")[-1] == "./a.obj"


def test_camera_flight_follows_view_direction(page):
    down, back, up, right, vertical = page.evaluate("""async () => {
        const {Camera} = await import('/static/build/mechanism-scene.js');
        const camera = new Camera();
        function move(forward, right, up) {
            const before = camera.eye;
            camera.fly(forward, right, up, 2);
            return camera.eye.map((v, i) => v - before[i]);
        }
        camera.yaw = Math.PI / 2;
        camera.pitch = -Math.PI / 6;
        const down = move(1, 0, 0), back = move(-1, 0, 0);
        camera.pitch = Math.PI / 6;
        return [down, back, move(1, 0, 0), move(0, 1, 0), move(0, 0, 1)];
    }""")
    # Facing +Y at 30 degrees below horizontal, a 2 m advance descends 1 m.
    assert down == pytest.approx([0, math.sqrt(3), -1])
    assert back == pytest.approx([0, -math.sqrt(3), 1])
    assert up == pytest.approx([0, math.sqrt(3), 1])
    assert right == pytest.approx([2, 0, 0])
    assert vertical == pytest.approx([0, 0, 2])


def test_world_axis_views_preserve_eye_and_zoom(page):
    views = page.evaluate("""async () => {
        const {Camera} = await import('/static/build/mechanism-scene.js');
        const camera = new Camera();
        camera.target = [3, -2, 7];
        camera.distance = 13;
        camera.turn(20, -30, false);
        const eye = camera.eye;
        return ['X', 'Y', 'Z'].flatMap(axis => [1, -1].map(sign => {
            camera.lookAlong(axis, sign);
            const [right, up, forward] = camera.basis;
            const shift = camera.eye.map((v, i) => v - eye[i]);
            return {forward, right, up, shift, distance: camera.distance};
        }));
    }""")
    directions = ([1, 0, 0], [-1, 0, 0], [0, 1, 0],
                  [0, -1, 0], [0, 0, 1], [0, 0, -1])
    for view, axis in zip(views, directions, strict=True):
        assert view["forward"] == axis
        assert view["shift"] == pytest.approx([0, 0, 0])
        assert view["distance"] == 13
    # Both vertical views keep the preceding horizontal heading and a valid up vector.
    assert views[4]["right"] == views[5]["right"] == views[3]["right"]
    assert views[4]["up"] == [0, 1, 0]
    assert views[5]["up"] == [0, -1, 0]


def test_world_axis_buttons_turn_off_follow_and_redraw_compass(page, server):
    ProjectStore(server[0]).create("", "axis-view", circuit("Body1"))
    page.goto(server[3] + "?path=axis-view")
    page.set_viewport_size({"width": 390, "height": 740})
    follow = page.locator("#follow")
    views = set()
    for label in ("+X", "−X", "+Y", "−Y", "+Z", "−Z"):
        follow.click()
        expect(follow).to_have_attribute("aria-pressed", "true")
        button = page.get_by_role("button", name=f"ワールド座標系の {label} 方向を向く")
        expect(button).to_have_text(label)
        expect(button).to_be_in_viewport(ratio=1)
        button.click()
        expect(follow).to_have_attribute("aria-pressed", "false")
        views.add(page.locator("#compass").evaluate(
            "canvas => canvas.toDataURL()"))
    assert len(views) == 6


def _camera_view(page):
    with page.expect_response("**/api/mechanism/camera") as saved:
        page.click("#save-camera")
    assert saved.value.ok
    return saved.value.request.post_data_json["camera"]


def _eye(view):
    # The saved target can move during a turn. Check the actual eye in world coordinates.
    yaw, pitch = view["yaw"], view["pitch"]
    forward = (math.cos(pitch) * math.cos(yaw), math.cos(pitch)
               * math.sin(yaw), math.sin(pitch))
    return [p - view["distance"] * v for p, v in zip(view["target"], forward, strict=True)]


def test_follow_rotation_orbits_with_world_up_and_keeps_manual_edits(page, server):
    data = circuit("Body1")
    data["settings"].update(time_step=.25, end_time=1, gravity=0)
    data["camera"] = dict(target=[1, 1, 2], distance=5, yaw=0, pitch=0)
    ProjectStore(server[0]).create("", "rotate", data)
    # Roll about the line of sight, translate, then rotate about different world axes.
    centers = np.array([[.5, .5, .5], [.5, .5, .5], [
                       2, 3, 1], [3, 4, 1], [2, 4, 3]])
    rotations = Rotation.from_euler("xyz", [[0, 0, 0], [90, 0, 0], [90, 0, 0],
                                            [90, 30, 60], [-60, 40, 90]], degrees=True)
    x, y, z = (centers - rotations.apply([.5, .5, .5])).T
    qx, qy, qz, qw = rotations.as_quat().T
    np.savez(server[0] / "rotate/result.npz", time=np.linspace(0, 1, 5),
             Body1_x=x, Body1_y=y, Body1_z=z, Body1_qw=qw, Body1_qx=qx, Body1_qy=qy, Body1_qz=qz)
    page.goto(server[3] + "?path=rotate")
    seek = page.locator("#seek")
    expect(seek).to_be_enabled()
    position, rotation = page.locator(
        "#follow-position"), page.locator("#follow-rotation")
    compass = page.locator("#compass")
    original = compass.evaluate("canvas => canvas.toDataURL()")
    rotation.click()
    expect(position).to_have_attribute("aria-pressed", "false")
    assert _eye(_camera_view(page)) == pytest.approx([-4, 1, 2])
    seek.fill("0.25")
    rolled = _camera_view(page)
    assert _eye(rolled) == pytest.approx([-4, -1, 1])
    assert rolled["target"] == pytest.approx([1, -1, 1])
    assert compass.evaluate("canvas => canvas.toDataURL()") == original
    assert "followPosition" not in rolled
    assert rolled["followRotation"]["name"] == "Body1"
    page.reload()
    expect(seek).to_be_enabled()
    expect(rotation).to_have_attribute("aria-pressed", "true")
    expect(position).to_have_attribute("aria-pressed", "false")
    assert _eye(_camera_view(page)) == pytest.approx([-4, 1, 2])
    seek.fill("0.25")
    seek.fill("0.5")
    assert _eye(_camera_view(page)) == pytest.approx(_eye(rolled))
    # Rotation alone still orbits the moving centre. Its path must not depend
    # on how many intermediate samples the display managed to draw.
    for time in ("0.625", "0.75", "0.95", "1"):
        seek.fill(time)
    stepped = _camera_view(page)
    page.click("#stop")
    assert _eye(_camera_view(page)) == pytest.approx([-4, 1, 2])
    seek.fill("1")
    assert _eye(_camera_view(page)) == pytest.approx(_eye(stepped))
    seek.fill("0.5")

    position.click()
    expect(rotation).to_have_attribute("aria-pressed", "true")
    viewport = page.locator("#viewport")
    for button in ("middle", "right"):
        viewport.hover()
        box = viewport.bounding_box()
        page.mouse.down(button=button)
        page.mouse.move(box["x"] + box["width"] / 2 + 30,
                        box["y"] + box["height"] / 2 + 20)
        page.mouse.up(button=button)
    edited = _camera_view(page)
    assert _eye(edited) != pytest.approx(_eye(rolled))
    assert edited["pitch"] != rolled["pitch"]
    seek.fill("0.75")
    seek.fill("1")
    moved = _camera_view(page)
    delta = rotations[4] * rotations[2].inv()
    for before, after in [(_eye(edited), _eye(moved)), (edited["target"], moved["target"])]:
        assert after == pytest.approx(
            centers[4] + delta.apply(before - centers[2]))
    assert moved["followPosition"]["name"] == moved["followRotation"]["name"] == "Body1"
    page.reload()
    expect(seek).to_be_enabled()
    expect(position).to_have_attribute("aria-pressed", "true")
    expect(rotation).to_have_attribute("aria-pressed", "true")
    seek.fill("0.5")
    restored = _camera_view(page)
    assert _eye(restored) == pytest.approx(_eye(edited))
    assert restored["target"] == pytest.approx(edited["target"])
    rotation.click()
    seek.fill("1")
    translated = _camera_view(page)
    assert "followRotation" not in translated
    assert _eye(translated) == pytest.approx(
        _eye(edited) + centers[4] - centers[2])


def test_follow_position_adds_part_motion_to_manual_camera_movement(page, server):
    data = circuit("Body1", "Body2")
    data["blocks"][0]["initial"] = {"vx": 1, "vy": -2, "vz": 3}
    data["blocks"][1]["initial"] = {"x": 3}
    data["settings"].update(time_step=.01, end_time=1, gravity=0)
    data["camera"] = dict(target=[1, 0, .5], distance=5, yaw=0, pitch=0)
    ProjectStore(server[0]).create("", "position-follow", data)
    runner.run(server[0] / "position-follow")
    page.goto(server[3] + "?path=position-follow")
    seek = page.locator("#seek")
    mode = page.locator("#follow-position")
    viewport = page.locator("#viewport")

    def drag(button):
        rect = viewport.bounding_box()
        viewport.hover()
        page.mouse.down(button=button)
        page.mouse.move(rect["x"] + rect["width"] / 2 + 30,
                        rect["y"] + rect["height"] / 2 + 20)
        page.mouse.up(button=button)
        return _camera_view(page)

    # Start off-centre and partway through the motion. Enabling follow must not refit the view.
    expect(seek).to_be_enabled()
    seek.fill("0.25")
    mode.click()
    assert _eye(_camera_view(page)) == pytest.approx([-4, 0, .5])
    page.locator('.part-name[title="Body2"]').click()
    expect(page.locator("#following strong")).to_have_text("Body2")
    # The stationary part now holds the camera still even as Body1 moves.
    seek.fill("0.5")
    assert _eye(_camera_view(page)) == pytest.approx([-4, 0, .5])
    seek.fill("0.25")
    page.locator('.part-name[title="Body1"]').click()
    expect(page.locator("#following strong")).to_have_text("Body1")
    assert _eye(_camera_view(page)) == pytest.approx([-4, 0, .5])

    # Pan, zoom and orbit before seeking. A right drag still turns in place.
    pan = drag("middle")
    assert pan["target"] != pytest.approx([1, 0, .5])
    viewport.hover()
    page.mouse.wheel(0, 100)
    zoom = _camera_view(page)
    assert zoom["distance"] > pan["distance"]
    orbit = drag("left")
    assert orbit["target"] == pytest.approx(pan["target"])
    assert _eye(orbit) != pytest.approx(_eye(zoom))
    turn = drag("right")
    assert _eye(turn) == pytest.approx(_eye(orbit))
    assert turn["yaw"] != orbit["yaw"]

    # Hold the right button to change speed and fly along a known world axis.
    page.click("#look-y")
    viewport.hover()
    page.mouse.down(button="right")
    page.mouse.wheel(0, -100)
    expect(page.locator("#camera-speed")).to_have_value("5")
    page.keyboard.down("w")
    page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    page.keyboard.up("w")
    page.mouse.up(button="right")
    # Seek before saving. The part moved by (+.5, -1, +1.5) in addition to
    # the camera's own motion along +Y. Body1's box centre starts at (.5, .5, .5).
    seek.fill("0.75")
    moved = _camera_view(page)
    x, y, z = _eye(moved)
    before_x, before_y, before_z = _eye(turn)
    assert (x, z) == pytest.approx((before_x + .5, before_z + 1.5))
    assert y > before_y - 1
    assert moved["followPosition"]["offset"] == pytest.approx(
        [x - 1.25, y + 1, z - 2.75])

    # At t=0 restore the edited offset from the reselected Body1.
    page.reload()
    expect(seek).to_be_enabled()
    expect(mode).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#following strong")).to_have_text("Body1")
    assert _eye(_camera_view(page)) == pytest.approx(
        [x - .75, y + 1.5, z - 2.25])
    seek.fill("0.75")
    assert _eye(_camera_view(page)) == pytest.approx([x, y, z])
    mode.click()
    page.click("#stop")
    assert _eye(_camera_view(page)) == pytest.approx([x, y, z])


def test_follow_position_switches_on_viewport_pick_and_checkbox(page, server):
    data = circuit("Body1", "Body2")
    data["blocks"][0]["initial"] = dict(y=2, vx=-1)
    data["blocks"][1]["initial"] = dict(x=2, y=-1, vz=2)
    data["settings"].update(time_step=.01, end_time=1, gravity=0)
    data["camera"] = dict(target=[2.5, -.5, 1], distance=6, yaw=0, pitch=0)
    store = ProjectStore(server[0])
    saved = store.create("", "follow-switch", data)
    store.run("follow-switch", saved["revision"])
    page.goto(server[3] + "?path=follow-switch")
    seek = page.locator("#seek")
    expect(seek).to_be_enabled()
    seek.fill("0.25")
    page.click("#follow-position")
    expect(page.locator("#following strong")).to_have_text("Body1")
    # Body2 is under the centre of the camera at t=0.25.
    page.click("#viewport")
    expect(page.locator("#following strong")).to_have_text("Body2")
    assert _camera_view(page) == {
        **data["camera"], "followPosition": dict(name="Body2", offset=[-6, 0, 0])}
    seek.fill("0.75")
    assert _eye(_camera_view(page)) == pytest.approx([-3.5, -.5, 2])

    page.reload()
    expect(seek).to_be_enabled()
    expect(page.locator("#following strong")).to_have_text("Body2")
    assert _eye(_camera_view(page)) == pytest.approx([-3.5, -.5, .5])
    first = page.locator('#body-list input[value="Body1"]')
    first.uncheck()
    expect(page.locator("#following strong")).to_have_text("Body2")
    first.check()
    expect(page.locator("#following strong")).to_have_text("Body1")
    assert _eye(_camera_view(page)) == pytest.approx([-3.5, -.5, .5])
    seek.fill("0.5")
    assert _eye(_camera_view(page)) == pytest.approx([-4, -.5, .5])


def test_follow_position_keeps_focus_and_mode_controls_available(page, server):
    data = circuit("Body1", "Body2")
    data["blocks"][1]["initial"] = {"x": 3}
    ProjectStore(server[0]).create("", "position-controls", data)
    page.goto(server[3] + "?path=position-controls")
    mode = page.locator("#follow-position")
    center = page.locator("#follow")
    center.click()
    mode.click()
    expect(center).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#camera-speed")).to_be_enabled()
    page.locator('.part-name[title="Body2"]').dblclick()
    expect(page.locator("#following strong")).to_have_text("Body2")
    assert _camera_view(page)["target"] == pytest.approx([3.5, .5, .5])
    page.keyboard.press("o")
    assert _camera_view(page)["target"] == pytest.approx([0, 0, 0])
    page.click("#fit")
    assert _camera_view(page)["target"] != pytest.approx([0, 0, 0])
    expect(mode).to_have_attribute("aria-pressed", "true")
    center.click()
    expect(mode).to_have_attribute("aria-pressed", "false")
    expect(center).to_have_attribute("aria-pressed", "true")
    mode.click()
    expect(page.locator("#following strong")).to_have_text("Body2")
    page.uncheck('#body-list input[value="Body2"]')
    expect(mode).to_have_attribute("aria-pressed", "false")
    page.uncheck('#body-list input[value="Body1"]')
    expect(mode).to_be_disabled()


def test_editor_restores_followed_joint_and_viewer_can_clear_it(page, server):
    root, _, _, url = server
    data = json.loads(
        (ROOT / "src/python_modelica/examples/double_pendulum.json").read_bytes())
    path = "follow-joint"
    ProjectStore(root).create("", path, data)
    file_command(page, "open")
    page.locator("#folders button", has_text=path).dblclick()
    expect(page.locator("#dialog")).not_to_be_visible()
    viewer = page.context.new_page()
    viewer.goto(url + "?path=" + path)
    joint = viewer.locator('#joint-list input[value="Revolute2"]')
    mode = viewer.locator("#follow-position")
    mode.click()
    rotate = viewer.locator("#follow-rotation")
    rotate.click()
    expect(viewer.locator("#following strong")).to_have_text("Body1")
    joint.check()
    expect(viewer.locator("#following strong")).to_have_text("Revolute2")
    viewer.click("#toggle-navball")
    viewer.click("#look-negative-y")
    with page.expect_response(lambda r: r.url.endswith("/api/projects") and r.request.method == "PUT") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.ok
    file = root / path / "diagram.json"
    camera = json.loads(file.read_bytes())["camera"]
    assert camera["followPosition"]["name"] == "Revolute2"
    assert camera["followRotation"]["name"] == "Revolute2"
    assert camera["navball"] is True
    assert camera["yaw"] == -math.pi / 2
    viewer.reload()
    expect(mode).to_have_attribute("aria-pressed", "true")
    expect(rotate).to_have_attribute("aria-pressed", "true")
    expect(joint).to_be_checked()
    expect(viewer.locator("#pose strong")).to_have_text("Revolute2")
    expect(viewer.locator("#following strong")).to_have_text("Revolute2")
    expect(viewer.locator("#nav-part")).to_have_text("Revolute2")
    expect(viewer.locator("#navball")).to_be_visible()
    viewer.click("#toggle-navball")
    joint.uncheck()
    viewer.keyboard.press("Control+s")
    expect(viewer.locator("#toast")).to_contain_text("保存しました")
    cleared = json.loads(file.read_bytes())["camera"]
    assert "followPosition" not in cleared
    assert "followRotation" not in cleared
    assert cleared["navball"] is False
    viewer.reload()
    expect(viewer.locator("#save-camera")).to_be_enabled()
    expect(viewer.locator("#toggle-navball")
           ).to_have_attribute("aria-pressed", "false")
    expect(viewer.locator("#navball")).to_be_hidden()
    expect(mode).to_have_attribute("aria-pressed", "false")
    expect(viewer.locator("#fit")).to_be_enabled()


def test_missing_follow_target_keeps_saved_view_without_locking_controls(page, server):
    data = circuit("Body1")
    view = dict(target=[1, 2, 3], distance=5, yaw=1, pitch=.2)
    data["camera"] = dict(view, followPosition=dict(
        name="Arm.OldBody", offset=[1, 2, 3]))
    ProjectStore(server[0]).create("", "missing-target", data)
    page.goto(server[3] + "?path=missing-target")
    expect(page.locator("#save-camera")).to_be_enabled()
    expect(page.locator("#follow-position")
           ).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#fit")).to_be_enabled()
    assert _camera_view(page) == view


def markers(page):
    return page.locator("#joint-markers").evaluate("canvas => canvas.toDataURL()")


def _nested_parts_diagram():
    def subsystem(name, diagram):
        del diagram["settings"]
        return dict(id=name, name=name, type="Subsystem", parameters={}, diagram=diagram,
                    x=0, y=0, rotation=0)

    axis = circuit("Body1", "Revolute1", "WorldForce1", wires=[
        ("Revolute1.frame_b", "Body1.frame_a"), ("Body1.frame_a", "WorldForce1.frame_b"),
    ])
    # Reuse the same local name at three locations, including a sibling with a common prefix.
    arm, other = circuit("Body2"), circuit("Body3")
    arm["blocks"][0].update(name="Body1", initial={"x": -2})
    other["blocks"][0].update(name="Body1", initial={"x": 2})
    arm["blocks"].append(subsystem("Axis", axis))
    data = circuit()
    data["settings"].update(time_step=.01, end_time=.1, gravity=0)
    data["blocks"] = [subsystem("Arm", arm), subsystem("Arm2", other)]
    return data


def test_parts_tree_buttons_preserve_selection_and_leave_two_poses_in_view(page, server):
    page.set_viewport_size({"width": 1600, "height": 1000})
    ProjectStore(server[0]).create("", "parts-fold", _nested_parts_diagram())
    page.goto(server[3] + "?path=parts-fold")
    branches = page.locator(".part-subsystem[open]")
    expect(branches).to_have_count(3)
    link = page.locator('.part-name[title="Arm.Axis.Body1"]')
    link.click()
    poses = page.locator("#part-details .part-pose")
    expect(poses).to_have_count(3)
    expect(poses.nth(1)).to_be_in_viewport(ratio=.95)
    expect(poses.last).not_to_be_in_viewport(ratio=.2)
    poses.last.scroll_into_view_if_needed()
    expect(poses.last).to_be_in_viewport(ratio=.95)

    page.click("#collapse-parts")
    expect(branches).to_have_count(0)
    expect(link).to_be_hidden()
    expect(page.locator("#pose strong")).to_have_text("Arm.Axis.Body1")
    expect(poses).to_have_count(3)
    page.click("#expand-parts")
    expect(branches).to_have_count(3)
    expect(link).to_be_visible()
    expect(link).to_have_attribute("aria-current", "true")
    expect(page.locator(".part-row input:checked")).to_have_count(3)
    expect(page.locator(
        'input[value="Arm.Axis.Revolute1"]')).not_to_be_checked()


def test_nested_subsystem_checkboxes_control_only_their_descendants(page, server):
    ProjectStore(server[0]).create("", "parts-tree", _nested_parts_diagram())
    page.goto(server[3] + "?path=parts-tree")

    parent = page.locator('details.part-subsystem[data-path="Arm"]')
    child = parent.locator('details.part-subsystem[data-path="Arm.Axis"]')
    sibling = page.locator('details.part-subsystem[data-path="Arm2"]')
    parent_box = parent.locator(":scope > summary input")
    heading = child.locator(":scope > summary")
    child_box = heading.locator("input")
    body = parent.locator('input[value="Arm.Body1"]')
    link = child.locator('input[value="Arm.Axis.Body1"]')
    joint = child.locator('input[value="Arm.Axis.Revolute1"]')
    force = child.locator('input[value="Arm.Axis.WorldForce1"]')
    independent = sibling.locator('input[value="Arm2.Body1"]')
    expect(heading).to_contain_text("Axis")
    expect(heading).not_to_contain_text("Arm.Axis")
    expect(child.get_by_text("Body1", exact=True)).to_be_visible()
    for box in (body, link, independent):
        expect(box).to_be_checked()
    expect(joint).not_to_be_checked()
    expect(force).not_to_be_checked()
    expect(child_box).to_have_js_property("indeterminate", True)
    expect(parent_box).to_have_js_property("indeterminate", True)
    expect(sibling.locator(":scope > summary input")).to_be_checked()
    empty = markers(page)

    # Folding is independent of selection. A parent still controls hidden rows.
    expect(link).to_be_visible()
    heading.press("Enter")
    expect(link).to_be_hidden()
    expect(link).to_be_checked()
    parent_box.click()
    for box in (parent_box, child_box, body, link, joint, force):
        expect(box).to_be_checked()
    expect(page.locator("#part-details .part-pose")).to_have_count(5)
    assert markers(page) != empty

    # The same project receives new results without resetting the tree.
    runner.run(server[0] / "parts-tree")
    expect(page.locator("#play")).to_be_enabled()
    expect(parent_box).to_be_checked()
    expect(link).to_be_hidden()
    heading.press("Space")
    expect(link).to_be_visible()
    expect(page.locator("#time")).to_have_text("0.000 s")

    child_box.uncheck()
    expect(body).to_be_checked()
    expect(parent_box).to_have_js_property("indeterminate", True)
    assert markers(page) == empty
    child_box.check()
    expect(parent_box).to_be_checked()
    parent_box.uncheck()
    for box in (body, link, joint, force, child_box):
        expect(box).not_to_be_checked()
    expect(independent).to_be_checked()
    expect(page.locator("#part-details .part-pose")).to_have_count(1)
    link.check()
    expect(child_box).to_have_js_property("indeterminate", True)
    expect(parent_box).to_have_js_property("indeterminate", True)

    # A pick in the 3D view reveals the selected body's full path.
    page.click("#focus-body")
    heading.click()
    parent.locator(":scope > summary").click()
    expect(link).to_be_hidden()
    page.click("#viewport")
    expect(link).to_be_visible()
    expect(page.locator("#pose strong")).to_have_text("Arm.Axis.Body1")


def test_joint_selection_and_world_poses_follow_playback(page, server):
    data = json.loads(
        (ROOT / "src/python_modelica/examples/double_pendulum.json").read_bytes())
    data["settings"]["end_time"] = 0.5
    ProjectStore(server[0]).create("", "joint-preview", data)
    page.goto(server[3] + "?path=joint-preview")
    parts = page.locator("#parts")
    body = parts.locator('input[value="Body1"]')
    first = parts.locator('input[value="Revolute1"]')
    second = parts.locator('input[value="Revolute2"]')
    name = parts.locator("#pose strong")
    position = parts.locator("#pose .position")
    quaternion = parts.locator("#pose .quaternion")
    details = parts.locator("#part-details .part-pose")
    expect(body).to_be_checked()
    expect(name).to_have_text("Body1")
    parts.locator('input[value="Body2"]').uncheck()

    empty = markers(page)
    first.check()
    expect(name).to_have_text("Revolute1")
    expect(position).to_have_text("0.0000, 0.0000, 1.5000 m")
    expect(quaternion).to_have_text("0.8660, 0.0000, -0.5000, 0.0000")
    assert markers(page) != empty
    second.check()
    expect(body).to_be_checked()
    expect(first).to_be_checked()
    expect(name).to_have_text("Revolute2")
    expect(details).to_have_count(3)
    expect(details.first).to_have_attribute("aria-current", "true")
    # The second frame is downstream of the first rotation and upstream of its rod's mount.
    expect(position).to_have_text("0.5196, 0.0000, 1.2000 m")
    expect(quaternion).to_have_text("0.9659, 0.0000, 0.2588, 0.0000")
    both = markers(page)
    page.click("#highlight")
    assert markers(page) != both
    page.click("#highlight")
    assert markers(page) == both
    first.uncheck()
    expect(name).to_have_text("Revolute2")
    assert markers(page) != both
    first.check()
    parts.locator(".part-name").filter(has_text="Revolute2").click()
    expect(second).to_be_checked()
    expect(name).to_have_text("Revolute2")

    runner.run(server[0] / "joint-preview")
    expect(page.locator("#play")).to_be_enabled()
    expect(parts.locator('input[value="Body2"]')).not_to_be_checked()
    expect(first).to_be_checked()
    expect(second).to_be_checked()
    expect(name).to_have_text("Revolute2")
    before_seek = markers(page)
    page.locator("#seek").fill("0.25")
    expect(position).not_to_have_text("0.5196, 0.0000, 1.2000 m")
    expect(quaternion).not_to_have_text("0.9659, 0.0000, 0.2588, 0.0000")
    assert markers(page) != before_seek
    page.click("#follow")
    expect(page.locator("#follow")).to_have_attribute("aria-pressed", "true")
    # Tracking puts the selected joint's origin at the center of the viewport.
    # The projection must stay aligned when the parts pane changes the aspect ratio.
    for expanded in (False, True):
        page.click("#toggle-parts")
        expect(page.locator("#toggle-parts")
               ).to_have_attribute("aria-expanded", str(expanded).lower())
        page.wait_for_function("""() => {
            const canvas = document.querySelector('#joint-markers');
            const viewport = document.querySelector('#viewport');
            const width = viewport.clientWidth * Math.min(2, devicePixelRatio);
            const center = canvas.getContext('2d').getImageData(canvas.width/2, canvas.height/2, 1, 1);
            return canvas.width === Math.round(width) && center.data[3] === 255;
        }""")
    expect(name).to_have_text("Revolute2")
    second.uncheck()
    first.uncheck()
    expect(name).to_have_text("Body1")
    assert markers(page) == empty
    body.uncheck()
    expect(details).to_have_count(0)
    expect(page.locator("#focus-body")).to_be_disabled()
    expect(page.locator("#follow")).to_be_disabled()


def test_force_and_torque_application_points_follow_playback(page, server):
    data = json.loads((ROOT / "documents/guides/multibody.json").read_bytes())
    data["settings"]["end_time"] = 0.5
    ProjectStore(server[0]).create("", "source-preview", data)
    page.goto(server[3] + "?path=source-preview")
    parts = page.locator("#parts")
    force = parts.locator('#source-list input[value="WorldForce1"]')
    torque = parts.locator('#source-list input[value="WorldTorque1"]')
    hinge = parts.locator('input[value="Revolute1"]')
    position = parts.locator("#pose .position")
    vector = parts.locator("#pose .vector")
    parts.locator('input[value="Body1"]').uncheck()
    parts.locator('input[value="Body2"]').uncheck()
    empty = markers(page)
    force.check()
    expect(position).to_have_text("-1.5000, -0.4000, 1.8000 m")
    expect(vector).to_have_text("1.1000, 0.0000, 0.0000 N")
    assert markers(page) != empty
    torque.check()
    expect(force).to_be_checked()
    expect(position).to_have_text("-0.9000, -0.1600, 1.8000 m")
    expect(vector).to_have_text("0.0000, 0.2200, 0.0000 N·m")

    # Before a run the two source markers remain visible with arrows off.
    origins = markers(page)
    page.click("#force-vectors")
    force_only = markers(page)
    page.click("#torque-vectors")
    both = markers(page)
    page.click("#force-vectors")
    assert len({origins, force_only, both, markers(page)}) == 4
    page.click("#torque-vectors")
    assert markers(page) == origins

    runner.run(server[0] / "source-preview")
    expect(page.locator("#play")).to_be_enabled()
    before_seek = markers(page)
    page.locator("#seek").fill("0.25")
    expect(position).not_to_have_text("-0.9000, -0.1600, 1.8000 m")
    expect(vector).to_have_text("0.0000, 0.2200, 0.0000 N·m")
    assert markers(page) != before_seek

    # The hinge and torque share frame_b. Showing the hinge must keep the torque visible.
    torque_position = position.text_content()
    hinge.check()
    expect(position).to_have_text(torque_position)
    shared = markers(page)
    torque.uncheck()
    expect(hinge).to_be_checked()
    assert markers(page) != shared
    hinge.uncheck()
    expect(position).not_to_have_text("-1.5000, -0.4000, 1.8000 m")
    force.uncheck()
    assert markers(page) == empty
    expect(page.locator("#focus-body")).to_be_disabled()


def test_source_marker_at_zero_load_and_held_controller_values(page, server):
    data = circuit("Body1", "WorldForce1", wires=[
                   ("Body1.frame_a", "WorldForce1.frame_b")])
    data["blocks"][1]["controller"] = {"write": ["fx"]}
    data["controller_code"] = "WorldForce1_fx = time * 100"
    data["settings"].update(time_step=.01, end_time=.02, gravity=0)
    ProjectStore(server[0]).create("", "variable-load", data)
    runner.run(server[0] / "variable-load")
    page.goto(server[3] + "?path=variable-load")
    expect(page.locator("#play")).to_be_enabled()
    empty = markers(page)
    page.check('#source-list input[value="WorldForce1"]')
    vector = page.locator("#pose .vector")
    expect(vector).to_have_text("0.0000, 0.0000, 0.0000 N")
    assert markers(page) != empty
    # The mounting frame moves continuously, the commanded force changes only at samples.
    page.locator("#seek").fill("0.015")
    expect(vector).to_have_text("1.0000, 0.0000, 0.0000 N")
    page.locator("#seek").fill("0.02")
    expect(vector).to_have_text("2.0000, 0.0000, 0.0000 N")


def test_vector_toggles_follow_visible_contact_bodies_during_playback(page, server):
    data = circuit("Body1", "Fixed1", "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Fixed1.frame_b",
                                                     "ContactForce1.frame_b"),
    ])
    data["blocks"][0]["parameters"].update(shape=2, r_CM_x=.25)
    data["blocks"][0]["initial"] = {"z": -.01, "vz": 1}
    data["settings"].update(end_time=.025, gravity=0)
    ProjectStore(server[0]).create("", "contact-arrows", data)
    runner.run(server[0] / "contact-arrows")
    requests = []
    page.on("request", lambda r: requests.append(r.url)
            if "/api/mechanism/vectors?" in r.url else None)
    page.goto(server[3] + "?path=contact-arrows")
    expect(page.locator("#play")).to_be_enabled()
    empty = markers(page)
    assert not requests
    page.click("#force-vectors")
    expect(page.locator("#status span")).to_have_text("シミュレーション結果")
    force = markers(page)
    page.click("#torque-vectors")
    both = markers(page)
    page.click("#force-vectors")
    assert len({empty, force, both, markers(page)}) == 4
    page.click("#force-vectors")
    page.uncheck('#body-list input[value="Body1"]')
    assert markers(page) == empty
    page.check('#body-list input[value="Body1"]')
    assert markers(page) == both
    page.locator("#seek").fill("0.025")
    assert markers(page) == empty
    page.click("#stop")
    assert markers(page) == both
    assert len(requests) == 1


def test_vector_axes_origins_and_logarithmic_lengths(page):
    result = page.evaluate("""async () => {
        const {Camera, loadVectors, rotation} = await import('/static/build/mechanism-scene.js');
        const {drawVectors, projectVectors} = await import('/static/build/mechanism-vectors.js');
        const camera = new Camera();
        camera.yaw = camera.pitch = 0;
        const frame = {name: 'Joint', position: [2, 1, 0], axes: rotation([.5, .5, .5, .5])};
        const scene = {time: [0, 1], vectors: {reference: {force: 10, torque: 2},
          interfaces: [{name: 'Joint', kind: 'force', axis: [1, 0, 0], values: [1, -5]}], contacts: []}};
        const vector = loadVectors(scene, 1, [], [frame], new Set(['Joint']), true, false);
        const hidden = loadVectors(scene, 1, [], [frame], new Set(), true, false);
        const ctx = document.createElement('canvas').getContext('2d');
        const lengths = [], windings = [];
        ctx.lineTo = (x, y) => { if (x > 0 && !y) lengths.push(x); };
        ctx.ellipse = () => { const {a,b,c,d} = ctx.getTransform(); windings.push(Math.sign(a*d-b*c)); };
        const arrows = [0, 1, 10, 100].map(value => ({
          kind: 'force', position: [0,0,0], vector: [0,-value,0], reference: 10
        })).concat([-1, 1].map(sign => ({
          kind: 'torque', position: [0,0,0], vector: [sign,0,0], reference: 2
        })));
        drawVectors(ctx, projectVectors(camera, arrows, 500, 500));
        return {vector, hidden, lengths, windings};
    }""")
    assert result["vector"] == [
        dict(kind="force", position=[2, 1, 0], vector=[0, -5, 0], reference=10)]
    assert result["hidden"] == []
    small, medium, large = result["lengths"]
    assert 0 < small < medium < large
    assert large - medium < 2 * (medium - small)
    assert result["windings"] == [-1, 1]


def test_save_and_restore_camera_from_viewer_and_editor(page, server):
    root, _, _, url = server
    path = "camera-roundtrip"

    def saved_camera(project):
        folder = root / project
        assert not (folder / "camera.json").exists()
        return json.loads((folder / "diagram.json").read_bytes())["camera"]

    store = ProjectStore(root)
    store.create("", path, circuit("Body1"))
    file_command(page, "open")
    page.locator("#folders button", has_text=path).dblclick()
    expect(page.locator("#dialog")).not_to_be_visible()
    viewer = page.context.new_page()
    viewer.goto(url + "?path=" + path)
    viewport = viewer.locator("#viewport")
    expect(viewer.locator("#save-camera")).to_be_enabled()
    viewer.click("#look-negative-z")
    viewer.click("#focus-body")
    viewport.hover()
    viewer.mouse.wheel(0, 100)
    first = viewport.screenshot()
    viewer.keyboard.press("Control+s")
    expect(viewer.locator("#toast")).to_contain_text("保存しました")
    camera = saved_camera(path)
    assert camera.keys() == {"target", "distance", "yaw", "pitch"}
    assert camera["pitch"] == -math.pi / 2
    # A viewer save must reach the already-open editor without making it dirty.
    with page.expect_download() as download:
        file_command(page, "export")
    assert json.loads(download.value.path().read_bytes())["camera"] == camera
    expect(page.locator("#status")).to_contain_text("保存済み")
    viewer.reload()
    expect(viewer.locator("#save-camera")).to_be_enabled()
    assert viewport.screenshot() == first

    viewer.click("#look-x")
    viewer.click("#focus-origin")
    second = viewport.screenshot()
    assert second != first
    with page.expect_response(lambda r: r.url.endswith("/api/projects") and r.request.method == "PUT") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.ok
    expect(page.locator("#status")).to_contain_text("保存済み")
    assert saved_camera(path) == {
        **camera, "pitch": 0, "yaw": 0, "target": [0, 0, 0]}
    viewer.reload()
    expect(viewer.locator("#save-camera")).to_be_enabled()
    assert viewport.screenshot() == second
    viewer.click("#look-y")
    file_command(page, "saveAs")
    page.fill("#dirname", "camera-copy")
    page.click("#submit")
    expect(page.locator("#dialog")).not_to_be_visible()
    expect(page.locator("#status")).to_contain_text("保存済み")
    assert saved_camera("camera-copy")["yaw"] == math.pi / 2
    assert saved_camera(path)["yaw"] == 0


def test_imported_camera_and_unsaved_model_edits_survive_viewer_save(page, server):
    root, _, _, url = server
    data = circuit("Body1")
    data["camera"] = dict(target=[1, 2, 3], distance=5, pitch=0, yaw=1)
    page.set_input_files("#import-input", {
        "name": "imported-view.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    expect(page.locator("#canvas .block")).to_have_count(1)
    page.keyboard.press("Control+s")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file = root / "imported-view/diagram.json"
    assert json.loads(file.read_bytes()) == data
    page.fill("[data-setting=end_time]", "7")
    page.press("[data-setting=end_time]", "Enter")
    expect(page.locator("#status")).to_contain_text("未保存")
    viewer = page.context.new_page()
    viewer.goto(url + "?path=imported-view")
    expect(viewer.locator("#save-camera")).to_be_enabled()
    viewer.click("#look-negative-y")
    viewer.click("#save-camera")
    expect(viewer.locator("#toast")).to_contain_text("保存しました")
    viewer.close()
    current = json.loads(file.read_bytes())
    assert current["settings"] == data["settings"]
    assert current["camera"]["yaw"] == -math.pi / 2
    expect(page.locator("#status")).to_contain_text("未保存")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads(file.read_bytes())
    assert saved["settings"]["end_time"] == 7 and saved["camera"] == current["camera"]
    assert not (file.parent / "camera.json").exists()


def test_live_mechanism_and_camera(page, server):
    store = ProjectStore(server[0])
    data = json.loads((ROOT / "documents/guides/multibody.json").read_bytes())
    saved = store.create("", "motion-preview", data)
    page.goto(server[3] + "?path=motion-preview")
    expect(page.locator("#status")).to_contain_text("初期姿勢")
    expect(page.locator("#no-results")).to_have_text("実行後に動きを再生できます。")
    expect(page.locator("#empty-model")).to_be_hidden()
    expect(page.locator("#play")).to_be_disabled()
    parts = page.locator("#parts #part-list")
    expect(parts.locator('input[value="Body1"]')).to_be_checked()
    expect(parts.locator('input[value="Body2"]')).to_be_checked()
    viewport = page.locator("#viewport")
    parts.locator(".part-name").filter(has_text="Body2").click()
    expect(parts.locator("input:checked")).to_have_count(2)
    active = page.locator("#parts #pose")
    expect(active.locator("strong")).to_have_text("Body2")
    original = viewport.screenshot()
    page.keyboard.press("f")
    focused = viewport.screenshot()
    assert focused != original
    page.keyboard.press("o")
    assert viewport.screenshot() != focused
    speed = page.locator("#camera-speed")
    expect(speed).to_have_value("2")
    viewport.hover()
    page.mouse.down(button="right")
    page.mouse.wheel(0, -100)
    expect(speed).to_have_value("5")
    page.keyboard.down("w")
    page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    page.keyboard.up("w")
    page.mouse.up(button="right")
    moved = viewport.screenshot()
    page.keyboard.press("o")
    assert viewport.screenshot() != moved

    # Use a patch of the world grid away from the bodies to detect camera jumps.
    def grid_view():
        rect = viewport.bounding_box()
        return page.screenshot(clip={"x": rect["x"] + 20, "y": rect["y"] + rect["height"] / 2,
                                     "width": 150, "height": 100})

    # Save a change in another client while the 3D viewer remains open.
    parts.locator('input[value="Body1"]').uncheck()
    before_save = grid_view()
    data["blocks"][-1]["parameters"].update(shape=2, lengthZ=1.6, red=100)
    saved = store.save("motion-preview", data, saved["revision"])
    expect(active.locator(".dimensions")).to_contain_text("1.6")
    expect(parts.locator('input[value="Body1"]')).not_to_be_checked()
    expect(active.locator(".swatch")).to_have_css(
        "background-color", "rgb(100, 124, 40)")
    assert grid_view() == before_save
    quaternion = active.locator(".quaternion")
    initial = quaternion.text_content()
    runner.run(server[0] / "motion-preview")
    expect(page.locator("#play")).to_be_enabled()
    expect(page.locator("#no-results")).to_be_hidden()
    page.locator("#seek").fill("1")
    expect(page.locator("#time")).to_have_text("1.000 s")
    expect(quaternion).not_to_have_text(initial)
    page.click("#play")
    expect(page.locator("#time")).not_to_have_text("1.000 s")
    page.click("#stop")
    expect(page.locator("#time")).to_have_text("0.000 s")
    expect(quaternion).to_have_text(initial)

    # A save also keeps the camera steady when the tracked body's center changes.
    page.click("#follow")
    before_save = grid_view()
    data["blocks"][-1]["parameters"].update(shape=0, lengthZ=1.1)
    store.save("motion-preview", data, saved["revision"])
    expect(page.locator("#play")).to_be_disabled()
    expect(page.locator("#status")).to_contain_text("初期姿勢")
    expect(page.locator("#no-results")).to_contain_text("計算後にモデルが更新されました")
    expect(active.locator(".dimensions")).to_contain_text("1.1")
    expect(page.locator("#follow")).to_have_attribute("aria-pressed", "true")
    assert grid_view() == before_save
    page.click("#fit")
    assert grid_view() != before_save
