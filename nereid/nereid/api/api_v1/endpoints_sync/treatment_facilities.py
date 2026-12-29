from typing import Any

from fastapi import APIRouter, Depends

from nereid.api.utils import validate_facility_request
from nereid.models.treatment_facility_models import (
    TreatmentFacilities,
    TreatmentFacilitiesResponse,
)
from nereid.src import tasks

router = APIRouter()


@router.post(
    "/treatment_facility/validate",
    tags=["treatment_facility", "validate"],
    response_model=TreatmentFacilitiesResponse,
)
async def initialize_treatment_facility_parameters(
    tmnt_facility_req: tuple[TreatmentFacilities, dict[str, Any]] = Depends(
        validate_facility_request
    ),
) -> dict[str, Any]:
    treatment_facilities, context = tmnt_facility_req

    data = tasks.initialize_treatment_facilities(
        treatment_facilities=treatment_facilities.model_dump(),
        pre_validated=True,
        context=context,
    )
    return {"data": data}
