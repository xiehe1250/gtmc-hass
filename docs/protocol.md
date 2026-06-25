# 协议解析说明（HAR）

## 来源
- HAR 文件记录了 HTTP/WS 请求响应的详细信息，包括头、Cookie、载荷与时间戳。

## 识别与建模
- 端点：按方法与完整 URL 唯一标识。
- 鉴权：提取 `Authorization`/`Cookie` 等字段，运行时由配置提供。
- 响应结构：通过示例响应体推断字段类型与实体映射建议。
- 通道：`_resourceType: websocket` 记录 WS 端点。

## 产物
- `schemas/http_schema.json`：端点清单与示例。
- `schemas/ws_channels.json`：WS 通道列表。

## 行为特性
- 轮询间隔：依据 HAR 时间分布，默认 15–30 秒。
- 错误策略：HTTP 4xx/5xx 记录用于确定重试与退避策略。

## 边界与异常
- HAR 不包含设备固有心跳细节时，通过 WS 或轮询弥补。
- 对于自定义字段，保持透明传递，避免强假设。

