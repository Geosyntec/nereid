from pydantic import BaseModel, Field, model_validator

from nereid.models.response_models import JSONAPIResponse
from nereid.models.treatment_facility_models import SimpleFacilityBase

## Treatment Site Request Models


class TreatmentSite(SimpleFacilityBase):
    area_pct: float = Field(0.0, le=100.0, ge=0.0)
    retained_pct: float = Field(0.0, le=100.0, ge=0.0)  # type: ignore
    eliminate_all_dry_weather_flow_override: bool = False

    @model_validator(mode="after")
    def retained_le_captured(self):
        if self.retained_pct > self.captured_pct:
            raise ValueError(
                "retained percent must be less than or equal to captured percent"
            )
        return self


TMNT_SITES_EXAMPLE: dict = {
    "treatment_sites": [
        {
            "node_id": "WQMP-1a-tmnt",
            "facility_type": "bioretention",
            "area_pct": 75,
            "captured_pct": 80,
            "retained_pct": 10,
        },
        {
            "node_id": "WQMP-1a-tmnt",
            "facility_type": "nt",
            "area_pct": 25,
            "captured_pct": 0,
            "retained_pct": 0,
        },
        {
            "node_id": "WQMP-1b-tmnt",
            "facility_type": "bioretention",
            "area_pct": 75,
            "captured_pct": 50,
            "retained_pct": 10,
        },
        {
            "node_id": "WQMP-1b-tmnt",
            "facility_type": "nt",
            "area_pct": 25,
            "captured_pct": 0,
            "retained_pct": 0,
        },
    ]
}


class TreatmentSites(BaseModel):
    treatment_sites: list[TreatmentSite]

    model_config = {"json_schema_extra": {"example": TMNT_SITES_EXAMPLE}}

    @model_validator(mode="after")
    def area_pct_sum_le_100(self):
        totals: dict[str, float] = {}
        for site in self.treatment_sites:
            totals[site.node_id] = totals.get(site.node_id, 0.0) + site.area_pct
        for node_id, total in totals.items():
            if total > 100.0 + 1e-6:
                raise ValueError(
                    f"total area_pct for node_id '{node_id}' ({total}) "
                    "must not exceed 100.0"
                )
        return self


## Treatment Site Response Models


class TreatmentSiteGroupBase(TreatmentSite):
    model_config = {"extra": "allow"}


class TreatmentSiteGroup(BaseModel):
    node_id: str
    node_type: str
    treatment_facilities: list[TreatmentSiteGroupBase]
    errors: list[str] | None = None

    model_config = {"extra": "allow"}


class TreatmentSiteGroups(BaseModel):
    treatment_sites: list[TreatmentSiteGroup]


class TreatmentSiteResponse(JSONAPIResponse):
    data: TreatmentSiteGroups | None = None
