"""Bad input must get a clear answer, and it must not cause a server error. A request
that can be solved is solved, with a message about the part that was not used."""

import json
from copy import deepcopy

import pytest

from nereid.models.treatment_facility_models import (
    TREATMENT_FACILITY_MODELS,
    TreatmentFacilities,
)
from nereid.models.watershed_models import Watershed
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


def with_value(dct, key, value):
    return without(dct, key) if value == "missing" else dct | {key: value}


@pytest.mark.parametrize(
    "field, value",
    [
        ("node_id", None),
        ("node_id", "missing"),
        ("node_id", ""),
        ("facility_type", None),
        ("facility_type", "missing"),
        ("facility_type", ""),
        ("facility_type", float("nan")),
        ("facility_type", float("inf")),
    ],
)
@pytest.mark.parametrize("route", ["treatment_facility/validate", "watershed"])
def test_facility_without_an_id_or_type(client, route, field, value):
    good = facility("sand_filter")
    facilities = [good, with_value(good, field, value)]

    if route == "watershed":
        response = solve(client, treatment_facilities=facilities)
    else:
        response = post(client, route, {"treatment_facilities": facilities})

    assert response.status_code == 422, response.content
    # Each facility type in the union adds errors. The first one must be the useful one.
    loc = response.json()["detail"][0]["loc"]
    assert loc == ["body", "treatment_facilities", 1, "Facility", field]


@pytest.mark.parametrize("model", [Watershed, TreatmentFacilities])
def test_request_docs_list_the_facility_types(model):
    schema = model.model_json_schema()["properties"]["treatment_facilities"]
    documented = json.dumps(schema)

    for facility_model in TREATMENT_FACILITY_MODELS:
        assert f'/{facility_model.__name__}"' in documented


@pytest.mark.parametrize("node_id", [None, "", float("nan"), ["bmp"]])
@pytest.mark.parametrize(
    "table, record",
    [
        ("land_surfaces", LAND_SURFACE),
        ("treatment_sites", facility("bioretention_simple", area_pct=75)),
    ],
)
def test_node_id_that_is_not_an_id(client, table, record, node_id):
    response = solve(client, **{table: [record, record | {"node_id": node_id}]})

    assert response.status_code == 422, response.content
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", table, 1, "node_id"]


@pytest.mark.parametrize("facility_type", [None, "", float("nan")])
def test_treatment_site_without_a_type(client, facility_type):
    site = facility("bioretention_simple", area_pct=75)

    response = solve(client, treatment_sites=[site | {"facility_type": facility_type}])

    assert response.status_code == 422, response.content
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "treatment_sites", 0, "facility_type"]


@pytest.mark.parametrize(
    "facility_type, in_config",
    [
        ("bioretention_simple", True),
        ("no_treatment", True),
        ("not_a_facility_type", False),
        ("Biofiltration", False),  # a `tmnt_performance_facility_type`
    ],
)
def test_treatment_site_uses_the_values_as_entered(client, facility_type, in_config):
    entered = {"area_pct": 40, "captured_pct": 80, "retained_pct": 20}
    record = {"node_id": "bmp", "facility_type": facility_type, **entered}

    solved = solve(client, treatment_sites=[record])
    valid = post(client, "treatment_site/validate", {"treatment_sites": [record]})

    assert solved.status_code == valid.status_code == 200
    (node,) = (n for n in solved.json()["data"]["results"] if n["node_id"] == "bmp")
    (site,) = valid.json()["data"]["treatment_sites"]
    for result in [node, site]:
        first = result["treatment_facilities"][0]
        assert {k: first[k] for k in record} == record
        errors = result.get("errors") or []
        assert len(errors) == (0 if in_config else 1)
        assert all("ERROR" in e and facility_type in e for e in errors)
    assert node["captured_pct"] == pytest.approx(0.40 * 80)
    assert node["retained_pct"] == pytest.approx(0.40 * 20)


def test_facility_keeps_its_type_when_other_fields_are_sent(client):
    """These fields fit a dry extended detention better than they fit a sand filter."""
    plain = facility("sand_filter")
    other_fields = {
        "retention_volume_cuft": 100,
        "treatment_drawdown_time_hr": 48,
        "hsg": "d",
    }

    captured = []
    for record in [plain, plain | other_fields]:
        response = solve(client, treatment_facilities=[record])
        assert response.status_code == 200, response.content
        results = response.json()["data"]["results"]
        (node,) = (n for n in results if n["node_id"] == "bmp")
        assert node.get("errors") is None
        captured.append(node["captured_pct"])

    assert captured[0] == captured[1] > 0


@pytest.mark.parametrize("facility_type", [5, "not_a_facility_type"])
def test_facility_with_an_unknown_type_gets_no_treatment(client, facility_type):
    record = facility("sand_filter") | {"facility_type": facility_type}

    solved = solve(client, treatment_facilities=[record])
    valid = post(
        client, "treatment_facility/validate", {"treatment_facilities": [record]}
    )

    assert solved.status_code == valid.status_code == 200
    (node,) = (n for n in solved.json()["data"]["results"] if n["node_id"] == "bmp")
    for result in [node, *valid.json()["data"]["treatment_facilities"]]:
        assert f"ERROR: the key '{facility_type}'" in result["errors"]
        assert result["captured_pct"] == 0


def test_facility_with_a_numeric_node_id_keeps_its_error(client):
    graph = json.loads(json.dumps(GRAPH).replace("bmp", "2"))
    record = facility("sand_filter", node_id=2, area_sqft=-1)

    response = solve(client, graph=graph, treatment_facilities=[record])

    assert response.status_code == 200, response.content
    (node,) = (n for n in response.json()["data"]["results"] if n["node_id"] == "2")
    assert "area_sqft" in node["errors"]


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
