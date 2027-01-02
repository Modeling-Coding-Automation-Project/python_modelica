"""The mixture editor previews the same SI values used in a simulation."""

from src.python_modelica.app import create_app
from src.python_modelica.blocks.gas_properties import defaults, get_fluid
from src.python_modelica.i18n import COOKIE
from src.python_modelica.projects import DesktopProjectStore


def test_gas_preview():
    client = create_app(DesktopProjectStore(lambda mode: None)).test_client()
    client.set_cookie(COOKIE, "en")
    config = defaults()
    config["components"][0]["cp"][2][1] = 1100
    params = dict(config=config, pressure=110000, temperature=300)
    result = client.post("/api/gas/preview", json=params)
    assert result.status_code == 200
    gas = get_fluid(config)
    assert result.json["cp"] == gas.cp(300)
    assert result.json["density"] == 110000 / (gas.R * 300)
    assert [300, gas.cp(300)] in result.json["cp_table"]
    assert result.json["reference_temperature"] == 293.15

    for bad in [{"config": None}, {"temperature": -1}, {"temperature": 5000}, {"pressure": 0},
                {"pressure": True}, {"pressure": None}]:
        response = client.post("/api/gas/preview", json={**params, **bad})
        assert response.status_code == 400
        assert response.json["error"]
    config["components"].pop()
    response = client.post("/api/gas/preview", json=params)
    assert response.status_code == 400
    assert "three gas components" in response.json["error"]
