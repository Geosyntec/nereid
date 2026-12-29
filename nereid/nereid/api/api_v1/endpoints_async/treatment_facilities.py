from typing import Any

from fastapi import APIRouter, Depends, Request

import nereid.bg_worker as bg
from nereid.api.async_utils import run_task, standard_json_response
from nereid.api.utils import validate_facility_request
from nereid.models.treatment_facility_models import (
    TreatmentFacilities,
    TreatmentFacilitiesResponse,
)

router = APIRouter()


@router.post(
    "/treatment_facility/validate",
    tags=["treatment_facility", "validate"],
    response_model=TreatmentFacilitiesResponse,
)
async def initialize_treatment_facility_parameters(
    request: Request,
    tmnt_facility_req: tuple[TreatmentFacilities, dict[str, Any]] = Depends(
        validate_facility_request
    ),
) -> dict[str, Any]:
    treatment_facilities, context = tmnt_facility_req

    task = bg.initialize_treatment_facilities.s(  # type: ignore
        treatment_facilities=treatment_facilities.model_dump(),
        pre_validated=True,
        context=context,
    )
    return await run_task(request, task, "get_treatment_facility_parameters")


@router.get(
    "/treatment_facility/validate/{task_id}",
    tags=["treatment_facility", "validate"],
    response_model=TreatmentFacilitiesResponse,
)
async def get_treatment_facility_parameters(
    request: Request, task_id: str
) -> dict[str, Any]:
    task = bg.initialize_treatment_facilities.AsyncResult(task_id, app=router)  # type: ignore
    return await standard_json_response(
        request, task, "get_treatment_facility_parameters"
    )
