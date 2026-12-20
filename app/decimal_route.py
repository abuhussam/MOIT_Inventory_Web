"""Preserve JSON number lexemes at selected financial HTTP boundaries.

FastAPI still performs its usual body validation and error mapping. Models
choose the existing storage scale; legacy response and idempotency contracts
are unchanged. This does not reconstruct precision already lost in browsers.
"""
import json
from functools import lru_cache
from math import isfinite
from decimal import Decimal
from typing import get_args, get_origin

from fastapi.routing import APIRoute
from starlette.requests import Request
from pydantic import BaseModel, field_validator
from .amounts import decimal_value, legacy_input_number


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("حقل مكرر في الطلب.")
        result[name] = value
    return result


def _invalid_constant(value):
    raise ValueError("قيمة رقمية غير صالحة.")


@lru_cache(maxsize=1024)
def _numeric_kind(cls, field_name):
    annotation = cls.model_fields[field_name].annotation
    types = (annotation, *get_args(annotation))
    if get_origin(annotation) is list:
        return "ids" if int in types else None
    return next((kind for kind in (float, Decimal, int) if kind in types), None)


class FinancialInput(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def check_numeric_type(cls, value, info):
        if value is None:
            return value
        if isinstance(value, str):
            # SQL Server sizes NVARCHAR in UTF-16 code units, not code points.
            if "\x00" in value:
                raise ValueError("النص يحتوي على محرف غير صالح.")
            if not value.isascii():
                units = len(value.encode("utf-16-le")) // 2
                for rule in cls.model_fields[info.field_name].metadata:
                    limit = getattr(rule, "max_length", None)
                    if limit is not None and units > limit:
                        raise ValueError("النص يتجاوز سعة الحقل.")
        kind = _numeric_kind(cls, info.field_name)
        if kind is float:
            # Finite Python floats have already passed conversion, including
            # more specific field validators. JSON decimals still reach the guard.
            if type(value) is float and isfinite(value):
                return value
            return legacy_input_number(value)
        if kind is Decimal:
            return decimal_value(value)
        if kind is int and isinstance(value, bool):
            raise ValueError("المعرّف يجب أن يكون عدداً صحيحاً.")
        if kind == "ids":
            if isinstance(value,(list,tuple)) and any(isinstance(v,bool) for v in value):
                raise ValueError("معرّف غير صالح.")
        return value


    @field_validator("*", mode="after")
    @classmethod
    def check_sql_identifier(cls, value, info):
        field = info.field_name
        if value is not None and field.endswith(("_id", "_ids")):
            kind = _numeric_kind(cls, field)
            values = value if kind == "ids" else (value,) if kind is int else ()
            bound = 2**63 if field in {"count_id", "lot_id", "snapshot_id"} else 2**31
            if field in {"branch_id", "currency_id", "cost_center_id"} and any(n <= 0 for n in values):
                raise ValueError("معرف الفرع أو العملة أو مركز التكلفة يجب أن يكون موجباً.")
            if any(not -bound <= n < bound for n in values):
                raise ValueError("المعرّف خارج سعة الحقل.")
        return value


def _parse_decimal(value):
    number = Decimal(value)
    if number.adjusted() > 308 or number.adjusted() < -324:
        raise ValueError("العدد خارج الحدود المدعومة.")
    return number


class DecimalJSONRequest(Request):
    async def json(self):
        if not hasattr(self, "_json"):
            self._json = json.loads(await self.body(), parse_float=_parse_decimal, parse_constant=_invalid_constant,
                                    object_pairs_hook=_unique_object)
        return self._json


class DecimalJSONRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def exact_json_handler(request: Request):
            # Wrap only the JSON body routes; do not consume forms, uploads or GET.
            if self.body_field is not None:
                return await handler(DecimalJSONRequest(request.scope, request.receive))
            return await handler(request)
        return exact_json_handler
