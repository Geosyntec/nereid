import json

import pytest

from nereid.models import land_surface_models
from nereid.tests.utils import poll_testclient_url


@pytest.mark.parametrize("details", ["true", "false"])
@pytest.mark.parametrize("n_rows", [10, 50, 500])
@pytest.mark.parametrize("n_nodes", [5, 50, 100])
def test_post_land_surface_loading(
    land_surface_loading_responses, details, n_rows, n_nodes
):
    key = details, n_rows, n_nodes
    post_response = land_surface_loading_responses[key]

    assert post_response.status_code == 200, post_response
    prjson = post_response.json()
    assert land_surface_models.LandSurfaceResponse(**prjson)
    assert prjson["status"].lower() != "failure"


@pytest.mark.parametrize("details", ["true", "false"])
@pytest.mark.parametrize("n_rows", [10, 50, 500])
@pytest.mark.parametrize("n_nodes", [5, 50, 100])
def test_get_land_surface_loading(
    client, land_surface_loading_responses, details, n_rows, n_nodes
):
    key = details, n_rows, n_nodes
    post_response = land_surface_loading_responses[key]
    assert post_response.status_code == 200, post_response.content

    prjson = post_response.json()
    grjson = prjson

    if prjson.get("result_route"):
        result_route = prjson["result_route"]

        get_response = client.get(result_route)
        assert get_response.status_code == 200, get_response.content

        grjson = get_response.json()
    try:
        assert land_surface_models.LandSurfaceResponse(**prjson)
        assert grjson["task_id"] == prjson["task_id"]
        assert grjson["result_route"] == prjson["result_route"]
        assert grjson["status"].lower() != "failure"

        if grjson["status"].lower() == "success":  # pragma: no branch
            assert len(grjson["data"]["summary"]) <= n_nodes
            if details == "true":
                assert len(grjson["data"]["details"]) == n_rows
            else:
                assert grjson["data"]["details"] is None
    except AssertionError:  # pragma: no cover
        print(json.dumps(grjson, indent=2))
        raise


def test_land_surface_details_failed_join(client):
    """A surface_key that is not in the reference data has no surface_id to report.

    It must be null, not the text "nan" or "0". The other fields hold the values that
    the calculation used.
    """
    area = {"area_acres": 2.0, "imp_area_acres": 1.0}
    payload = {
        "land_surfaces": [
            {"node_id": "0", "surface_key": "10101100-RESMF-A-5", **area},
            {"node_id": "1", "surface_key": "NOT_A_SURFACE_KEY", **area},
        ]
    }

    response = client.post("api/v1/land_surface/loading?details=true", json=payload)
    assert response.status_code == 200, response.content

    result_route = response.json()["result_route"]
    if result_route:
        response = poll_testclient_url(client, result_route)
        assert response.status_code == 200, response.content

    data = response.json()["data"]
    joined, failed = sorted(data["details"], key=lambda dct: dct["node_id"])

    assert joined["surface_id"] == "10101100-RESMF-A-5"
    assert joined["is_developed"] is True
    assert joined["runoff_volume_cuft"] > 0

    assert failed["surface_id"] is None
    assert failed["is_developed"] is False
    assert failed["runoff_volume_cuft"] == 0

    assert any("land_surface_table" in msg for msg in data["errors"])
