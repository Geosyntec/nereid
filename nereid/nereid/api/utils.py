from functools import cache
from pathlib import Path
from typing import Any

from fastapi import Body, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates
from pydantic import TypeAdapter
from pydantic_core import to_json

from nereid.core.config import nereid_path
from nereid.core.context import get_request_context, validate_request_context
from nereid.models.treatment_facility_models import (
    TreatmentFacilities,
    validate_treatment_facility_models,
)

templates = Jinja2Templates(directory=f"{nereid_path}/static/templates")


def get_valid_context(
    request: Request,
    state: str = "state",
    region: str = "region",
) -> dict[str, Any]:
    """This will redirect the context data directory according to the application instantiation."""

    key = f"{state}/{region}"
    if key in request.app._context_cache:
        return request.app._context_cache[key]

    datadir = request.app._settings.DATA_DIRECTORY
    context: dict[str, Any] = request.app._settings.APP_CONTEXT
    context = get_request_context(state, region, datadir=datadir, context=context)
    isvalid, msg = validate_request_context(context)
    if not isvalid:
        raise HTTPException(status_code=400, detail=msg)

    request.app._context_cache[key] = context

    return context


def resolve_data_file(context: dict[str, Any], filename: str) -> Path:
    """Return the path of `filename` inside the context's data directory.

    The request is rejected if the path resolves to anywhere outside that directory,
    e.g., via '..' segments or an absolute path.
    """
    base = Path(context.get("data_path", "")).resolve()
    filepath = (base / filename).resolve()
    if not filepath.is_relative_to(base):
        raise HTTPException(status_code=400, detail="Invalid filename")

    return filepath


async def request_validation_error(_: Request, exc: Exception) -> Response:
    """Answer a request that failed validation with FastAPI's usual 422 body.

    The body repeats the rejected input. FastAPI writes it with stdlib `json`, which
    raises on NaN and Infinity, so the client gets a 500 instead of the reason. This
    writes them as null, like every other response.
    """
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    content = {"detail": jsonable_encoder(exc.errors())}
    return Response(
        to_json(content, inf_nan_mode="null"),
        status_code=422,
        media_type="application/json",
    )


@cache
def _adapter(model: Any) -> TypeAdapter[Any]:
    return TypeAdapter(model)


def json_response(model: Any, content: Any) -> Response:
    """Validate `content` against `model` and serialize it to JSON with Pydantic.

    No route calls this. It is kept in case FastAPI changes how it serializes
    responses by default, as it did in 0.130.

    The routes set no `response_class`. FastAPI then makes these same calls itself: it
    validates the return value, serializes it in one `dump_json` pass, and wraps the
    bytes in a plain `Response`. Any explicit `response_class` turns that off. FastAPI
    then dumps to a dict first, and the class serializes the dict in a second pass.
    With `JSONResponse` that pass is stdlib `json`. On a large watershed result it is
    about 8x slower, it writes floats differently, and it returns a 500 if a typed
    float field holds NaN.

    If the default changes, the guard fixture in `tests/test_api/conftest.py` or
    `test_json_response_matches_fastapi_default` fails. To serialize explicitly,
    return `json_response(Model, data)` from each endpoint and keep
    `response_model=Model` on the decorator for the OpenAPI docs. FastAPI returns a
    `Response` from an endpoint unchanged.
    """
    adapter = _adapter(model)
    validated = adapter.validate_python(content, from_attributes=True)
    return Response(
        adapter.dump_json(validated, by_alias=True), media_type="application/json"
    )


def validate_facility_request(
    treatment_facilities: TreatmentFacilities = Body(...),
    context: dict = Depends(get_valid_context),
) -> tuple[TreatmentFacilities, dict[str, Any]]:
    unvalidated_data = treatment_facilities.model_dump()["treatment_facilities"]

    valid_models = validate_treatment_facility_models(unvalidated_data, context)

    return (
        TreatmentFacilities.model_validate({"treatment_facilities": valid_models}),
        context,
    )
