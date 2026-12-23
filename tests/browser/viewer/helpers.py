"""Signal and plot selectors for the results viewer."""

PROJECT = "実験/回路 A"
PLOTS = "#graphs .js-plotly-plot"


def signal(page, key):
    return page.locator(f'#list input[type="checkbox"][value="{key}"]')


def filter_quantity(page, kind=""):
    """Show only one variable type, or all types when kind is empty."""
    page.click("#quantity-toggle")
    page.check('#quantity [data-kind=""]')
    if kind:
        page.check(f'#quantity [data-kind="{kind}"]')
    page.keyboard.press("Escape")


def plot_bounds(page, selector, index=0):
    # The first ResizeObserver callback replaces the original SVG rect. Measure
    # the attached plot in one frame so the drag cannot land on the header.
    return page.wait_for_function("""([selector, index]) => {
        const rect = document.querySelectorAll(selector)[index]?.getBoundingClientRect()
        return rect?.width && rect.height && rect.toJSON()
    }""", arg=[selector, index]).json_value()
