"""Preserve JSON number lexemes at selected financial HTTP boundaries.

FastAPI still performs its usual body validation and error mapping. Models
choose the existing storage scale; legacy response and idempotency contracts
are unchanged. This does not reconstruct precision already lost in browsers.
"""
import json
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


class FinancialInput(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def check_numeric_type(cls, value, info):
        if value is None:
            return value
        annotation = cls.model_fields[info.field_name].annotation
        types = (annotation, *get_args(annotation))
        if float in types:
            return legacy_input_number(value)
        if Decimal in types:
            return decimal_value(value)
        if int in types and isinstance(value, bool):
            raise ValueError("المعرّف يجب أن يكون عدداً صحيحاً.")
        if get_origin(annotation) is list and int in types:
            if isinstance(value,list) and any(isinstance(v,bool) for v in value):
                raise ValueError("معرّف غير صالح.")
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
