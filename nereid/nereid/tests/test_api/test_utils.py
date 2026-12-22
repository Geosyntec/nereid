from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from nereid.api.utils import json_response


class Payload(BaseModel):
    typed: float | None = None
    untyped: Any = None


# JSON serializers disagree on these values. stdlib `json` rejects the NaN in the
# typed field and writes the small float as 1e-07.
CONTENT = {
    "typed": float("nan"),
    "untyped": {"nan": float("nan"), "inf": float("inf"), "small": 1e-7, 1: "int key"},
}
EXPECTED = (
    b'{"typed":null,"untyped":{"nan":null,"inf":null,"small":1e-7,"1":"int key"}}'
)


def test_json_response_bytes():
    response = json_response(Payload, CONTENT)

    assert response.media_type == "application/json"
    assert response.body == EXPECTED


def test_json_response_matches_fastapi_default():
    """A route with no `response_class` must give what `json_response` gives.

    If this fails, FastAPI changed its default serializer.
    """
    app = FastAPI()

    @app.get("/default", response_model=Payload)
    async def default():
        return CONTENT

    @app.get("/explicit", response_model=Payload)
    async def explicit():
        return json_response(Payload, CONTENT)

    client = TestClient(app)
    default_response = client.get("/default")
    explicit_response = client.get("/explicit")

    assert default_response.status_code == 200
    assert default_response.content == EXPECTED
    assert explicit_response.content == default_response.content
    assert explicit_response.headers == default_response.headers


def test_json_response_rejects_invalid_content():
    with pytest.raises(ValidationError):
        json_response(Payload, {"typed": "not a number"})
