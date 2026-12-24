"""Recover a truncated mechanism-viewer transfer without discarding its prefix."""

from src.python_modelica.projects import ProjectStore
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def test_resume_truncated_mesh(page, server):
    diagram = circuit("Body1")
    body, = diagram["blocks"]
    body["parameters"]["shape"] = 3
    body["mesh"] = "./Quadcopter_3D_model/Exports/Prop_FL_CW.fbx"
    ProjectStore(server[0]).create("", "mesh-resume", diagram)
    page.goto(server[3] + "?path=mesh-resume")
    expect(page.locator("#body-list input")).to_have_count(1)
    matches = page.evaluate("""async () => {
        const {fetchMesh} = await import('/static/build/mechanism-scene.js');
        const scene = await (await fetch('/api/mechanism?path=mesh-resume')).json();
        const url = scene.bodies[0].mesh;
        const send = window.fetch;
        const original = await send(url);
        const bytes = new Uint8Array(await original.arrayBuffer());
        const results = [];
        for (const interrupted of [false, true]) {
            const offsets = [];
            window.fetch = (request, options) => {
                if (request !== url) {
                    if (String(request).startsWith(url + '&offset=')) {
                        offsets.push(Number(new URL(request, location.href).searchParams.get('offset')));
                    }
                    return send(request, options);
                }
                let first = true;
                return new Response(new ReadableStream({ pull(controller) {
                    if (first) controller.enqueue(bytes.slice(0, 108));
                    else if (interrupted) controller.error(new TypeError('connection dropped'));
                    else controller.close(); // Complete triangle, but missing the rest of the mesh.
                    first = false;
                }}), {headers: original.headers});
            };
            const received = await fetchMesh(url, new AbortController().signal);
            const restored = new Uint8Array(received.buffer);
            results.push(offsets[0] === 108 && bytes.length === restored.length &&
                         bytes.every((v, i) => restored[i] === v));
        }
        window.fetch = send;
        return results;
    }""")
    assert matches == [True, True]
