"""A deforming beam remains one selectable part throughout playback."""

from math import pi

import pytest

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def test_select_and_scrub_flexible_beam(page, server):
    data = circuit("Fixed1", "FlexibleBeam1", "WorldForce1", wires=[
        ("Fixed1.frame_b", "FlexibleBeam1.frame_a"), ("FlexibleBeam1.frame_b",
                                                      "WorldForce1.frame_b"),
    ])
    data["settings"].update(end_time=.08, gravity=0)
    data["camera"] = dict(target=[0, 0, .5], distance=2, yaw=pi / 2, pitch=0)
    data["blocks"][2]["parameters"]["fx"] = 8
    ProjectStore(server[0]).create("", "beam-view", data)
    runner.run(server[0] / "beam-view")
    page.goto(server[3] + "?path=beam-view")
    seek = page.locator("#seek")
    expect(seek).to_be_enabled()
    expect(page.locator("#body-list .part-row")).to_have_count(1)
    beam = page.locator('.part-name[title="FlexibleBeam1"]')
    expect(beam).to_contain_text("柔軟梁")
    page.locator('.part-name[title="WorldForce1"]').click()
    page.locator("#viewport").click()
    expect(beam).to_have_attribute("aria-current", "true")
    position = page.locator("#pose .position")
    expect(position).to_have_text("0.0000, 0.0000, 1.0000 m")
    seek.fill("0.08")
    assert float(position.text_content().split(",")[0]) > .01
    # The root stays clamped while the tip moves. A single rigid transform
    # would leave the mesh unchanged in the local coordinate system.
    result = page.evaluate("""async () => {
      const {poses} = await import('/static/build/mechanism-scene.js');
      const scene = await (await fetch('/api/mechanism?path=beam-view')).json();
      const [a] = poses(scene, 0), [b] = poses(scene, .08);
      return [b.sections[0].position, b.vertices.every(Number.isFinite),
              b.vertices.some((v, i) => Math.abs(v - a.vertices[i]) > 1e-3)];
    }""")
    assert result[0] == pytest.approx([0, 0, 0])
    assert result[1:] == [True, True]


def test_rectangular_section_follows_the_local_twist(page, server):
    data = circuit("Fixed1", "FlexibleBeam1", wires=[
                   ("Fixed1.frame_b", "FlexibleBeam1.frame_a")])
    data["blocks"][1]["parameters"].update(
        elements=2, displayWidth=.2, displayThickness=.04, initialRotations=[[0, 0, pi / 2], [0, 0, -pi / 2]])
    ProjectStore(server[0]).create("", "plate-view", data)
    page.goto(server[3] + "?path=plate-view")
    result = page.evaluate("""async () => {
      const {poses} = await import('/static/build/mechanism-scene.js');
      const scene = await (await fetch('/api/mechanism?path=plate-view&preview=1')).json();
      const [{vertices}] = poses(scene, 0);
      // The mesh is expressed in the tip frame. Only the middle section turns 90 degrees.
      return [-1, -.5, 0].map(z => {
        let x = 0, y = 0;
        for (let i = 0; i < vertices.length; i += 9) {
          if (Math.abs(vertices[i+2] - z) > 1e-6) continue;
          x = Math.max(x, Math.abs(vertices[i]));
          y = Math.max(y, Math.abs(vertices[i+1]));
        }
        return [x, y];
      }).flat();
    }""")
    assert result == pytest.approx([.1, .02, .02, .1, .1, .02])
