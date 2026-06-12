# Jenkins 搭建与 Pipeline 说明

## 1. 为什么选 Jenkins（针对中小团队）

| 维度 | Jenkins | GitLab CI | GitHub Actions | Drone |
|------|---------|-----------|----------------|-------|
| 自托管成本 | 低（单机即可） | 需 GitLab Runner | 需 self-hosted runner | 低 |
| 插件生态 | ★★★★★（1800+） | ★★★ | ★★★★ | ★★ |
| 多平台构建（Win/macOS/Linux/Android/iOS） | ★★★★★ | ★★★ | ★★★ | ★★ |
| 与 Gitea/GitLab/Gerrit 集成 | ★★★★★ | 仅 GitLab | 仅 GitHub | ★★★ |
| 学习曲线 | 中（Pipeline DSL） | 易 | 易 | 易 |
| 矩阵构建 / 并行节点 | ★★★★★ | ★★★ | ★★★ | ★★★ |
| 凭据管理 / 签名密钥 | ★★★★（Credentials） | ★★★ | ★★★ | ★★ |
| **结论** | **推荐**：插件丰富、节点扩展灵活 | 备选（已用 GitLab 时） | 不推荐（依赖外网/付费） | 不推荐 |

## 2. 节点（Agent）规划

| 节点 | 用途 | 配置建议 | 标签 (label) |
|------|------|----------|-------------|
| jenkins-master | 调度、UI、不跑构建 | 2C/4G/50G | master |
| linux-build-01/02 | Linux/Android 编译 + 单测 | 8C/16G/200G SSD | `linux android` |
| macos-build-01 | macOS/iOS 编译 + 签名 + Notarize | Apple Silicon Mac mini 16G | `macos ios` |
| win-build-01 | Windows MSVC 编译 | 8C/16G/200G | `windows` |
| docker-pool | 跑容器化任务（lint、SAST、扫描） | 任一 Linux 节点 + Docker | `docker` |

> 多产品线时，按产品做 **Folder** + **Multibranch Pipeline**，共享 **Shared Library**。

## 3. Jenkins 全局插件清单（必装）

- **Pipeline**（包含 workflow-aggregator）
- **Multibranch Pipeline** + **Branch API**
- **Git** / **GitLab Plugin** / **Gitea Plugin**（按需）
- **Generic Webhook Trigger**（接 Webhook 不受 SCM 限制）
- **Credentials Binding** / **SSH Agent**
- **Pipeline: Shared Groovy Libraries**
- **Workspace Cleanup**
- **AnsiColor**
- **Timestamper**
- **JUnit** + **Cobertura/JaCoCo**
- **HTML Publisher**（发布覆盖率/Sonar 报告）
- **Email Extension** + **DingTalk** / **企业微信** 通知
- **ThinBackup** / **Configuration as Code (JCasC)**
- **Lockable Resources**（保护签名机、防并发占用）
- **Build Discarder**（控制磁盘）
- **Matrix Authorization** / **Role-based Authorization Strategy**

## 4. JCasC（Configuration as Code）骨架

详见 [`ci/jenkins/jcasc.yaml`](../ci/jenkins/jcasc.yaml)

## 5. 凭据（Credentials）规划

| 凭据 ID | 类型 | 用途 |
|---------|------|------|
| `git-ssh-key` | SSH Username with private key | 拉取代码 |
| `portal-upload-token` | Secret text | 调用 Portal `/api/v1/builds/upload` |
| `android-keystore` | Secret file | Release 签名 keystore |
| `android-keystore-pass` | Secret text | keystore 密码 |
| `ios-cert-p12` | Secret file | iOS 发布证书 |
| `ios-cert-pass` | Secret text | p12 密码 |
| `apple-app-store-key` | Secret file | App Store Connect API Key |
| `gpg-sign-key` | Secret file | 包 GPG 签名 |
| `dingtalk-webhook` | Secret text | 通知 webhook |
| `sonar-token` | Secret text | 静态扫描 |

> 严禁在 Jenkinsfile 中明文出现密钥；统一用 `withCredentials { ... }` 注入到环境变量并在退出 block 时自动清理。

## 6. Pipeline 文件结构

```
项目根目录/
├── Jenkinsfile                     # Multibranch 入口（仅声明 pipeline，调 Shared Library）
├── ci/
│   ├── jenkinsfiles/
│   │   ├── pr.Jenkinsfile          # PR 验证：lint + 单测
│   │   ├── nightly.Jenkinsfile     # 每晚全量构建
│   │   └── release.Jenkinsfile     # tag 触发的发布流程
│   ├── scripts/
│   │   ├── build-android.sh
│   │   ├── build-ios.sh
│   │   ├── build-windows.ps1
│   │   ├── build-linux.sh
│   │   ├── build-macos.sh
│   │   ├── package.sh              # 统一打包成 zip + manifest.json
│   │   ├── publish.sh              # 上传到 Portal
│   │   └── notify.sh
│   └── shared-lib/                 # Jenkins Shared Library（独立 git 仓库）
│       └── vars/
│           ├── sdkPipeline.groovy
│           ├── buildMatrix.groovy
│           └── publishToPortal.groovy
```

## 7. 触发逻辑

### 7.1 Webhook（GitLab/Gitea 都支持）

```
GitLab → Webhook → Jenkins 的 Generic Webhook Trigger 端点
  payload: {ref, commits, project, ...}
  → Jenkins 解析 ref → 决定使用哪个 Jenkinsfile
```

Multibranch Pipeline 自动扫描分支与 tag，无需为每个分支手工建 job。

### 7.2 分支/Tag 与 Jenkinsfile 映射（Shared Library 里实现）

```groovy
// vars/sdkPipeline.groovy
def call(Map cfg) {
  def channel = detectChannel(env.BRANCH_NAME, env.TAG_NAME)
  switch (channel) {
    case 'dev':     return runFast(cfg)         // lint + 增量构建
    case 'alpha':
    case 'beta':    return runFull(cfg)         // 全平台 + 单测 + 集成测试
    case 'rc':
    case 'release': return runRelease(cfg)      // 全平台 + 签名 + Notarize + 审批
    case 'hotfix':  return runHotfix(cfg)
  }
}
```

## 8. 构建流水线阶段（Stages）

```
┌─────────────────────────────────────────────────────────────────────────┐
│ Stage 1: Checkout & Setup     (master, 1m)                              │
│   - git checkout / submodule update                                     │
│   - 决定 channel、version、build_id                                      │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 2: Lint & Static Analysis   (docker, 3m, 并行)                     │
│   - clang-tidy / cppcheck                                                │
│   - SonarQube / CodeQL                                                   │
│   - commitlint                                                           │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 3: Build Matrix         (各平台节点, 并行, 15~30m)                  │
│   ┌─ android (linux)                                                     │
│   ├─ ios     (macos)                                                     │
│   ├─ windows (windows)                                                   │
│   ├─ macos   (macos)                                                     │
│   └─ linux   (linux)                                                     │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 4: Unit Test & Coverage    (各平台节点, 并行, 10m)                  │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 5: Strip & Symbol Extract  (5m)                                    │
│   - 分离调试符号到 symbols/                                              │
│   - strip 原 binary                                                      │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 6: Package                  (3m)                                   │
│   - 生成统一 zip / aar / xcframework                                     │
│   - 生成 sha256                                                          │
│   - 生成 manifest.json                                                   │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 7: Sign (release/hotfix 才执行) (5m)                                │
│   - Android: jarsigner / apksigner                                       │
│   - iOS/macOS: codesign + notarytool                                     │
│   - Windows: signtool                                                    │
│   - GPG 包签名                                                           │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 8: Integration Test (beta+/可选)  (15m)                            │
│   - 拉真机/模拟器跑 E2E                                                  │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 9: Publish to Portal       (2m)                                    │
│   - 调用 POST /api/v1/builds                                             │
│   - 上传 artifacts + symbols + reports                                   │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 10: Approval (release 才执行)                                      │
│   - input { submitter: 'release-managers,dev-leads' }                    │
├─────────────────────────────────────────────────────────────────────────┤
│ Stage 11: Notify                  (10s)                                  │
│   - 钉钉/企微/邮件，附 Portal 链接、变更日志、覆盖率                     │
└─────────────────────────────────────────────────────────────────────────┘
```

## 9. 备份与高可用

- **JCasC + Job DSL**：所有配置纳入 Git，Jenkins 节点可随时重建
- **ThinBackup**：每日 02:00 备份 `$JENKINS_HOME` 排除 `workspace/` 与 `builds/`
- **数据库**：Portal 的 PostgreSQL 启用 `pg_basebackup` 每日全备 + WAL 归档
- **制品库**：MinIO 多节点 + 跨机房同步；或本地 NFS + `rsync` 到冷备机
- **灾备演练**：每季度一次「全部重建」演练

## 10. 安全加固清单

- [x] 禁用匿名访问（`Logged-in users can do anything` 取消）
- [x] 使用 LDAP / OAuth 接公司账号体系
- [x] 角色权限按职责拆分（dev/qa/rm/admin）
- [x] Pipeline Sandbox 开启，限制 Groovy 任意执行
- [x] 节点通信使用 JNLP4 over TLS
- [x] Master 节点不跑构建（`# of executors = 0`）
- [x] 凭据全部走 Credentials Plugin
- [x] 定期 `jenkins.war` 升级（每月安全补丁）
- [x] 审计日志接 SIEM