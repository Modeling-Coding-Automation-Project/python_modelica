"""Signal and plot selectors for the results viewer."""

PROJECT = "実験/回路 A"
PLOTS = "#graphs .js-plotly-plot"


def signal(page, key):
    return page.locator(f'#list input[type="checkbox"][value="{key}"]')
