# 安全、权限与审计

## 1. 认证（Authentication）

| 用户类型 | 认证方式 |
|---------|---------|
| 内部员工（Web Portal） | OAuth2 / OIDC 接公司 SSO（Keycloak / Azure AD / 飞书 SSO） |
| Jenkins → Portal | mTLS + 长期 Service Account Token |
| 客户端 SDK → Portal | Bootstrap Token + 设备 HMAC 签名 |
| SDK 集成方（外部公司） | API Key（每客户独立，可吊销） |
| 运维 SSH | 跳板机 + 公司 LDAP + 2FA |

Token 全部存在 Redis，过期自动失效；高敏感操作（promote 到 release、删除）二次 2FA 校验。

## 2. 授权（RBAC）

```
Role
├── Admin                : 全权限（运维）
├── ReleaseManager       : promote/审批 release、回滚、删除
├── DevLead              : 审批 release（联签）
├── Developer            : 浏览所有通道、上传 dev/alpha 包、下载符号表
├── QA                   : 浏览 beta+、确认提测、查日志/Dump
├── ExternalIntegrator   : 仅 release+hotfix 受限下载
└── AuditOnly            : 仅查阅审计日志、不可下载
```

权限粒度：`resource:action`，例如 `package:read`、`package:promote.release`、`log:decrypt`、`dump:download`。

## 3. 密钥与机密

| 机密 | 存储 | 轮换 |
|------|-----|------|
| Master Key | KMS（云）/ HSM / Vault Transit | 每年 |
| Product Key | DB 加密列 + Vault 派生 | 90 天 |
| JWT 签名密钥 | Vault | 30 天 |
| 签名证书（Android/iOS/Win） | Jenkins Credentials + 离线备份 | 按证书有效期 |
| DB / MinIO 凭据 | Vault / env 文件（chmod 600） | 90 天 |

> 严禁将任何密钥写入代码、Jenkinsfile、Dockerfile、配置仓库；统一通过 Vault 或 Kubernetes Secret 注入。

## 4. 传输安全

- 所有对外接口强制 **HTTPS（TLS 1.2+，禁用 TLS 1.0/1.1）**
- 客户端 SDK 强制 **证书钉扎（Cert Pinning）**：钉扎 Portal 根 CA + 备份 CA
- Jenkins ↔ Agent：**JNLP4 over TLS** 或 SSH
- 内网服务间：**mTLS**（用 cfssl 或 cert-manager 签发）
- MinIO 预签名 URL **必须** 设 5~10 分钟过期

## 5. 数据安全

- 上传日志/Dump **全程加密**（客户端到服务端，服务端落盘后仍保持加密态）
- 仅 Web Portal 在线预览/下载明文时即时解密（不在磁盘留明文）
- 个人信息（IP、IMEI、用户名）在客户端 hash 后上传
- DB 中敏感列（device_id_hash、user_id_hash）使用 PG `pgcrypto` 列加密
- 备份文件加密后上传冷存储（`gpg --symmetric --cipher-algo AES256`）

## 6. 审计日志（Audit Log）

记录以下行为，结构化进入独立 audit 表 + 同步 Loki/ELK：

| 行为 | 字段 |
|------|------|
| 登录/登出 | user, ip, ua, success, mfa_used, ts |
| 包下载 | user, product, version, channel, ip, bytes, ts |
| 包 promote | user, from_channel, to_channel, build_id, approver, reason, ts |
| 包删除/归档 | user, build_id, reason, ts |
| 日志解密查看 | user, log_id, action(preview/download), bytes, ip, ts |
| Dump 下载 | user, dump_id, ip, ts |
| 权限变更 | operator, target_user, role_diff, ts |
| 密钥轮换 | operator, key_id, old_version, new_version, ts |
| 配置变更 | operator, config_path, diff, ts |

审计日志 **只增不改不删**（append-only），独立账号读写，分离运维与审计角色。

## 7. 网络安全

- Portal、Jenkins、MinIO 部署在 **DMZ 后**，仅 80/443 通过 WAF 暴露
- 客户端上传走独立子域 `upload.portal.local`，限流（IP/设备维度）
- WAF 规则：拦截 SQLi、SSRF、超大 body（> 200MB 直拒）
- 上传 bucket 与下载 bucket 分离，上传 bucket **仅允许 PUT，禁止 GET 列举**

## 8. 合规与隐私

- 客户端首次启动需 **用户授权日志/Dump 上报**，按 GDPR / 个保法标准
- 提供 **用户主张权利接口**：导出本人相关日志、删除关联记录
- DPIA（数据保护影响评估）模板见 `docs/compliance/dpia-template.md`
- 仅在符合数据本地化要求的区域存储（中国大陆数据不出境）

## 9. 应急响应

- 安全事件应急预案（Playbook）：
  1. 密钥泄露 → 立即吊销 → 全量轮换 → 强制客户端重新 bootstrap
  2. 制品库被篡改 → 比对 SHA256 与签名 → 从异地冷备恢复 → 全员告警
  3. 误删 release → 从 trash / 冷备恢复 → 复盘流程
- 安全责任人轮值，告警接入企微/钉钉 + 短信

## 10. 检查清单（季度）

- [ ] 所有 Jenkins 节点已打最新安全补丁
- [ ] Portal/MinIO 容器镜像无高危 CVE（Trivy 扫描）
- [ ] 密钥已按周期轮换
- [ ] 审计日志完整、未中断
- [ ] 备份可还原（实际演练一次）
- [ ] 离职人员账号已清理（联动 HR）
- [ ] 凭据使用是否有越权（最小权限审查）