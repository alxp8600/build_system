# 保留策略（Retention Policy）

> 控制磁盘占用、合规存档、自动归档/删除规则。

## 1. 全局原则

- **release / hotfix 通道永不自动删除**，仅可人工归档至冷存储
- 其他通道按 **时间 + 数量** 双约束：达到任一条件即触发清理
- 删除两阶段：**移入 trash/** → N 天后真删，期间可恢复
- 清理任务每天 03:00 由 Portal 后台 cron 触发，运行结果写审计日志

## 2. 包（Packages）保留策略

| 通道 | 保留时长 | 保留数量上限 | 备份策略 |
|------|----------|-------------|---------|
| dev | 7 天 | 每分支最近 20 个 | 不备份 |
| alpha | 30 天 | 100 个 | 不备份 |
| beta | 180 天 | 200 个 | 周备 |
| rc | 365 天 | 全部 | 日备 |
| release | 永久 | 全部 | 日备 + 异地冷备 |
| hotfix | 365 天 | 全部 | 日备 |

> 「已被 promote 到下游通道」的 build 不会被清理，无论上游通道策略如何。

## 3. 符号表（Symbols）保留策略

**符号表必须比对应包保留更久**，因为线上崩溃可能在很久之后才被分析：

| 关联包通道 | 符号表保留 |
|-----------|----------|
| dev | 30 天 |
| alpha / beta | 1 年 |
| rc / release / hotfix | 永久 |

## 4. 日志（Logs）保留策略

| 类型 | 保留时长 | 说明 |
|------|---------|------|
| 普通业务日志 | 30 天 | 自动归档至冷存储 90 天后删除 |
| 标记 `crash` / `bug-XXXX` 的日志 | 1 年 | 与缺陷追踪挂钩 |
| QA / 客户主动反馈 | 180 天 | |
| 监管/合规留存 | 按法规 | 走单独 bucket |

清理脚本逻辑：

```sql
-- 找出过期日志（未关联缺陷、未打标签）
SELECT id, stored_path FROM logs
WHERE created_at < NOW() - INTERVAL '30 days'
  AND NOT EXISTS (SELECT 1 FROM log_tags WHERE log_id = logs.id AND tag LIKE 'bug-%')
  AND retained_until IS NULL
  AND status = 'active';
```

## 5. Dump 保留策略

| 类型 | 保留时长 |
|------|---------|
| 未符号化（处理失败/无符号表） | 90 天后归档冷存 |
| 已符号化但未归类问题 | 180 天 |
| 已关联缺陷 / 频繁出现 | 1 年 |
| Top crash / 高优先级 | 永久 |

Dump 聚类后，**保留每类前 50 个样本**用于深度分析，其余仅保留指纹（hash + 计数）。

## 6. 存储分层（Hot / Warm / Cold）

```
┌──────────────────┐    7 天     ┌──────────────────┐   30 天    ┌──────────────────┐
│  HOT (SSD/NVMe)  │ ──────────▶ │  WARM (SATA HDD) │ ─────────▶ │  COLD (Glacier)  │
│  最近上传 + 高频 │             │  常规查询        │            │  归档 / 审计     │
└──────────────────┘             └──────────────────┘            └──────────────────┘
```

- MinIO 通过 **Bucket Lifecycle Policy** 配置自动迁移
- 本地 NFS 方案：用 `mc ilm` 或自写 `mover.py` 按 `atime` 移动到不同 mount point

## 7. 配置示例（Portal）

`server/config/retention.yaml`：

```yaml
defaults:
  trash_keep_days: 14            # 进 trash 后 14 天真删
  dry_run: false                 # 改 true 仅打印不操作

packages:
  dev:        { keep_days: 7,    keep_count_per_branch: 20 }
  alpha:      { keep_days: 30,   keep_count: 100 }
  beta:       { keep_days: 180,  keep_count: 200 }
  rc:         { keep_days: 365,  keep_count: -1 }
  release:    { keep_days: -1,   keep_count: -1 }    # -1 = 永久
  hotfix:     { keep_days: 365,  keep_count: -1 }

symbols:
  follow_package_channel: true
  extra_days:
    dev: 23                       # 30 - 7
    alpha: 335
    beta: 185
    rc: -1
    release: -1
    hotfix: -1

logs:
  default_keep_days: 30
  tagged_keep_days:
    "bug-*":   365
    "crash":   365
    "feedback": 180
  archive_to_cold_after_days: 30

dumps:
  unsymbolicated_keep_days: 90
  unclassified_keep_days: 180
  linked_to_issue_keep_days: 365
  top_crash_keep_forever: true
  cluster_sample_keep: 50

storage_tiering:
  hot_to_warm_days: 7
  warm_to_cold_days: 30
```

## 8. 清理任务实现要点

- **幂等**：每条记录处理前先 `SELECT FOR UPDATE`，处理后写 `cleanup_log`
- **限速**：每批 1000 个文件，每批之间 `sleep 5s`，避免压垮存储
- **可观测**：Prometheus 指标 `retention_files_deleted_total{channel=...}`、`retention_bytes_freed`
- **告警**：磁盘 > 80% 时提前告警；清理失败超阈值告警
- **恢复**：trash 目录提供 Web Portal 入口，授权用户可"取消删除"