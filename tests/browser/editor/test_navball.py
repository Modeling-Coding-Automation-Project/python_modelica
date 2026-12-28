"""The Navball instruments use the active frame, regardless of the camera target."""

import numpy as np

from src.python_modelica.projects import ProjectStore
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def test_navball_selection_camera_and_language(page, server):
    diagram = circuit("Body1", "Body2")
    diagram["blocks"][0]["initial"] = dict(vx=3, vy=4, qw=1, qz=1)
    diagram["blocks"][1]["initial"] = dict(vz=-2, qw=1, qx=1)
    ProjectStore(server[0]).create("", "instruments", diagram)
    page.goto(server[3] + "?path=instruments")
    button = page.get_by_role("button", name="Navballを表示")
    panel = page.locator("#navball")
    expect(button).to_have_attribute("aria-pressed", "false")
    expect(panel).to_be_hidden()
    button.click()
    expect(panel).to_be_visible()
    expect(panel.locator("canvas")).to_have_count(2)
    expect(page.locator("#nav-part")).to_have_text("Body1")
    expect(page.locator("#nav-speed")).to_have_text("5.00")
    expect(page.locator(".nav-components > span span")).to_have_text(["3.00", "4.00", "0.00"])
    expect(page.locator("#nav-attitude-azimuth")).to_have_text("90.0°")
    expect(page.locator("#nav-direction-azimuth")).to_have_text("53.1°")
    expect(page.locator("#nav-direction-separation")).to_have_text("36.9°")
    page.click("#follow-position")
    page.click('.part-name[title="Body2"]')
    expect(page.locator("#following strong")).to_have_text("Body1")
    expect(page.locator("#nav-part")).to_have_text("Body2")
    expect(page.locator("#nav-speed")).to_have_text("2.00")
    expect(page.locator("#nav-attitude-roll")).to_have_text("90.0°")
    expect(page.locator("#nav-direction-azimuth")).to_have_text("—")
    expect(page.locator("#nav-direction-elevation")).to_have_text("-90.0°")
    expect(page.locator("#nav-direction-separation")).to_have_text("90.0°")
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(panel.locator(".nav-title")).to_have_text(["Attitude", "Velocity direction"])
    page.locator('#body-list input[value="Body1"]').uncheck()
    page.locator('#body-list input[value="Body2"]').uncheck()
    expect(panel).to_be_hidden()
    page.locator('#body-list input[value="Body1"]').check()
    expect(panel).to_be_visible()
    page.get_by_role("button", name="Show Navball").click()
    expect(panel).to_be_hidden()


def test_navball_seeks_interpolates_and_handles_poles_and_stops(page, server):
    ProjectStore(server[0]).create("", "nav-play", circuit("Body1"))
    # These samples keep the same position. Measured speeds take precedence over differencing.
    zeros = np.zeros(3)
    half = np.sqrt(.5)
    np.savez(server[0] / "nav-play" / "result.npz", time=np.arange(3.0),
             Body1_x=zeros, Body1_y=zeros, Body1_z=zeros,
             Body1_vx=[6., 0., 0.], Body1_vy=[0., -8., 0.], Body1_vz=zeros,
             Body1_qw=[1., half, half], Body1_qx=zeros, Body1_qy=[0., -half, half], Body1_qz=zeros)
    page.goto(server[3] + "?path=nav-play")
    seek = page.locator("#seek")
    expect(seek).to_be_enabled()
    page.click("#toggle-navball")
    expect(page.locator("#nav-speed")).to_have_text("6.00")
    expect(page.locator("#nav-direction-separation")).to_have_text("0.0°")
    seek.fill("0.5")
    expect(page.locator("#nav-speed")).to_have_text("5.00")
    expect(page.locator("#nav-attitude-elevation")).to_have_text("45.0°")
    expect(page.locator("#nav-direction-azimuth")).to_have_text("306.9°")
    expect(page.locator("#nav-direction-separation")).to_have_text("64.9°")
    seek.fill("1")
    expect(page.locator("#nav-attitude-azimuth")).to_have_text("—")
    expect(page.locator("#nav-attitude-roll")).to_have_text("—")
    expect(page.locator("#nav-attitude-elevation")).to_have_text("90.0°")
    expect(page.locator("#nav-direction-azimuth")).to_have_text("270.0°")
    # At opposite poles both hemispheres fill the dial, with no artificial horizon through its center.
    sample = "canvas => canvas.getContext('2d').getImageData(214, 218, 1, 1).data[2]"
    sky = page.locator("#nav-attitude").evaluate(sample)
    seek.fill("2")
    expect(page.locator("#nav-speed")).to_have_text("0.00")
    expect(page.locator("#nav-attitude-elevation")).to_have_text("-90.0°")
    assert page.locator("#nav-attitude").evaluate(sample) < sky
    expect(page.locator("#nav-direction ~ .nav-angle b")).to_have_text(["—", "—", "—"])
    page.click("#stop")
    expect(page.locator("#nav-speed")).to_have_text("6.00")


def test_navball_source_shows_motion_not_applied_force(page, server):
    diagram = circuit("Body1", "WorldForce1", wires=[("Body1.frame_a", "WorldForce1.frame_b")])
    ProjectStore(server[0]).create("", "nav-source", diagram)
    np.savez(server[0] / "nav-source" / "result.npz", time=[0., 1.],
             Body1_x=[0., .001], Body1_y=[0., -1e-7], Body1_z=[0., 0.],
             Body1_qw=[1., 1.], Body1_qx=[0., 0.], Body1_qy=[0., 0.], Body1_qz=[0., 0.])
    page.goto(server[3] + "?path=nav-source")
    expect(page.locator("#seek")).to_be_enabled()
    page.click("#toggle-navball")
    page.click('.part-name[title="WorldForce1"]')
    page.locator("#seek").fill("0.5")
    expect(page.locator("#nav-part")).to_have_text("WorldForce1")
    expect(page.locator("#nav-speed")).to_have_text("1.0e-3")
    expect(page.locator("#nav-direction-azimuth")).to_have_text("0.0°")
