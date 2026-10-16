# 0.2.0

本版本基于对 **丰云行 iOS 6.34.0** 的抓包与前端 bundle 逆向重新核对了一遍请求层。
签名算法本身经真实流量复算 **28/28 全部匹配**，本次主要修复周边缺陷。

## 修复

- **修复 token 失效后无法重新认证（重要）**
  `__init__.py` 中 `except Exception` 会把 `ConfigEntryAuthFailed` 转成 `UpdateFailed`，
  导致 HASS 永远不会触发重新认证流程，用户只能删除集成重加。现在该异常会原样抛出。

- **修复空调控制报文与 App 不一致（重要）**
  真实抓包显示两者**字段构成与类型都不同，不可对调**：
  - 开空调：完整字段（`airConditionTemperature` / `frontDefogger` / `rearDefogger` /
    `seatStatus` / `seatList`），`status` 为**数字** `1`
  - 关空调：精简字段（仅 `airConditioningType` + `combinationContent`），
    `status` 为**字符串** `"0"`

  此前两条分支的字段构成正好相反。

- **修复风控指纹偏差**
  - `appVersion` 与 UA 中的版本号由 `6.31.0` 更新为 **`6.34.0`**（与当前 App 一致）
  - `nonce` 改为 `randint(0, 999999)`：App 会生成 6 位随机串再去前导零，
    因此实测约 10% 为 5 位；此前恒定 6 位是一个可识别的固定特征
  - 补齐 App 会发送的 `userName` 头

- **降低轮询频率**
  默认间隔由 **30 秒** 改为 **10 分钟**（新增 `const.SCAN_INTERVAL_SECONDS`）。
  原设置配合 4 个接口约合每天 1.15 万次请求，对车辆状态毫无必要，
  且显著增加触发服务端风控（顶象/Ingeek）的概率。

- **`combination_control` 补齐 `combinationContent` 字段**，与 App 实际报文一致。

- **`GtmcAcSwitch.is_on`** 不再假定 `ac_status` 一定是字符串。

## 新增

- **支持 GET 请求签名**（`_get`）。
  GET 没有 body，签名明文是 query string，且**值必须使用解码后的原始值**
  （例如 `city=广州市` 而非 `city=%E5%B9%BF%E5%B7%9E%E5%B8%82`）；App 的 GET 也不带
  `Content-Type`。此前只有 `_post`，一旦新增 GET 接口会全部签名失败。

- **车况接口路径回退**。6.34.0 起 App 已改用
  `/api/vhcApp/newApp/servicePage/getVhcConditionInfo`，旧版
  `/api/vhcApp/vhcNet/getVhcConditionInfo` 仍被集成沿用；现在会先按旧路径请求，
  业务码非 200 且非 token 失效时自动回退到新路径，避免厂商切换路径导致集成整体失效。

- 配置向导新增 `invalid_auth` 错误提示，token 失效时给出明确指引，不再统一报
  “Token 验证失败”。

## 说明

- 签名密钥硬编码在前端 bundle 中，**厂商更新前端即可能失效**。
  建议升级 App 后核对 `/fyyxApp/static/js/index.<hash>.js` 中的
  `88630de1459c14704317dc41b2899f18` 与 `exuOGsPs93NZsywgOF4TJw==`。
- 经实测确认：App 重新登录会使旧 token 立即失效（`resultCode=40303`,
  `errMsg="user was kicked out"`）。因此**建议使用家庭共享（副驾共享）账号**获取 token，
  使集成与手机主账号 App 分属两个会话，互不影响。

# 0.1.0
- 初始发布：支持基于 HAR 的 HTTP 状态轮询与开关控制；提供 sensor/binary_sensor/switch；包含配置向导与基础测试。
