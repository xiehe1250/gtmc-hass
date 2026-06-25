# 从 HAR 文件自动提取配置

## 目标字段
- `base_url`：服务基础地址（协议+主机）
- `auth_type`：`token`、`cookie` 或 `none`
- `token`：从 `Authorization: Bearer <token>` 提取
- `cookie`：从 `Cookie: <cookie>` 提取
- `device_id`：从 URL 路径段 `/device/<id>/...` 推断

## 提取逻辑
- 主机统计挑选出现次数最多的主机作为 `base_url`
- `Authorization` 以 `Bearer ` 开头则识别为 `token`
- 无 `token` 时若存在 `Cookie` 则识别为 `cookie`
- 从 URL 路径中定位 `device/<id>` 段作为 `device_id`

## 运行与输出
- 将你的 `*.har` 放在 `samples/`
- 运行工具会输出：
  - `schemas/http_schema.json`
  - `schemas/ws_channels.json`
  - `schemas/config_suggestion.json`

