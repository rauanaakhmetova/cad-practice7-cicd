# SIS 4 cost estimate (lecture slide 28 method), eu-north-1, on-demand, before free tier.
# Unit prices: AWS Price List API (prices.py), region eu-north-1, 30 Nov 2026.
# Volumes: measured on the real stack (CloudWatch Duration, log bytes, code review).
N = 1_000_000                      # orders per month
GB = 1024 ** 3

P = dict(http_api=1.06e-6, lam_req=0.20e-6, lam_gbs_arm=0.0000133334,
         ddb_wru=0.67e-6, eb_event=1.00e-6, sqs_req=0.40e-6,
         log_gb=0.54, trace=5.00e-6, metric_month=0.30, alarm_month=0.10)

M = dict(co_mem_gb=128 / 1024, co_ms=125.0,          # create-order: 128 MB arm64, avg 125 ms
         co_log_b=1610,                               # bytes of logs per request (JSON + EMF + platform)
         cons_batch=4, cons_mem_gb=128 / 1024, cons_ms=404.0,  # consumer: 4 msgs/invocation, 404 ms
         cons_log_b=274,                              # consumer log bytes per message
         wru_put=1, wru_txn=4,                        # PutItem 1 KB = 1 WRU; transaction 2 items x 2 WRU
         sqs_req_per_msg=2,                           # send + share of receive/delete
         traced=0.05)                                 # default sampling at high traffic ~5 %

rows = [
    ('HTTP API request (front door, slide 28)', N * P['http_api']),
    ('Lambda create-order: requests', N * P['lam_req']),
    ('Lambda create-order: compute 128 MB x 125 ms (arm64)', N * M['co_mem_gb'] * M['co_ms'] / 1000 * P['lam_gbs_arm']),
    ('DynamoDB: 1 conditional PutItem (1 WRU)', N * M['wru_put'] * P['ddb_wru']),
    ('EventBridge: 1 OrderPlaced event', N * P['eb_event']),
    ('SQS: ~2 requests per message', N * M['sqs_req_per_msg'] * P['sqs_req']),
    ('Lambda consumer: requests (batch of 4)', N / M['cons_batch'] * P['lam_req']),
    ('Lambda consumer: compute 128 MB x 404 ms per batch', N / M['cons_batch'] * M['cons_mem_gb'] * M['cons_ms'] / 1000 * P['lam_gbs_arm']),
    ('DynamoDB: transaction of 2 writes (4 WRU)', N * M['wru_txn'] * P['ddb_wru']),
    ('CloudWatch Logs ingestion (1.61 KB + 0.27 KB)', N * (M['co_log_b'] + M['cons_log_b']) / GB * P['log_gb']),
    ('X-Ray traces (5 % sampled)', N * M['traced'] * P['trace']),
]
total = sum(v for _, v in rows)
obs = sum(v for n, v in rows if n.startswith(('CloudWatch', 'X-Ray')))
print(f"{'Component (per 1,000,000 orders, eu-north-1)':55} {'USD':>8}")
for n, v in rows:
    print(f"{n:55} {v:8.2f}")
print(f"{'TOTAL per 1M orders':55} {total:8.2f}")
print(f"Per order: ${total / N:.7f}   observability share: {obs / total * 100:.0f} %")
fixed = 2 * P['metric_month'] + P['alarm_month']
print(f"Fixed per month: 2 custom metrics + 1 alarm = ${fixed:.2f}; dashboard 0 (first 3 free)")
bad = N * 10 * 1024 / GB * P['log_gb']
print(f"If logs were 10 KB/request (print(event) + DEBUG, slide 29): logs alone = ${bad:.2f} per 1M")
for k in (100_000,):
    print(f"At {k:,} orders/month: ${total / N * k:.2f} + fixed ${fixed:.2f} (before free tier)")
