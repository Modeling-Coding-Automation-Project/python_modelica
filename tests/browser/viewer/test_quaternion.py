"""One checkbox and one four-trace panel per orientation."""

import numpy as np

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit


def test_nested_subsystem_search_reveals_a_hidden_orientation_without_losing_selection(page, server):
    def group(key, name, child):
        diagram = dict(version=1, blocks=[child], connections=[])
        return dict(id=key, name=name, type="Subsystem", diagram=diagram,
                    x=0, y=0, rotation=0, parameters={})

    url, store = server
    data = circuit()
    for side in ("Left", "Right"):
        body, = circuit("Body1")["blocks"]
        body["id"] = side + "_body"
        link = group(side + "_link", "Link", body)
        data["blocks"].append(group(side, side, link))
    # Root blocks may be listed before the nested blocks that precede them in the result.
    data["blocks"].extend(circuit("Body1")["blocks"])
    data["settings"].update(time_step=.01, end_time=.01)
    project = store.create("", "nested-bodies", data)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=nested-bodies")

    left = page.locator('#list > details[data-subsystem="Left"]')
    link = left.locator(':scope > details[data-subsystem="Left.Link"]')
    expect(link.locator(":scope > summary strong")).to_have_text("Link")
    expect(link.locator(
        ':scope > details[data-block="Left.Link.Body1"] > summary strong')).to_have_text("Body1")
    orientation = signal(page, "Left.Link.Body1_q")
    orientation.check()
    names = [f"Left.Link.Body1.q{k}" for k in "wxyz"]
    expect(page.locator(".legend button span")).to_have_text(names)
    link.locator(":scope > summary").click()
    expect(orientation).to_be_hidden()
    expect(signal(page, "Right.Link.Body1_q")).to_be_visible()
    left.locator(":scope > summary").click()
    expect(link).to_be_hidden()

    # Filtering opens both ancestors of this component's grouped quaternion.
    page.fill("#filter", "left.link.body1.qx")
    expect(page.locator("#list .signal:visible input")
           ).to_have_value("Left.Link.Body1_q")
    expect(orientation).to_be_checked()
    expect(page.locator(
        '#list details[data-subsystem="Right"]')).to_be_hidden()
    page.fill("#filter", "")
    expect(link).to_be_hidden()
    left.locator(":scope > summary").click()
    expect(orientation).to_be_hidden()
    link.locator(":scope > summary").click()
    expect(orientation).to_be_checked()
    expect(signal(page, "Right.Link.Body1_q")).not_to_be_checked()
    expect(page.locator(".legend button span")).to_have_text(names)

    collapse = page.get_by_role("button", name="すべて折りたたむ")
    expand = page.get_by_role("button", name="すべて展開")
    collapse.click()
    expect(page.locator("#list details[open]")).to_have_count(0)
    expect(orientation).to_be_hidden()
    expect(page.locator(".legend button span")).to_have_text(names)

    page.fill("#filter", "left.link.body1.qx")
    expect(orientation).to_be_visible()
    collapse.click()
    expect(orientation).to_be_hidden()
    expand.press("Space")
    expect(orientation).to_be_visible()
    expect(page.locator("#list details[hidden][open]")).to_have_count(0)
    page.fill("#filter", "no-matching-signal")
    expect(expand).to_be_disabled()
    expect(collapse).to_be_disabled()
    page.fill("#filter", "")
    expect(page.locator("#list details[open]")).to_have_count(0)
    expand.click()
    expect(page.locator("#list details:not([open])")).to_have_count(0)
    expect(orientation).to_be_visible()
    expect(orientation).to_be_checked()


def test_quaternions_stay_together_in_every_layout(page, server):
    url, store = server
    data = circuit("Spherical1", "Body1", wires=[
                   ("Spherical1.frame_b", "Body1.frame_a")])
    data["blocks"][0]["initial"] = dict(wx=1, wy=2, wz=3)
    data["settings"].update(time_step=0.01, end_time=0.1, gravity=0)
    project = store.create("", "quaternions", data)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=quaternions")
    filter_quantity(page, "quaternion")
    expect(page.locator("#list .signal:visible")).to_have_count(2)
    page.fill("#filter", "Body1.qx")
    expect(page.locator("#list .signal:visible")).to_have_count(1)
    page.click("#check-all")
    expect(signal(page, "Body1_q")).to_be_checked()
    expect(page.locator(PLOTS)).to_have_count(1)
    page.fill("#filter", "")
    signal(page, "Spherical1_q").check()
    for layout in ("individual", "stack", "side", "overlay"):
        page.click("#" + layout)
        plots = page.locator(PLOTS)
        expect(plots).to_have_count(2)
        names = plots.evaluate_all(
            "els => els.map(el => el.data.map(trace => trace.name))")
        assert sorted(names) == [[f"{name}.q{k}" for k in "wxyz"]
                                 for name in ("Body1", "Spherical1")]

    signal(page, "Spherical1_q").uncheck()
    expect(page.locator(PLOTS)).to_have_count(1)
    page.locator(".legend button").nth(1).click()
    expect(page.locator("#line-label")).to_have_value("Body1.qx")
    page.fill("#line-label", "X")
    page.click("#style-form .primary")
    page.select_option("#x-axis", "Body1_qy")
    expect(page.locator(".legend button span")).to_have_text(
        ["Body1.qw", "X", "Body1.qy", "Body1.qz"])
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    csv = download.value.path()
    keys = ["time", "Body1_qw", "Body1_qx", "Body1_qy", "Body1_qz"]
    assert csv.read_text().splitlines()[0] == ",".join(keys)
    with np.load(store.root / "quaternions/result.npz", allow_pickle=False) as result:
        np.testing.assert_array_equal(np.loadtxt(csv, delimiter=",", skiprows=1, unpack=True),
                                      [result[k] for k in keys])
    signal(page, "Body1_q").uncheck()
    expect(page.locator(".plot-card")).to_have_count(0)
