from typing import Any

import pandas


def initialize_treatment_sites(
    treatment_sites: dict[str, list[dict[str, Any]]], context: dict[str, Any]
) -> dict[str, Any]:
    response: dict[str, Any] = {"errors": []}

    try:
        sites = treatment_sites.get("treatment_sites") or []

        # tmnt_map is connects the facility name with the treatment
        # key for the influent-> effluent concentration transformation
        # e.g. {"bioretention": "Biofiltration"}
        tmnt_map = {
            k: dct["tmnt_performance_facility_type"]
            for k, dct in (
                context["api_recognize"]
                .get("treatment_facility", {})
                .get("facility_type", {})
                .items()
            )
        }

        tmnt_sites = []

        if sites:
            _df = pandas.DataFrame(sites)

            if "retained_pct" in _df.columns:
                retained = pandas.to_numeric(_df["retained_pct"], errors="raise").fillna(
                    0.0
                )
                captured = (
                    pandas.to_numeric(_df["captured_pct"], errors="raise").fillna(0.0)
                    if "captured_pct" in _df.columns
                    else pandas.Series(0.0, index=_df.index)
                )
                bad_ret = retained > captured
                if bad_ret.any():
                    bad_nodes = _df.loc[bad_ret, "node_id"].tolist()
                    raise ValueError(
                        "retained_pct must be less than or equal to captured_pct "
                        f"for node_id(s): {bad_nodes}"
                    )

            remainder_data = []
            for node, g in _df.groupby("node_id"):
                area_vals = pandas.to_numeric(g["area_pct"], errors="raise").fillna(0.0)
                if (area_vals < 0.0).any():
                    raise ValueError(
                        f"area_pct must be non-negative for node_id '{node}'"
                    )
                area_sum = float(area_vals.sum())
                if area_sum > 100.0 + 1e-6:
                    raise ValueError(
                        f"total area_pct for node_id '{node}' ({area_sum}) "
                        "must not exceed 100.0"
                    )
                remainder = max(0.0, 100.0 - area_sum)
                remainder_data.append(
                    {
                        "node_id": node,
                        "area_pct": remainder,
                        "facility_type": "no_treatment",
                        "eliminate_all_dry_weather_flow_override": False,
                    }
                )

            df = (
                pandas.concat([_df, pandas.DataFrame(remainder_data)])
                .fillna(0)
                .assign(
                    tmnt_performance_facility_type=lambda df: df[
                        "facility_type"
                    ].replace(tmnt_map)
                )
            )

            tmnt_sites = [
                {
                    "node_id": key,
                    "treatment_facilities": g.to_dict("records"),
                    "node_type": "site_based",
                }
                for key, g in df.groupby("node_id")
            ]

        response["treatment_sites"] = tmnt_sites

    except Exception as e:  # pragma: no cover
        response["errors"].append(str(e))

    return response
