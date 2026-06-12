# 存储目录与命名规范

> 制品库、符号表、日志、Dump 的物理存储与逻辑组织约定。

## 1. 根目录布局（以本地 NFS 为例，MinIO 用 bucket 等价替换）

```
/data/sdk-builds/                          # 根目录（建议独立挂载点，单独 quota）
├── packages/                              # ① 编译产物（SDK 二进制包）
│   ├── dev/                               #   开发通道（每次 push 触发）
│   ├── alpha/                             #   内部冒烟
│   ├── beta/                              #   提测版本（QA）
│   ├── rc/                                #   预发布
│   ├── release/                           #   正式线上版本（只增不改）
│   └── hotfix/                            #   线上紧急修复
│       └── <product>/                     #     产品线，如 av-sdk / push-sdk
│           └── <version>/                 #     语义化版本，如 2.3.1
│               └── <build_id>/            #     CI 构建号，如 b1024
│                   ├── android/
│                   │   ├── av-sdk-2.3.1-release.aar
│                   │   ├── av-sdk-2.3.1-release.aar.sha256
│                   │   └── manifest.json
│                   ├── ios/
│                   │   ├── AVSDK.xcframework.zip
│                   │   └── manifest.json
│                   ├── windows/
│                   │   ├── av-sdk-2.3.1-x64.zip
│                   │   ├── av-sdk-2.3.1-x86.zip
│                   │   └── manifest.json
│                   ├── macos/
│                   ├── linux/
│                   └── build-info.json    # 构建元数据（git, jenkins, 编译参数）
│
├── symbols/                               # ② 符号表（与 packages 严格 1:1）
│   └── <product>/<version>/<build_id>/
│       ├── android/
│       │   ├── arm64-v8a/libavsdk.so.sym
│       │   ├── armeabi-v7a/libavsdk.so.sym
│       │   └── mapping.txt                # ProGuard / R8 mapping
│       ├── ios/
│       │   └── AVSDK.dSYM.zip
│       ├── windows/
│       │   ├── x64/avsdk.pdb
│       │   └── x86/avsdk.pdb
│       ├── macos/
│       └── linux/
│           └── x86_64/libavsdk.so.debug
│
├── logs/                                  # ③ 客户端上报日志（加密压缩包）
│   └── <product>/                         #     按产品分目录
│       └── <yyyy>/<mm>/<dd>/              #     按日期分桶，便于归档
│           └── <app_version>/             #     客户端 App 版本
│               └── <device_id_hash>/      #     设备 ID 哈希（脱敏，前 8 位）
│                   ├── 20260612-142301-<uuid>.log.aes.zst
│                   └── 20260612-142301-<uuid>.meta.json
│
├── dumps/                                 # ④ 客户端崩溃 Dump
│   └── <product>/<yyyy>/<mm>/<dd>/<app_version>/
│       └── <device_id_hash>/
│           ├── 20260612-142301-<uuid>.dmp     # 原始 minidump
│           ├── 20260612-142301-<uuid>.meta.json
│           └── 20260612-142301-<uuid>.stack.txt  # 异步符号化结果
│
├── reports/                               # ⑤ 单测、覆盖率、静态扫描报告
│   └── <product>/<build_id>/
│       ├── coverage/index.html
│       ├── junit.xml
│       └── sonar.json
│
├── tmp/                                   # ⑥ 上传中转区（接收 chunk）
│   └── <upload_session_id>/
│
└── trash/                                 # ⑦ 待回收（生命周期策略移入，N 天后真删）
    └── <yyyy-mm-dd>/...
```

## 2. 命名规范

### 2.1 包文件名
```
<product>-<version>-<channel>[-<arch>][-<variant>].<ext>
例：
  av-sdk-2.3.1-release-arm64.aar
  av-sdk-2.3.1-beta-x64-debug.zip
```

### 2.2 日志/Dump 文件名
```
<yyyymmdd>-<HHMMSS>-<uuidv4>.<type>.<ext>
例：
  20260612-142301-7f3a9c2d-...-e1.log.aes.zst
  20260612-142302-7f3a9c2d-...-e1.dmp
```
- 时间戳为 **设备本地 UTC 时间**
- UUIDv4 防止同一秒多文件冲突
- `.aes` 表示 AES-256-GCM 加密层；`.zst` 表示 Zstandard 压缩层
- 解密链顺序：`.aes.zst` → 解密 → 解压 → 原始日志（多个 .txt）

## 3. manifest.json 示例

每个 build 目录下的 `manifest.json`，是 Web Portal 列表与下载页的元数据源（DB 也存一份）：

```json
{
  "product": "av-sdk",
  "version": "2.3.1",
  "channel": "beta",
  "build_id": "b1024",
  "build_time": "2026-06-12T06:11:42Z",
  "git": {
    "repo": "git@gitlab.local:av/av-sdk.git",
    "branch": "release/2.3.x",
    "commit": "a1b2c3d4e5f6789",
    "tag": "v2.3.1-beta",
    "author": "zhangsan@team.com",
    "message": "fix: audio device hot-plug crash"
  },
  "jenkins": {
    "job": "av-sdk/release-2.3.x",
    "build_number": 1024,
    "url": "https://jenkins.local/job/av-sdk/1024/"
  },
  "artifacts": [
    {
      "platform": "android",
      "arch": "all",
      "file": "av-sdk-2.3.1-beta.aar",
      "size": 4823901,
      "sha256": "f1e2d3c4..."
    },
    {
      "platform": "ios",
      "arch": "arm64+sim",
      "file": "AVSDK.xcframework.zip",
      "size": 7821334,
      "sha256": "9a8b7c6d..."
    }
  ],
  "symbols": [
    {
      "platform": "android",
      "arch": "arm64-v8a",
      "file": "symbols/android/arm64-v8a/libavsdk.so.sym",
      "sha256": "..."
    }
  ],
  "release_notes": "release-notes/2.3.1-beta.md",
  "dependencies": [
    { "name": "ffmpeg", "version": "5.1.4" },
    { "name": "openssl", "version": "3.0.13" }
  ],
  "test_report": "reports/av-sdk/b1024/junit.xml",
  "promoted_from": null
}
```

## 4. 通道流转（Promote 而非重新编译）

```
dev ──▶ alpha ──▶ beta ──▶ rc ──▶ release
                                    │
                                    └─▶ hotfix (基于某 release tag)
```

- **同一个 build 产物可以被"提升"到下游通道**，避免重新编译造成二进制不一致
- Promote 操作不复制文件，只在 DB 中追加一条 `promotion` 记录并建立 **硬链接 / S3 copy**
- `release` 通道为**只读**，进入后任何人不可删除，只能通过保留策略归档到 `trash/`

## 5. 权限矩阵

| 角色 | dev | alpha | beta | rc | release | hotfix | logs | dumps |
|------|-----|-------|------|----|---------|--------|------|-------|
| Developer | R/W | R/W | R | R | R | R | R | R |
| QA | R | R | R/W (提测确认) | R | R | R | R | R |
| Release Manager | R | R | R | R/W | R/W (审批) | R/W | R | R |
| SDK 集成方（外部） | - | - | - | R (受限) | R | R | - | - |
| Admin | R/W | R/W | R/W | R/W | R/W | R/W | R/W | R/W |

R = 读/下载，W = 写/上传/删除。所有 W 操作进审计日志。