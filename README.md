# 音视频 SDK 编译出包与日志/Dump 管理系统

面向中小团队的一站式 SDK 出包管理：
**Git 提交 → Jenkins 多平台编译 → 自动发布到 Portal → Web 上下载/查询 → 客户端加密上传日志/Dump → Web 一键解密+解压定位问题**。

```
                 ┌──────────────┐  webhook   ┌───────────────┐ build & sign  ┌───────────────┐
   git push ───► │   Gitea/Git  │ ─────────► │   Jenkins     │ ────────────► │ Build Agents  │
                 └──────────────┘            │ (Pipeline+Lib)│               │ (Win/Mac/Linux│
                                             └──────┬────────┘               │  /Android/iOS)│
                                                    │ publish (HTTPS)        └──────┬────────┘
                                                    ▼                               │
                                          ┌─────────────────────┐                   │
                                          │  Portal API (FastAPI)│ ◄───────────────┘
                                          │  + Storage (NFS/S3)  │      uploads (encrypted)
                                          └───────┬──────┬───────┘ ◄─────────────────────────── 客户端 SDK
                                                  │      │
                                              builds  logs/dumps
                                                  ▼      ▼
                                          ┌─────────────────────┐
                                          │  Web 控制台 (Vue3)   │  下载明文 / 预览 / 符号化
                                          └─────────────────────┘
```

## 目录

| 目录 | 作用 |
| ---- | ---- |
| `docs/` | 设计文档：存储布局、版本策略、Jenkins 部署、上传协议、保留策略、安全。 |
| `ci/` | `Jenkinsfile` + Shared Library + 各平台构建脚本 + 发布脚本。 |
| `server/` | Portal 后端 (FastAPI + SQLAlchemy + PostgreSQL)，提供 builds/logs/dumps/admin 等 API。 |
| `web/` | Portal 前端 (Vue3 + Element Plus + Vite)。 |
| `client-tools/` | 客户端日志/Dump 上传脚本 + 加密格式实现 + 离线 CLI 工具 `sdkpkg`。 |
| `deploy/` | docker-compose、Dockerfile、Nginx 配置、`.env.example`。 |

## 快速开始

### 0. 准备

- 一台 Linux 服务器（>=4 vCPU / 8 GB / 1 TB 数据盘），已安装 docker + docker compose。
- 已申请内网域名，如 `sdk-portal.intra` 并签发 TLS 证书（可选，HTTP 也可用）。
- 一台或多台 Jenkins agent（Android/iOS 需 macOS）。

### 1. 启动 Portal + Jenkins

```bash
cd sdk-build-system/deploy
cp .env.example .env && vim .env       # 改密钥
docker compose build
docker compose up -d
docker compose logs -f portal-api      # 等待 "Application startup complete"
```

访问：

- Portal 控制台：`http://<host>/`（首次用 `admin@local` / `admin` 登录，登录后立即改密码并新建团队成员账号）
- Jenkins：`http://<host>:8080/`

### 2. 在 Jenkins 中接入项目

参考 `docs/03-jenkins-setup.md`：

1. 安装插件：`Pipeline`、`Git`、`Credentials`、`Pipeline: Shared Groovy Libraries`、`Generic Webhook Trigger`、`Configuration as Code`（可选）。
2. **Manage Jenkins → Configure System → Global Pipeline Libraries** 添加 `sdk-build-system`，指向本仓库 `ci/shared-lib`。
3. 配置全局凭据：
   - `portal-ci-token` (Secret text)：从 Portal Admin 页签 → 用户管理新建 role=`ci` 用户的 API Token。
   - `portal-base-url`：例如 `https://sdk-portal.intra`。
4. 在你的 SDK 仓库根目录添加 `Jenkinsfile`：
   ```groovy
   @Library('sdk-build-system') _
   sdkPipeline(
     product:   'rtc-sdk',
     platforms: ['android', 'ios', 'windows', 'linux'],
     channel:   env.BRANCH_NAME == 'release' ? 'release' :
                env.BRANCH_NAME ==~ /test\/.*/ ? 'rc' : 'dev'
   )
   ```
5. 用 Generic Webhook Trigger 配置 Gitea/GitHub Webhook，触发条件：push / tag。

### 3. SDK 集成上传

把 `client-tools/sdk_log_uploader.py`、`sdk_dump_uploader.py`、`sdk_crypto.py` 一起 vendor 进 SDK，或封装为各平台原生模块。  
关键点：

- 密钥派发：SDK 启动时通过 HTTPS 拉取当前 `key_id` 对应的对称密钥，缓存到安全存储（Keychain / Keystore / Credential Manager）。
- 日志归档：默认 100MB 滚动 + 7 天本地保留，发生 crash 或用户主动反馈时再上传。
- 上传前缀：必须填 `product / version / platform / device_id / occurred_at`，便于服务端归档与检索。

### 4. Web 控制台主要功能

- **Builds**：按产品/平台/通道筛选编译包；展示提测/发布状态；下载包/符号表；查看 Jenkins 链接。
- **Logs**：按 device/user/时间筛选；点击「明文」直接下载已解密+解压的日志；尾部 N 行在线预览。
- **Dumps**：列出崩溃 dump；详情页可下载 `.dmp`、触发服务端符号化、绑定 issue URL；自动按 `crash_signature` 聚合相似崩溃。
- **Admin**：用户/角色管理、审计日志、存储统计、立即执行保留策略。

### 5. 命令行排障 (`sdkpkg`)

```bash
pip install -r client-tools/requirements.txt
# 检查包内容/AAD
python client-tools/cli/sdkpkg.py inspect crash.dmp.enc
# 解密
python client-tools/cli/sdkpkg.py decrypt crash.dmp.enc -o crash.dmp \
       --key-hex 0123...   --key-id dump-2024-01
# 直接从 portal 拉并解密
python client-tools/cli/sdkpkg.py pull --endpoint https://sdk-portal.intra \
       --token $TOKEN --kind log --id 123 -o session.log --keyring keyring.json
```

## 设计要点速览

详见 `docs/`：

- **包管理（docs/01, docs/02）**：
  - 目录：`/storage/builds/{product}/{platform}/{channel}/{version}-{buildId}/…`
  - 通道分离：`dev` 每次推送即出包，`rc` 提测专用并打 `提测标签`，`release` 仅从受保护分支/tag 出包并双人审批升级。
  - 同时归档 `pkg.zip`、`symbols.tar.zst`、`sbom.json`、`metadata.json`、构建日志、签名证据。
  - 版本号规范：`<MAJOR>.<MINOR>.<PATCH>[-rc.N|-dev.N+sha]`，通道升级只是「重新挂指针 + 拷贝/硬链接」，永不重新编译，保证二进制一致性。
- **Jenkins（docs/03）**：使用 Shared Library 统一 `checkout → build → package → sign → publish → notify` 流程；多平台 `parallel`；artifact 与 build console log 都通过 `publish.sh` 落到 Portal。
- **客户端上传（docs/04）**：统一 `.enc` 信封（AES-256-GCM + zstd），AAD 携带元数据；服务端按 sha256 去重；后台 worker 异步解密入库以避免阻塞 HTTP 上传。
- **保留策略（docs/05）**：dev 包 14 天滚动；rc/release 永久保留；logs 90 天；dumps 180 天；按桶配置可在 Admin 页一键执行/查看。
- **安全（docs/06）**：RBAC、JWT、操作审计、密钥分层（每年一轮换）、按需符号表权限单独隔离，TLS+mTLS（可选）。

## 仓库结构

```
sdk-build-system/
├─ README.md                  ← 本文
├─ docs/                      ← 6 篇设计文档
├─ ci/
│  ├─ Jenkinsfile             ← 顶层 declarative 模板
│  ├─ shared-lib/vars/sdkPipeline.groovy
│  └─ scripts/                ← build-*.sh + package.sh + publish.sh
├─ server/                    ← FastAPI Portal
│  ├─ requirements.txt
│  └─ app/{main, db, models, crypto, storage, security, ...}.py
│        └─ routers/{auth,builds,logs,dumps,admin}.py
├─ web/                       ← Vue3 控制台
│  ├─ package.json / vite.config.js / index.html
│  └─ src/{api,router,App.vue, views/*.vue}
├─ client-tools/
│  ├─ sdk_crypto.py           ← envelope 加解密
│  ├─ sdk_log_uploader.py
│  ├─ sdk_dump_uploader.py
│  └─ cli/sdkpkg.py
└─ deploy/
   ├─ docker-compose.yml
   ├─ Dockerfile.portal / Dockerfile.web
   ├─ nginx/portal.conf
   └─ .env.example
```

## 下一步建议（路线图）

1. 接入企业 IdP（OIDC/LDAP）替换内置账号。
2. 把对称密钥派发升级为 hybrid (RSA-OAEP + AES-GCM)，并接入云 KMS。
3. 大文件改 S3 直传（pre-signed URL），Portal 仅记元数据，Nginx X-Accel 改为 302。
4. 接入崩溃聚合服务（基于 `crash_signature` + 自动 issue 链接）。
5. 接入飞书/钉钉机器人，将提测/发布事件、崩溃尖峰自动播报。