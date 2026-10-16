DOMAIN = "har_device"
PLATFORMS = ["sensor", "binary_sensor", "lock", "switch"]

# 轮询间隔（秒）。
# 车辆状态不会秒级变化，而服务端有风控（顶象/Ingeek）；30 秒 × 4 个接口
# 约合每天 1.15 万次请求，既不必要也容易触发风控。默认 10 分钟。
SCAN_INTERVAL_SECONDS = 600
