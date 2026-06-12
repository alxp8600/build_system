# 版本号与通道（Channel）管理策略

## 1. 版本号规范

采用扩展的 **SemVer 2.0**：

```
MAJOR.MINOR.PATCH-CHANNEL+BUILD.GITSHA

例：
  2.3.1-beta+1024.a1b2c3d
  2.3.1-rc.2+1098.f0e9d8c
  2.3.1+1102.0a1b2c3        ← release（无预发布段）
  2.3.2-hotfix.1+1110.aabbcc
```

| 字段 | 含义 | 来源 |
|------|------|------|
| MAJOR | 不兼容 API 变更 | 人工，写入 `VERSION` 文件 |
| MINOR | 向后兼容的新功能 | 人工 |
| PATCH | 向后兼容的 bug 修复 | 人工 / 自动递增 |
| CHANNEL | 通道标识 | 由分支 / 触发方式自动映射 |
| BUILD | Jenkins 构建号 | `${BUILD_NUMBER}` |
| GITSHA | 提交短哈希（7位） | `git rev-parse --short HEAD` |

> 客户端 SDK 编译时通过 `-DSDK_VERSION=...` 注入 C 宏 / Gradle BuildConfig / iOS plist，运行时可通过 `SDK_GetVersion()` 读取，便于日志中追溯。

## 2. 分支 ↔ 通道映射（CI 自动判断）

| 分支模式 | 触发条件 | 通道 | 是否归档 | 是否通知 |
|----------|----------|------|----------|----------|
| `feature/*`、`bugfix/*` | push | dev | 否（仅保留最近 20 个） | 仅作者 |
| `develop` | push | alpha | 保留 90 天 | 团队群 |
| `release/x.y` | push | beta | 保留 180 天 | QA + 团队群 |
| `release/x.y` | 打 `v*-rc.N` tag | rc | 保留 1 年 | QA + PM + Dev |
| `release/x.y` | 打 `v*` tag（无 -rc） | release | 永久（除非人工归档） | 全公司 |
| `hotfix/*` | push + tag `v*-hotfix.N` | hotfix | 保留 1 年 | 全员 + 值班 |

## 3. 通道流转流程（State Machine）

```
   ┌────────┐ promote ┌────────┐ promote ┌────────┐ promote ┌──────┐ promote ┌─────────┐
   │  dev   │────────▶│ alpha  │────────▶│  beta  │────────▶│  rc  │────────▶│ release │
   └────────┘         └────────┘         └────────┘         └──────┘         └─────────┘
                                              │                                   │
                                              │ reject (回退)                     │ critical bug
                                              ▼                                   ▼
                                          ┌────────┐                         ┌─────────┐
                                          │ dev    │                         │ hotfix  │
                                          │ (修复) │                         └─────────┘
                                          └────────┘
```

### Promote 操作

```bash
# CLI / Web Portal 触发
sdkctl promote --product av-sdk --version 2.3.1 --build b1024 \
               --from beta --to rc --approver lisi@team.com \
               --reason "QA 回归全通过，准备灰度"
```

后端行为：
1. **校验权限**（只有 Release Manager+ 可 promote 到 rc/release）
2. **校验签名**（artifacts 的 SHA256 与原通道一致）
3. **建立硬链接**（本地存储）或 **S3 server-side copy**（MinIO/OSS），不重新编译、不重新上传
4. **更新 DB**：写入 `promotions` 表，更新 `artifacts.current_channel`
5. **触发通知**（钉钉/企微/邮件）
6. **生成审计日志**

### 关键约束

- **不可越级 promote**：必须 dev→alpha→beta→rc→release 顺序通过，避免未经测试的版本直接进入生产
- **同一 build 在一个通道只能存在一次**：promote 自动覆盖前一个相同 (product, version, channel) 的记录，但保留历史 promotion 链
- **release 通道写入需双人审批**（在 Portal 配置 `release.require_approvers=2`）
- **hotfix 必须基于某个 release tag**：CI Pipeline 检查 `git merge-base` 是否在 release tag 链上

## 4. 提测版本 vs 线上版本管理

| 项 | 提测（beta/rc） | 线上（release/hotfix） |
|----|-----------------|------------------------|
| 触发 | 开发分支 push / release 分支 push | tag `v2.3.1` / `v2.3.1-hotfix.1` |
| 编译配置 | `-O2 -g`（保留断言、调试符号） | `-O3 -g`（保留符号但分离到 symbols/） |
| Strip 策略 | 不 strip | strip 后，独立产出 `.sym/.pdb/.dSYM` |
| 签名 | Debug 证书 | Release 证书 + Notarize（macOS/iOS） |
| 加固/混淆 | 关闭（便于调试） | 开启（ProGuard/R8、ollvm 可选） |
| 上传通道 | beta / rc | release / hotfix |
| 审批 | QA Lead 单人 | Release Manager + 1 名 Dev Lead |
| 通知 | QA 群 | 全员 + 客户邮件 + 文档站更新 |
| 灰度 | 内部 dogfood | 按客户分批：5% → 20% → 50% → 100% |
| 回滚 | 简单丢弃 | Web Portal 一键回滚到上个 release |

## 5. 客户端 SDK 集成方查看版本

集成方通过 Portal 只能看到 **rc 受限** + **release** + **hotfix** 通道：

```
GET https://portal.local/api/v1/public/releases?product=av-sdk
Authorization: Bearer <client_token>

→ 返回：
[
  { "version": "2.3.1", "channel": "release", "release_date": "...", "download_url": "...", "notes_url": "..." },
  { "version": "2.3.0", "channel": "release", "deprecated": false, ... },
  { "version": "2.2.5", "channel": "release", "deprecated": true,  "eol_date": "2026-12-31" }
]
```

`deprecated=true` 会在 Portal 上显示黄色标签，客户端 SDK 启动时若发现自身已 deprecated，会在 log 中提示并上报埋点。

## 6. release notes 自动生成

CI 在打 tag 时执行：

```bash
git log v2.3.0..v2.3.1 --pretty=format:"- %s (%an)" \
    | grep -E "^- (feat|fix|perf|breaking)" \
    > release-notes/2.3.1.md
```

约定 commit message 前缀（Conventional Commits）：`feat:` / `fix:` / `perf:` / `breaking:` / `chore:` / `docs:` / `refactor:` / `test:`。
非前 4 类不进 release notes，CI 会用 `commitlint` 拦截不合规 commit。