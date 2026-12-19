"""Строгие типы результатов: отсутствие факта не равно False или нулю."""
import math
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, StrictBool, StrictFloat, StrictInt, StrictStr


class ResultStatus(str, Enum):
    SUCCESS = "success"
    UNKNOWN = "unknown"
    INSUFFICIENT_CONTENT = "insufficient_content"
    ERROR = "error"
    DEMO = "demo"
    MANUAL = "manual"


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: StrictBool | StrictInt | StrictFloat | StrictStr | None = None
    status: ResultStatus
    error: str | None = None
    model: str | None = None


def validate_value(value: Any, field_type: str) -> Any:
    """Никаких неявных преобразований строк, bool и нечисловых значений."""
    if value is None:
        return None
    if field_type == "boolean" and type(value) is bool:
        return value
    if field_type == "numeric" and type(value) in (int, float) and math.isfinite(value):
        return float(value)
    if field_type == "text" and type(value) is str:
        return value.strip() or None
    raise ValueError(f"Значение не соответствует типу {field_type}")
