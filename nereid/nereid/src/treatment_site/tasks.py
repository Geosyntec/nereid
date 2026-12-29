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

            errors = {}
            remainder_data = []
            for node, g in _df.groupby("node_id"):
                errors[node] = [
                    f"ERROR: facility_type '{facility_type}' is not in the config. Its "
                    "area, captured, and retained percentages are used as entered."
                    for facility_type in g["facility_type"].unique()
                    if facility_type not in tmnt_map
                ]
                remainder = 100 - g["area_pct"].sum()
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
                    tmnt_performance_facility_type=lambda df: df["facility_type"].map(
                        tmnt_map
                    )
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
            for site in tmnt_sites:
                if errors[site["node_id"]]:
                    site["errors"] = errors[site["node_id"]]

        response["treatment_sites"] = tmnt_sites

    except Exception as e:  # pragma: no cover
        response["errors"].append(str(e))

    return response
