# 客户端上传协议与加密规范

> 客户端 SDK 在崩溃或满足上报条件时，将日志、Dump 加密压缩后上传到 Portal。

## 1. 总体流程

```
┌──────────┐  1. /api/v1/upload/init    ┌──────────┐
│ Client   │ ─────────────────────────▶ │  Portal  │
│ SDK      │ ◀───────────────────────── │          │
│          │   session_id, chunk_size   └──────────┘
│          │   put_url[] (分片直传)
│          │
│          │  2. PUT 分片 (并发)
│          │  ────▶ MinIO / Portal
│          │
│          │  3. /api/v1/upload/complete
│          │ ─────────────────────────▶
│          │ ◀───────────────────────── 200 OK + record_id
└──────────┘
```

## 2. 文件结构（上传前）

```
原始数据 → tar 归档 → zstd 压缩 → AES-256-GCM 加密 → base 文件
log files: app.log, av.log, render.log
       │
       ▼  tar -cf bundle.tar app.log av.log render.log
       │
       ▼  zstd -19 bundle.tar → bundle.tar.zst        (压缩)
       │
       ▼  AES-256-GCM(key, nonce, bundle.tar.zst)     (加密)
       │
       ▼  最终上传文件：<timestamp>-<uuid>.log.aes.zst
```

> Dump 由于本身已经是二进制紧凑格式，**只加密不压缩**：`<timestamp>-<uuid>.dmp.aes`

## 3. 密钥管理

### 3.1 密钥分层
```
            Master Key (KMS / 服务端 HSM)
                  │ HKDF-SHA256
                  ▼
         Product Key (per product)
                  │ HKDF-SHA256(salt=device_id)
                  ▼
            Session Key (AES-256-GCM 实际使用)
```

- **Master Key**：仅存储在服务端 KMS/HSM，绝不下发
- **Product Key**：每个产品（av-sdk / push-sdk）独立，每 90 天轮换
- **Session Key**：每次上传由客户端随机生成 32B，并用 Product Key 包裹（envelope encryption）随文件元数据上传

### 3.2 密钥获取（客户端首次启动）

```
POST /api/v1/keys/bootstrap
{
  "product": "av-sdk",
  "device_id": "abcdef...",
  "app_version": "1.5.2",
  "client_signature": "<HMAC of (device_id+ts) using built-in key>"
}

→ 200
{
  "product_key_id": "pk_2026Q2",
  "product_key_wrapped": "<base64 of product key wrapped by client device pubkey>",
  "expires_at": "2026-09-30T00:00:00Z"
}
```

客户端本地用安全存储（Keystore / Keychain / DPAPI）保存解包后的 Product Key；过期或失效时重新拉取。

> 注：服务端始终持有 Master Key，可对任意上传文件进行**离线解密**，便于 Web Portal 在线预览。

## 4. 加密算法明细

| 项 | 规范 |
|----|------|
| 算法 | AES-256-GCM |
| Nonce | 12 字节，每次加密随机生成 |
| Tag | 16 字节，附在密文末尾 |
| AAD | `product\0device_id\0timestamp\0file_type` |
| 压缩 | Zstandard level 19（log 类） |
| Hash | SHA-256（用于完整性校验） |

### 文件头格式（Magic + Header）

```
偏移  长度   字段
0     4      Magic = "AVLG"   (Audio/Video LoG)
4     1      Version = 0x01
5     1      Algo (0x01 = AES-256-GCM)
6     1      Comp (0x00=none, 0x01=zstd)
7     1      Type (0x01=log, 0x02=dump, 0x03=trace)
8     12     Nonce
20    32     Wrapped Session Key (用 Product Key 包裹)
52    8      Product Key ID (ASCII)
60    8      Plaintext size (uint64 LE)
68    32     SHA-256(plaintext)
100   N      Ciphertext
100+N 16     GCM Tag
```

客户端用 C++ 实现的伪代码见 [`client-sdk/cpp/encrypt.h`](../client-sdk/cpp/encrypt.h)。

## 5. 上传 API

### 5.1 init（创建会话）

```
POST /api/v1/upload/init
Authorization: Bearer <client_token>
Content-Type: application/json

{
  "product": "av-sdk",
  "type": "log",                          // log | dump | trace
  "filename": "20260612-142301-7f3a.log.aes.zst",
  "size": 1583920,
  "sha256": "<hex>",
  "metadata": {
    "device_id_hash": "7f3a9c2d",         // 客户端先 hash 一次
    "device_model": "iPhone15,3",
    "os": "iOS 17.5.1",
    "app_version": "1.5.2",
    "sdk_version": "2.3.1-release+1024.a1b2c3d",
    "user_id_hash": "ab12cd34",           // 可选，脱敏后
    "occurred_at": "2026-06-12T14:23:01Z",
    "tags": ["crash", "audio"]            // 业务自定义
  }
}

→ 200
{
  "session_id": "u_01H...",
  "chunk_size": 5242880,                   // 5MB
  "chunks": 1,
  "put_urls": [
    "https://minio.local/uploads/u_01H.../part-0?X-Amz-Signature=..."
  ],
  "expires_at": "2026-06-12T14:33:00Z"
}
```

### 5.2 分片上传（直传 MinIO，绕开 Portal 带宽）

```
PUT <put_url>
Content-Type: application/octet-stream
Content-Length: ...
<binary>
```

支持 **断点续传**：客户端记录每个 chunk 完成的 ETag，失败时仅重传未完成 chunk。

### 5.3 complete

```
POST /api/v1/upload/complete
{
  "session_id": "u_01H...",
  "parts": [
    { "index": 0, "etag": "..." }
  ]
}

→ 200
{
  "record_id": "log_01H...",
  "stored_path": "logs/av-sdk/2026/06/12/1.5.2/7f3a9c2d/20260612-142301-7f3a.log.aes.zst",
  "view_url": "https://portal.local/logs/log_01H..."
}
```

## 6. 触发上报的策略（客户端 SDK）

| 触发条件 | 类型 | 频控 |
|----------|------|------|
| 程序崩溃（捕获 SIGSEGV / Crashlytics） | dump + 最近 5 分钟 log | 立即（不限） |
| ANR / 主线程卡顿 > 5s | trace + log | 同设备每天 ≤ 3 次 |
| 用户主动反馈 ("摇一摇上报") | 最近 30 分钟 log | 同设备每天 ≤ 5 次 |
| 服务端下发指令（远程拉日志） | 指定时间段 log | 不限 |
| 关键错误埋点（音频丢帧 / 视频黑屏） | 当前会话 log | 每天 ≤ 10 次 |

- **断网时落地本地缓存**（最多 50MB），网络恢复后增量上传
- **仅 WiFi 上传**可配置（默认开启），4G/5G 下仅上传 < 1MB 的 dump
- **隐私合规**：上传前清洗 IMEI、IP、token，所有 device_id 必须 hash

## 7. Portal 端在线解密（Web Portal 流程）

1. 用户在 Portal 点击「预览日志」
2. 后端校验权限 → 从 KMS 取出 Master Key
3. 流式读取存储文件 → 解析文件头 → 用 Product Key 解包 Session Key
4. 流式 AES-GCM 解密 + zstd 解压 → 输出到浏览器
5. 全过程内存中操作，不在磁盘留明文（除非用户点击「导出明文 zip」）
6. 所有解密操作**记录审计日志**：who / when / which file / IP

```
GET /api/v1/logs/{record_id}/preview?lines=500&offset=0
Authorization: Bearer <user_token>

→ 200 text/plain  (流式)
2026-06-12 14:23:01.123 [INFO] AudioEngine: started
2026-06-12 14:23:01.456 [WARN] DeviceMonitor: lost device id=12
...
```

```
GET /api/v1/logs/{record_id}/download?format=plain
→ 302 → 一次性 signed url，10 分钟过期，返回明文 tar.gz
```

## 8. Dump 处理流程

1. 上传完成 → MQ（Redis Stream / RabbitMQ）投递任务
2. Worker：
   - 解密 dump → 原始 `.dmp`
   - 从 metadata 取 `sdk_version` → 查 `symbols` 表找对应符号包
   - 调用符号化工具：
     - Windows: `cdb -z dump.dmp -y SymbolPath -c "!analyze -v;q"`
     - macOS/iOS: `atos -arch arm64 -o AVSDK.dSYM/Contents/Resources/DWARF/AVSDK -l <load_addr> <addr>`
     - Android: `ndk-stack -sym symbols/arm64-v8a -dump trace.txt`
     - Linux: `addr2line -e libavsdk.so.debug -f -C 0xXXXX`
   - 生成 `*.stack.txt` 与摘要（崩溃线程、Top frames、模块版本）
3. 更新 DB，Portal 显示「已符号化 ✓」
4. 类似 crash 自动聚类（按 top frame hash），相同问题归并展示