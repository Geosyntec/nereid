"""Bad input must get a clear answer, and it must not cause a server error. A request
that can be solved is solved, with a message about the part that was not used."""

import json
from copy import deepcopy

import pytest

from nereid.tests.utils import poll_testclient_url

GRAPH = {
    "directed": True,
    "nodes": [{"id": "land"}, {"id": "bmp"}, {"id": "outfall"}],
    "edges": [
        {"source": "land", "target": "bmp"},
        {"source": "bmp", "target": "outfall"},
    ],
}
LAND_SURFACE = {
    "node_id": "land",
    "surface_key": "10101200-RESMF-A-5",
    "area_acres": 9.0,
    "imp_area_acres": 5.0,
}
SIZED = {"ref_data_key": "10101200", "design_storm_depth_inches": 0.85}
FACILITIES = {
    "no_treatment": {},
    "not_a_facility_type": {},
    "bioretention_simple": {"captured_pct": 80, "retained_pct": 20},
    "infiltration_simple": {"captured_pct": 80, "retained_pct": 80},
    "hydrodynamic_separator_simple": {"captured_pct": 80},
    "bioretention": {
        **SIZED,
        "total_volume_cuft": 5800,
        "retention_volume_cuft": 3500,
        "area_sqft": 1300,
        "media_filtration_rate_inhr": 12,
        "hsg": "a",
    },
    "sand_filter": {
        **SIZED,
        "total_volume_cuft": 5000,
        "area_sqft": 2700,
        "media_filtration_rate_inhr": 12,
    },
    "wet_detention": {
        **SIZED,
        "pool_volume_cuft": 5550,
        "treatment_volume_cuft": 2500,
    },
    "low_flow_facility": {**SIZED, "treatment_rate_cfs": 5.0},
    "swale": {
        **SIZED,
        "treatment_rate_cfs": 0.55,
        "area_sqft": 15600,
        "depth_ft": 1.5,
        "hsg": "b",
    },
}


def facility(facility_type, **kwargs):
    base = {"node_id": "bmp", "facility_type": facility_type}
    return base | FACILITIES[facility_type] | kwargs


def without(dct, key):
    return {k: v for k, v in dct.items() if k != key}


def post(client, route, payload):
    # json.dumps writes NaN and Infinity, which the test client's `json` refuses.
    response = client.post(
        f"api/v1/{route}",
        content=json.dumps(payload),
        headers={"content-type": "application/json"},
    )
    if response.status_code == 200 and response.json().get("result_route"):
        response = poll_testclient_url(client, response.json()["result_route"])
    return response


def solve(client, **kwargs):
    payload = {"graph": GRAPH, "land_surfaces": [LAND_SURFACE], **kwargs}
    return post(client, "watershed/solve", payload)


@pytest.mark.parametrize("field", ["area_acres", "imp_area_acres"])
@pytest.mark.parametrize("details", ["true", "false"])
def test_nan_land_surface_area(client, details, field):
    payload = {"land_surfaces": [LAND_SURFACE | {field: float("nan")}]}

    response = post(client, f"land_surface/loading?details={details}", payload)

    assert response.status_code == 422, response.content
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "land_surfaces", 0, field]
    assert error["input"] is None  # JSON has no NaN.


@pytest.mark.parametrize("bad", ["null", "missing"])
@pytest.mark.parametrize(
    "route",
    ["network/validate", "network/solution_sequence", "network/subgraph", "watershed"],
)
def test_graph_node_without_an_id(client, route, bad):
    graph = deepcopy(GRAPH)
    graph["nodes"][1] = {"id": None} if bad == "null" else {}

    if route == "watershed":
        response = solve(client, graph=graph)
    elif route == "network/subgraph":
        response = post(client, route, {"graph": graph, "nodes": [{"id": "bmp"}]})
    else:
        response = post(client, route, graph)

    assert response.status_code == 422, response.content


@pytest.mark.parametrize("field", ["node_id", "facility_type"])
def test_facility_without_an_id_or_type(client, field):
    facilities = [facility("sand_filter"), without(facility("sand_filter"), field)]

    response = solve(client, treatment_facilities=facilities)

    assert response.status_code == 422, response.content
    assert "facility 1" in response.json()["detail"][0]["msg"]


@pytest.mark.parametrize("facilities", [5, "text", [5], [None]])
@pytest.mark.parametrize("route", ["treatment_facility/validate", "watershed"])
def test_facilities_that_are_not_records(client, route, facilities):
    if route == "watershed":
        response = solve(client, treatment_facilities=facilities)
    else:
        response = post(client, route, {"treatment_facilities": facilities})

    assert response.status_code == 422, response.content
    assert "treatment_facilities" in response.json()["detail"][0]["loc"]


@pytest.mark.parametrize(
    "route",
    [
        "network/solution_sequence?min_branch_size=1",
        "network/solution_sequence?min_branch_size=0",
        "network/solution_sequence?min_branch_size=-1",
    ],
)
def test_solution_sequence_branch_size_must_be_at_least_2(client, route):
    assert post(client, route, GRAPH).status_code == 422


@pytest.mark.parametrize("npi", ["0", "-1", "nan", "inf"])
@pytest.mark.parametrize("route", ["subgraph", "solution_sequence"])
def test_image_size_must_be_positive(client, async_mode, route, npi):
    if async_mode:
        url = f"api/v1/network/{route}/some-task-id/img?npi={npi}"
        assert client.get(url).status_code == 422
    else:
        payload = {"graph": GRAPH, "nodes": [{"id": "bmp"}]}
        payload = payload if route == "subgraph" else GRAPH
        response = client.post(f"api/v1/network/{route}/img?npi={npi}", json=payload)
        assert response.status_code == 422
