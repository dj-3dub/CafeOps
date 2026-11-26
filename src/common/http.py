"""HTTP plumbing for API Gateway (REST API, Lambda proxy integration) handlers.

Every handler is wrapped with :func:`api_handler`, which gives all three
functions the same behaviour for routing input, JSON parsing, CORS headers,
error responses and structured logging.
"""

import base64
import binascii
import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from functools import wraps
from typing import Any

from botocore.exceptions import ClientError

from common.dynamodb import to_json_number

logger = logging.getLogger("cafeops")
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

CORS_HEADERS = {
    "Access-Control-Allow-Origin": os.environ.get("CORS_ALLOW_ORIGIN", "*"),
    "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
}


class ApiError(Exception):
    """An error that maps directly to an HTTP response."""

    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def not_found(message: str) -> ApiError:
    return ApiError(404, "NOT_FOUND", message)


def bad_request(message: str, details: Any = None) -> ApiError:
    return ApiError(400, "VALIDATION_ERROR", message, details)


def conflict(code: str, message: str, details: Any = None) -> ApiError:
    return ApiError(409, code, message, details)


@dataclass
class Request:
    method: str
    resource: str  # e.g. "/items/{proxy+}"
    proxy: str  # the {proxy+} path parameter, "" for collection routes
    query: dict[str, str] = field(default_factory=dict)
    raw_body: str | None = None
    base64_encoded: bool = False

    def json(self) -> dict[str, Any]:
        if not self.raw_body:
            return {}
        text = self.raw_body
        if self.base64_encoded:
            # API Gateway base64-encodes bodies it treats as binary, e.g. when a
            # client omits Content-Type. Decode so routing always sees JSON text.
            try:
                text = base64.b64decode(text, validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError) as exc:
                raise bad_request("Request body could not be decoded") from exc
        try:
            body = json.loads(text, parse_float=Decimal)
        except json.JSONDecodeError as exc:
            raise bad_request(f"Request body is not valid JSON: {exc.msg}") from exc
        if not isinstance(body, dict):
            raise bad_request("Request body must be a JSON object")
        return body


def parse_event(event: dict[str, Any]) -> Request:
    params = event.get("pathParameters") or {}
    return Request(
        method=(event.get("httpMethod") or "").upper(),
        resource=event.get("resource") or "",
        proxy=(params.get("proxy") or "").strip("/"),
        query=event.get("queryStringParameters") or {},
        raw_body=event.get("body"),
        base64_encoded=bool(event.get("isBase64Encoded")),
    )


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return to_json_number(value)
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def response(status: int, body: Any = None, request_id: str = "") -> dict[str, Any]:
    headers = {**CORS_HEADERS}
    if request_id:
        headers["X-Request-Id"] = request_id
    if body is None:
        return {"statusCode": status, "headers": headers, "body": ""}
    headers["Content-Type"] = "application/json"
    return {"statusCode": status, "headers": headers, "body": json.dumps(body, default=_json_default)}


def _error_body(err: ApiError) -> dict[str, Any]:
    body: dict[str, Any] = {"code": err.code, "message": err.message}
    if err.details is not None:
        body["details"] = err.details
    return {"error": body}


def api_handler(route: Callable[[Request], tuple[int, Any]]):
    """Wrap a router function ``Request -> (status, body)`` as a Lambda handler."""

    @wraps(route)
    def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
        started = time.perf_counter()
        request_id = getattr(context, "aws_request_id", "") or ""
        req = parse_event(event)
        try:
            if req.method == "OPTIONS":
                status, body = 204, None
            else:
                status, body = route(req)
            result = response(status, body, request_id)
        except ApiError as err:
            status = err.status
            result = response(status, _error_body(err), request_id)
        except ClientError as exc:
            # Conditional failures are expected business outcomes; handlers translate
            # the ones they anticipate. Anything reaching here is an infrastructure fault.
            status = 500
            logger.exception("dynamodb_error", extra={"request_id": request_id})
            err = ApiError(500, "INTERNAL_ERROR", f"Database error: {exc.response['Error']['Code']}")
            result = response(status, _error_body(err), request_id)
        except Exception:
            status = 500
            logger.exception("unhandled_error", extra={"request_id": request_id})
            err = ApiError(500, "INTERNAL_ERROR", "Unexpected server error")
            result = response(status, _error_body(err), request_id)

        logger.info(
            json.dumps(
                {
                    "event": "request",
                    "request_id": request_id,
                    "method": req.method,
                    "resource": req.resource,
                    "proxy": req.proxy,
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                }
            )
        )
        return result

    return handler


def method_not_allowed(req: Request) -> ApiError:
    return ApiError(405, "METHOD_NOT_ALLOWED", f"{req.method} is not supported on this route")


def is_conditional_failure(exc: ClientError) -> bool:
    return exc.response["Error"]["Code"] == "ConditionalCheckFailedException"
