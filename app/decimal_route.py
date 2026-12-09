"""Preserve JSON number lexemes at selected financial HTTP boundaries.

FastAPI still performs its usual body validation and error mapping. Models
choose the existing storage scale; legacy response and idempotency contracts
are unchanged. This does not reconstruct precision already lost in browsers.
"""
import json
from decimal import Decimal

from fastapi.routing import APIRoute
from starlette.requests import Request


class DecimalJSONRequest(Request):
    async def json(self):
        if not hasattr(self, "_json"):
            self._json = json.loads(await self.body(), parse_float=Decimal)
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
