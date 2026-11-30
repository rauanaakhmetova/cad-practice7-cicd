import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

# INIT: runs once per execution environment (client is reused on warm invocations)
TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
EVENTS = boto3.client("events")
EVENT_BUS = os.environ["EVENT_BUS_NAME"]

# Structured logging: Lambda "Log format = JSON" turns every logger call into one JSON
# event with timestamp, level, requestId and the fields passed in `extra`.
# The level comes from the function's ApplicationLogLevel (INFO in prod), not from code.
logger = logging.getLogger()

ROUTE = "/orders"
STAGE = os.environ.get("STAGE", "prod")
NAMESPACE = "CourseProject/Orders"


def _num(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _publish_order_placed(item, cid):
    """Domain event: a fact that already happened. Consumers decide what to do with it."""
    resp = EVENTS.put_events(Entries=[{
        "EventBusName": EVENT_BUS,
        "Source": "kbtu.shop.orders",
        "DetailType": "OrderPlaced",
        # correlationId travels in the event detail so the consumer can log it too
        "Detail": json.dumps({"orderId": item["id"], "customer": item["customer"],
                              "total": _num(item["total"]), "createdAt": item["created_at"],
                              "correlationId": cid}),
    }])
    # PutEvents returns HTTP 200 even when an entry fails -> check FailedEntryCount
    if resp.get("FailedEntryCount", 0) > 0:
        raise RuntimeError(f"PutEvents failed: {resp['Entries']}")
    return resp["Entries"][0]["EventId"]


def _parse_body(event):
    # API Gateway sends the body as a JSON string; a console test sends a dict
    body = event.get("body", event)
    if not isinstance(body, str):
        body = json.dumps(body)
    # DynamoDB does not accept float -> parse numbers as Decimal
    return json.loads(body, parse_float=Decimal)


def _correlation_id(event):
    """Take X-Correlation-Id from the caller if present, otherwise create one at the edge."""
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    return headers.get("x-correlation-id") or f"c-{uuid.uuid4().hex[:12]}"


def _emf(metric, cid, order_id=None, error_type=None):
    """Embedded Metric Format: one stdout line -> one custom metric, IDs stay as log context."""
    doc = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": NAMESPACE,
                "Dimensions": [["Stage", "Route"]],
                "Metrics": [{"Name": metric, "Unit": "Count"}],
            }],
        },
        "Stage": STAGE, "Route": ROUTE, metric: 1, "correlationId": cid,
    }
    if order_id:
        doc["orderId"] = order_id
    if error_type:
        doc["errorCode"] = error_type
    print(json.dumps(doc))


def _response(status, payload, cid):
    return {
        "statusCode": status,
        # the correlation id is returned so a user's bug report contains it
        "headers": {"Content-Type": "application/json", "X-Correlation-Id": cid},
        "body": json.dumps(payload, default=str),
    }


def _ms(start):
    return round((time.perf_counter() - start) * 1000, 1)


def _fail(status, error_type, message, cid, start, order_id=None, level=logging.WARNING):
    # Never log the whole event, headers or tokens: only the fields needed to reproduce.
    # "errorType" is reserved by the Lambda JSON log formatter (dropped from extra) -> errorCode
    logger.log(level, "order_failed", extra={
        "correlationId": cid, "route": ROUTE, "orderId": order_id,
        "errorCode": error_type, "statusCode": status, "durationMs": _ms(start),
    })
    _emf("OrdersFailed", cid, order_id, error_type)
    return _response(status, {"error": message, "correlationId": cid}, cid)


def lambda_handler(event, context):
    # INVOKE: once per request
    start = time.perf_counter()
    cid = _correlation_id(event)

    try:
        order = _parse_body(event)
    except (ValueError, TypeError):
        return _fail(400, "InvalidJson", "body must be valid JSON", cid, start)

    order_id = str(order.get("id", "")).strip()
    if not order_id:
        return _fail(400, "ValidationError", "field 'id' is required", cid, start)

    item = {
        "sk": f"ORDER#{order_id}",
        "id": order_id,
        "customer": order.get("customer", "unknown"),
        "items": order.get("items", []),
        "total": order.get("total", Decimal("0")),
        "status": "NEW",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        # Idempotent write: the same order id twice does not create a duplicate
        TABLE.put_item(Item=item, ConditionExpression="attribute_not_exists(sk)")
        event_id = _publish_order_placed(item, cid)
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code == "ConditionalCheckFailedException":
            return _fail(409, "DuplicateOrder", "order already exists", cid, start, order_id)
        _fail(500, code, "internal error", cid, start, order_id, logging.ERROR)
        raise
    except Exception as e:
        _fail(500, type(e).__name__, "internal error", cid, start, order_id, logging.ERROR)
        raise

    logger.info("order_saved", extra={
        "correlationId": cid, "route": ROUTE, "orderId": order_id,
        "eventId": event_id, "statusCode": 201, "durationMs": _ms(start),
    })
    _emf("OrdersPlaced", cid, order_id)
    return _response(201, {"id": order_id, "status": "NEW", "correlationId": cid}, cid)
