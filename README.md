# cad-practice7-cicd
Practice 7: CI/CD with GitHub Actions + OIDC. Every push to main tests, builds the image (tag = commit SHA), pushes to ECR and deploys the CloudFormation stack p7-app to ECS Fargate.

## Practice 8: Observability, operations and cost (eu-north-1)

Built on the orders service (Lambda `create-order` / `get-order`, DynamoDB `orders`, EventBridge → `orders-placed-queue` with DLQ `orders-placed-dlq`).

| Step | What was done |
|---|---|
| 1. Custom metric | EMF log line in `create-order` → namespace `CourseProject/Orders`, metric `OrdersPlaced` (Unit Count), 2 dimensions: `Stage`, `Route` |
| 2. Logs Insights | Saved query `p8/p95-latency-per-function` (text below) |
| 3. Alarm + SNS | `p8-orders-placed-dlq-not-empty`: SQS `ApproximateNumberOfMessagesVisible` (Maximum) on `orders-placed-dlq` > 0, 1 of 1 minute, missing data = notBreaching → SNS topic `p8-alerts` (email subscription) |
| 4. Dashboard | `p8-orders-service`: alarm status, traffic, errors, latency (p50/p95/p99), saturation. JSON: [`practice8/dashboard.json`](practice8/dashboard.json) |
| 5. Tracing | Active tracing on `create-order` (+ `AWSXrayWriteOnlyAccess` on its role); trace map Client → Lambda Context → Lambda Function |
| 6. Budget | `p8-monthly-cost`: US$10/month, email alerts at 50 % and 100 % of actual cost |
| 8. Clean up | Log retention 14 days on `/aws/lambda/create-order` and `/aws/lambda/get-order`; no custom sampling rule was created (default sampling) |

### EMF line added to `create-order`
```python
print(json.dumps({"_aws": {"Timestamp": int(datetime.now(timezone.utc).timestamp()*1000),
    "CloudWatchMetrics": [{"Namespace": "CourseProject/Orders",
        "Dimensions": [["Stage", "Route"]],
        "Metrics": [{"Name": "OrdersPlaced", "Unit": "Count"}]}]},
    "Stage": "prod", "Route": "/orders", "OrdersPlaced": 1,
    "orderId": order_id, "level": "INFO"}))  # orderId stays in the log, not a dimension
```

### Saved Logs Insights query: `p8/p95-latency-per-function`
Log groups: `/aws/lambda/create-order`, `/aws/lambda/get-order`
```
filter @type = "REPORT"
| stats pct(@duration, 95) as p95, count(*) as calls by @log, bin(5m)
| sort p95 desc
```
