"""A standalone volume-based facility with a retention and a treatment compartment.

The solver counts a share of the treatment volume as retention, because the retention
compartment keeps draining while the treatment compartment empties. These tests cover
how that share depends on the depth of the retention compartment.
"""

import pytest

from nereid.src.nomograph.nomo import load_nomograph_mapping
from nereid.src.tasks import solve_watershed
from nereid.src.watershed.treatment_facility_capture import (
    compute_volume_based_standalone_facility,
)

AREA_SQFT = 305.0
TREATMENT_VOLUME_CUFT = 1200.0

FACILITIES = {
    "bioretention": {"media_filtration_rate_inhr": 5.0},
    "dry_extended_detention": {"treatment_drawdown_time_hr": 48.0},
}


def facility(
    facility_type: str,
    hsg: str,
    retention_depth_in: float,
    treatment_volume_cuft: float = TREATMENT_VOLUME_CUFT,
) -> dict:
    retention_volume_cuft = AREA_SQFT * retention_depth_in / 12
    return {
        "facility_type": facility_type,
        "hsg": hsg,
        "area_sqft": AREA_SQFT,
        "retention_volume_cuft": retention_volume_cuft,
        "total_volume_cuft": treatment_volume_cuft + retention_volume_cuft,
        **FACILITIES[facility_type],
    }


def solve(context: dict, facilities: list[dict]) -> list[dict]:
    """Solve each facility on its own half-acre drainage area, which gives a design
    volume close to the facility volume. Return the facility nodes in the given order.
    """
    edges, land_surfaces, treatment_facilities = [], [], []
    for i, fac in enumerate(facilities):
        edges.append({"source": f"ls{i}", "target": f"bmp{i}"})
        land_surfaces.append(
            {
                "node_id": f"ls{i}",
                "surface_key": "10101000-RESSFH-C-0",
                "area_acres": 0.5,
                "imp_area_acres": 0.45,
            }
        )
        treatment_facilities.append(
            {
                "node_id": f"bmp{i}",
                "ref_data_key": "10101000",
                "design_storm_depth_inches": 0.85,
                **fac,
            }
        )

    watershed = {
        "graph": {"directed": True, "edges": edges},
        "land_surfaces": land_surfaces,
        "treatment_facilities": treatment_facilities,
    }
    response = solve_watershed(
        watershed=watershed, treatment_pre_validated=False, context=context
    )
    assert response["errors"] == []

    nodes = {n["node_id"]: n for n in response["results"]}
    results = [nodes[f"bmp{i}"] for i in range(len(facilities))]
    for node in results:
        assert node["node_errors"] == []
        assert "standalone" in node["_nomograph_solution_status"]

    return results


def full_share_cuft(node: dict) -> float:
    """The treatment volume that drains through the retention compartment while both
    compartments empty."""
    q_ret = node["retention_volume_cuft"] / (node["retention_ddt_hr"] * 3600)
    q_trt = node["treatment_volume_cuft"] / (node["treatment_ddt_hr"] * 3600)
    return node["treatment_volume_cuft"] * q_ret / (q_ret + q_trt)


@pytest.mark.parametrize("facility_type", FACILITIES)
def test_no_retention_volume_means_no_retention(contexts, facility_type):
    (node,) = solve(contexts["default"], [facility(facility_type, "a", 0.0)])

    assert node["_ret_mvol"] == 0.0
    assert node["_trt_mvol"] == TREATMENT_VOLUME_CUFT
    assert node["retained_pct"] == 0.0
    assert node["captured_pct"] > 0.0


@pytest.mark.parametrize("facility_type", FACILITIES)
@pytest.mark.parametrize("hsg", ["a", "b", "c", "d"])
def test_token_retention_compartment_gets_almost_none_of_the_share(
    contexts, facility_type, hsg
):
    """1 cu ft of retention under 1,200 cu ft of treatment is a retention compartment
    about 1 mm deep. Counting the full share for it turned 1 cu ft into hundreds of
    cubic feet of retention on a fast soil."""
    fac = facility(facility_type, hsg, 0.0)
    fac.update(retention_volume_cuft=1.0, total_volume_cuft=TREATMENT_VOLUME_CUFT + 1.0)

    (node,) = solve(contexts["default"], [fac])

    assert node["retention_depth_ft"] * 12 == pytest.approx(0.0393, abs=1e-4)
    assert node["_ret_mvol"] == pytest.approx(1.0, rel=0.1)
    assert node["retained_pct"] < 2.0


@pytest.mark.parametrize("facility_type", FACILITIES)
@pytest.mark.parametrize(
    "retention_depth_in", [0.01, 0.1, 0.25, 0.5, 0.75, 0.99, 1.0, 1.01, 3.0, 12.0]
)
def test_share_scales_with_the_cube_of_retention_depth_up_to_one_inch(
    contexts, facility_type, retention_depth_in
):
    (node,) = solve(
        contexts["default"], [facility(facility_type, "a", retention_depth_in)]
    )

    scale = min(1.0, retention_depth_in) ** 3
    expected = node["retention_volume_cuft"] + scale * full_share_cuft(node)

    assert node["_ret_mvol"] == pytest.approx(expected)
    # the compartments trade volume; the facility does not gain or lose any
    assert node["_ret_mvol"] + node["_trt_mvol"] == pytest.approx(
        node["retention_volume_cuft"] + node["treatment_volume_cuft"]
    )


@pytest.mark.parametrize("facility_type", FACILITIES)
@pytest.mark.parametrize("hsg", ["a", "b", "c", "d"])
def test_results_do_not_jump_at_one_inch_of_retention_depth(
    contexts, facility_type, hsg
):
    below, above = solve(
        contexts["default"],
        [facility(facility_type, hsg, d) for d in (0.99, 1.01)],
    )

    assert abs(above["retained_pct"] - below["retained_pct"]) < 1.0
    assert abs(above["captured_pct"] - below["captured_pct"]) < 1.0


@pytest.mark.parametrize("facility_type", FACILITIES)
@pytest.mark.parametrize("hsg", ["a", "b", "c", "d"])
def test_retention_does_not_fall_as_the_retention_compartment_deepens(
    contexts, facility_type, hsg
):
    depths_in = [0, 0.01, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99, 1.01, 1.5, 3, 6, 12]
    nodes = solve(
        contexts["default"], [facility(facility_type, hsg, d) for d in depths_in]
    )
    retained = [n["retained_pct"] for n in nodes]

    # The nomograph lookup is not exactly monotonic for a retention volume that is a
    # small fraction of 1% of the design volume, so allow a fall of up to 1 point.
    for shallower, deeper in zip(retained, retained[1:], strict=False):
        assert deeper > shallower - 1.0, list(zip(depths_in, retained, strict=True))

    assert retained[-1] > retained[1]


@pytest.mark.parametrize("facility_type", FACILITIES)
@pytest.mark.parametrize("treatment_depth_in", [0.1, 0.5, 0.99, 1.01, 6.0])
def test_thin_treatment_compartment_gives_up_its_full_share(
    contexts, facility_type, treatment_depth_in
):
    """Only the retention depth scales the share. A thin treatment compartment has
    little volume to give, so the share goes to zero with it."""
    (node,) = solve(
        contexts["default"],
        [
            facility(
                facility_type,
                "a",
                retention_depth_in=18.0,
                treatment_volume_cuft=AREA_SQFT * treatment_depth_in / 12,
            )
        ],
    )

    expected = node["retention_volume_cuft"] + full_share_cuft(node)

    assert node["_ret_mvol"] == pytest.approx(expected)
    assert node["_ret_mvol"] <= (
        node["retention_volume_cuft"] + node["treatment_volume_cuft"]
    )


@pytest.mark.parametrize("facility_type", FACILITIES)
def test_results_do_not_jump_at_one_inch_of_treatment_depth(contexts, facility_type):
    below, above = solve(
        contexts["default"],
        [
            facility(
                facility_type,
                "a",
                retention_depth_in=18.0,
                treatment_volume_cuft=AREA_SQFT * treatment_depth_in / 12,
            )
            for treatment_depth_in in (0.99, 1.01)
        ],
    )

    assert abs(above["retained_pct"] - below["retained_pct"]) < 1.0
    assert abs(above["captured_pct"] - below["captured_pct"]) < 1.0


def test_node_without_retention_depth_keeps_its_volumes(contexts):
    """The facility constructors write `retention_depth_ft` to every node they build.
    A node built by hand without it is read as zero depth, so no treatment volume is
    counted as retention."""
    nomograph_map = load_nomograph_mapping(context=contexts["default"])
    volume_nomo = nomograph_map["nomographs/100_LAGUNABEACH_volume_nomo.csv"]
    node = {
        "retention_volume_cuft": 3000.0,
        "retention_ddt_hr": 72.0,
        "treatment_volume_cuft": 7000.0,
        "treatment_ddt_hr": 12.0,
        "design_volume_cuft_cumul": 10000.0,
    }

    no_depth = compute_volume_based_standalone_facility({**node}, volume_nomo)
    with_depth = compute_volume_based_standalone_facility(
        {**node, "retention_depth_ft": 2.0}, volume_nomo
    )

    assert no_depth["_ret_mvol"] == pytest.approx(3000.0)
    assert no_depth["_trt_mvol"] == pytest.approx(7000.0)
    assert no_depth["_ret_mddt"] == pytest.approx(72.0)
    assert no_depth["_trt_mddt"] == pytest.approx(12.0)

    assert with_depth["_ret_mvol"] == pytest.approx(3000.0 + full_share_cuft(node))
    assert with_depth["retained_pct"] > no_depth["retained_pct"]
