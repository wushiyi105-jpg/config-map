# 页面与工作台

## 站点地图

| 页面名 | 路径 | 角色 | 主要内容 | 主操作 | 状态 | 手机方案 | 前后页 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 落地页 | `/` | 访客 | 用途、真实样例、指标 | 开始使用 | 正常 | 单列 | 工作台 |
| 工作台 | `/app` | 本机用户 | 键名规则、环境键名、废弃键、样例、最近记录 | 生成矩阵 | 首用 / 空 / 错误 / 已保存草稿 | 单列，双栏输入变单列 | 结果 |
| 结果详情 | `/app/records/{id}` | 本机用户 | 指标、环境概览、键名矩阵、待处理、输入回看 | 下载六类产物 | 正常 / blocked / partial | 表在容器内横滑，按钮全宽 | 列表 |
| 记录列表 | `/app/records` | 本机用户 | 时间、摘要、状态 | 打开一条 | 空 | 单列 | 详情 |
| AI 助手 | `/app/assistant` | 本机用户 | 模型状态、原文、候选字段 | 回填工作台 | 未配置 / 待确认 / 模型失败 | 单列 | 工作台 |
| 个人主页 | `/app/me` | 本机用户 | 身份、默认负责团队、模型入口 | 去设置 | 正常 | 单列 | 设置 |
| 设置 | `/app/settings` | 本机用户 | 显示名、默认负责团队、模型入口 | 保存 | 已保存 / 刷新后提示消失 | 单列 | 个人主页 |
| 模型设置 | `/app/settings/ai` | 本机用户 | Base URL、模型名、Key 掩码、测试连接 | 保存 / 测试 / 删除 | 未配置 / 已保存 / 已验证 / 失败 | 单列 | AI 助手 |
| 帮助 | `/help` | 访客 | 数据位置、输入格式、409 / 404 恢复 | 返回工作台 | 正常 | 单列 | 工作台 |
| 健康检查 | `/health` | 运维 | 版本、记录数 | 无 | 正常 | JSON | 无 |

## 默认工作台

- 默认页：`/app`。回访先看最近 8 条；首用看空态和「填入样例」。
- 主区域：双栏输入「键名规则」和「环境键名」，下方是废弃键与生成按钮；最近处理在侧栏。
- 主按钮：「生成矩阵」，桌面与手机均为 48px 高；「保存草稿」写 revision。
- 首屏真实内容：输入字段、样例回填、revision、最近摘要与时间。
- 业务排序：记录按创建时间倒序；待处理按严重级别 high → medium 排列。
- 首用：空输入 + 样例 + 字段格式提示。
- 回访：最近摘要可直达详情；已保存草稿会带回工作台。
- 异常：缺列、重复 schema、别名冲突、非法 required 在表单上方给出具体项；缺必填、废弃、旧名、重复、未登记进入结果页待处理。
- 手机：单列；双栏输入折叠；矩阵表在 `.mini-table` 内横滑；状态不只靠颜色，始终带文字。

## 视觉

- 底色 `#e8ecef`，纸面 `#f9fcfd`，正文 `#202b31`。
- 主强调 `#245f73`，次强调 `#a7653a`；圆角 `4px`。
- 标题衬线、正文无衬线；遮住 Logo 后，主区域仍是「配置矩阵」而不是通用表单。

## v0.1.2 路由补充

- `/app/draft`：保存草稿，带 `base_revision`；旧 revision 返回 409 页面。
- `/app/records/{id}/download/{name}`：六类下载，`name` 限 `matrix.csv`、`issues.csv`、`actions.md`、`manifest.json`、`SHA256SUMS.txt`、`config-pack.zip`。
- `/app/records/{id}.csv`、`.md`：兼容旧链接，内部映射到同一份产物。
- `/health`：返回 `{"status":"ok","version":"0.1.4","records":N}`。
- `/app/nope`、`/app/records/nope`：404 模板，不抛堆栈。

## v0.1.3 设置补充

- `POST /app/settings`：保存显示名和默认负责团队，303 到 `/app/settings?saved=1`。
- `GET /app/settings?saved=1`：显示「设置已保存」；去掉查询串刷新后提示消失，值从 `data/settings.json` 读回。
- `CONFIG_MAP_SETTINGS`：覆盖设置文件路径，便于测试和隔离采集。
- `/health` 返回版本 `0.1.4`。

## v0.1.4 AI 复核台

- `GET /app/records/{id}/review`：复核确认页，列出本次发送范围与四阶段说明。
- `POST /app/records/{id}/review/run`：发起复核，生成复核记录并 303 到 `/app/reviews/{review_id}`。
- `GET /app/reviews/{review_id}`：判断、解释、工具轨迹与可编辑备忘录。
- `POST /app/reviews/{review_id}/review/save`：备忘录保存，`expected_revision` 乐观锁；冲突返回 409 并回填当前 revision 与本次输入。
- `GET /app/reviews/{review_id}/review.md`：导出复核备忘录 Markdown。
