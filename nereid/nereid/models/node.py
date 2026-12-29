import math
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field


def nan_to_none(v: Any) -> Any:
    """Treat NaN and infinity as missing. As text, "nan" passes as a real value."""
    return None if isinstance(v, float) and not math.isfinite(v) else v


# Numbers become text. Null, NaN, "" and lists are refused.
STR_NON_EMPTY = Annotated[
    str,
    Field(min_length=1, coerce_numbers_to_str=True),
    BeforeValidator(nan_to_none),
]


class Node(BaseModel):
    node_id: STR_NON_EMPTY
