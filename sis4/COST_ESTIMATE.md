# SIS 4: cost estimate of one order (method of lecture slide 28)

Region **eu-north-1 (Stockholm)**, on-demand prices, before the free tier.
Unit prices were taken from the **AWS Price List API** on 30 Nov 2026 (`aws pricing get-products`, region code `eu-north-1`).
Volumes were measured on the running stack: CloudWatch `Duration`, the bytes in the log groups, and the code of both functions.

## Request path of one order

`(HTTP API)` → Lambda `create-order` (128 MB, arm64) → DynamoDB `PutItem` (conditional) → EventBridge `OrderPlaced` → SQS `orders-placed-queue` → Lambda `order-placed-consumer` (batch) → DynamoDB `TransactWriteItems` (2 items)

## Unit prices used (eu-north-1)

| Usage type | Price |
|---|---|
| HTTP API request | $1.06 per million |
| Lambda request (arm64) | $0.20 per million |
| Lambda compute (arm64) | $0.0000133334 per GB-second |
| DynamoDB on-demand write request unit | $0.67 per million |
| EventBridge custom event (64 KB chunk) | $1.00 per million |
| SQS standard request | $0.40 per million |
| CloudWatch Logs ingestion | $0.54 per GB |
| X-Ray trace recorded | $5.00 per million |
| Custom metric | $0.30 per metric-month |
| Alarm (standard) | $0.10 per alarm-month |

## Measured volumes

| Input | Value | Source |
|---|---|---|
| create-order memory / architecture | 128 MB / arm64 | `get-function-configuration` |
| create-order average duration | 125 ms (p95 601 ms, includes cold starts) | CloudWatch `AWS/Lambda Duration` |
| Logs per order, create-order | 1,610 bytes (JSON app log + EMF + platform lines) | sum of log events / invocations |
| Consumer batch size / duration | 4 messages per invocation / 404 ms | `Duration` SampleCount and Average |
| Logs per order, consumer | 274 bytes | sum of log events / messages |
| DynamoDB writes | PutItem 1 WRU; transaction of 2 items = 4 WRU | code review (transactions cost 2x) |
| X-Ray sampling | 5 % (default rule at high traffic) | lecture slide 18 |

## Result: per 1,000,000 orders

| Component | USD |
|---|---:|
| HTTP API request (front door, slide 28) | 1.06 |
| Lambda create-order: requests | 0.20 |
| Lambda create-order: compute 128 MB x 125 ms (arm64) | 0.21 |
| DynamoDB: 1 conditional PutItem (1 WRU) | 0.67 |
| EventBridge: 1 OrderPlaced event | 1.00 |
| SQS: ~2 requests per message | 0.80 |
| Lambda consumer: requests (batch of 4) | 0.05 |
| Lambda consumer: compute 128 MB x 404 ms per batch | 0.17 |
| DynamoDB: transaction of 2 writes (4 WRU) | 2.68 |
| CloudWatch Logs ingestion (1.61 KB + 0.27 KB) | 0.95 |
| X-Ray traces (5 % sampled) | 0.25 |
| **Total per 1M orders** | **8.03** |

* **Per order: about $0.0000080.** Observability (logs and traces) is about 15 % of it.
* Fixed per month: 2 custom metrics (OrdersPlaced, OrdersFailed) + 1 alarm = **$0.70**; the dashboard is free (first 3).
* At 100,000 orders per month: **$0.80 + $0.70 fixed**, before the free tier.
* The largest line is the DynamoDB transaction in the consumer (2.68): a transactional write costs 2 WRU per item.
* Logging discipline matters (slide 29): with `print(event)` and DEBUG level (~10 KB per request) the logs alone would cost **$5.15 per 1M**, more than half of the whole stack.

The HTTP API line is included because the course architecture puts the function behind an API (slide 28). Today `create-order` is invoked directly, so the current cost is $6.97 per 1M.

The calculation is in [`cost.py`](cost.py) and its output in [`cost_output.txt`](cost_output.txt).
