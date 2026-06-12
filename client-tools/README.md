# 客户端 SDK 工具集

| 工具 | 说明 |
| ---- | ---- |
| `sdk_log_uploader.py` | SDK 集成端使用，将运行日志加密压缩后上传到服务器。 |
| `sdk_dump_uploader.py` | SDK 崩溃后将 .dmp 或 native 崩溃文件加密压缩上传。 |
| `sdk_crypto.py` | 加密格式实现（被上述两个脚本与服务端共用），单文件可移植。 |
| `sdkpkg`（在 `cli/` 目录） | 桌面端 CLI 工具，给开发/测试同学**本地解密+解压**离线包。 |

## 加密格式约定（与服务端 `server/app/crypto.py` 兼容）

```
+--------- header (固定) ---------+----- ciphertext -----+
| magic(4) "SDKE"                |                      |
| version(1) = 0x01              |                      |
| alg(1)     = 0x01 (AES-256-GCM)|                      |
| flags(1)   bit0=zstd, bit1=gzip|                      |
| reserved(1)= 0x00              |                      |
| key_id_len(1) + key_id         |                      |
| nonce(12)                      |                      |
| aad_len(2) + aad (JSON)        |                      |
| ct_len(8)                      |  ciphertext + tag    |
+--------------------------------+----------------------+
```

- 明文先做压缩（默认 zstd，回退 gzip），再做 AES-256-GCM 加密。
- `aad` 内携带 `product/version/platform/device_id/occurred_at/sdk_version/key_id` 等元数据并参与认证。
- `key_id` 指明使用的对称密钥版本，便于服务端轮换 / 报废旧密钥。
- 客户端**内嵌的公钥**会将随机生成的 `data_key` 用 RSA-OAEP 包裹后放进 header；服务端使用对应私钥解出 `data_key` 再解密——这种 hybrid 模式可避免在客户端硬编码长期对称密钥。

> 简化版（默认实现）：客户端与服务端共享一份 KMS 派发的对称密钥（通过 SDK 拉取或编译期注入），便于初期落地。后续可平滑切换到 hybrid 模式而不破坏 header 格式。