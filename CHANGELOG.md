# 变更记录

## 0.1.5 · 2026-12-03

- 按整批审核 R2 增加可恢复的 AI 复核任务：`records` 表 kind=`config-task` 落检查点，每次请求推进一步；支持暂停恢复、取消、幂等键、并发 `version` 条件写、8 次模型调用/15 分钟预算、源记录 `stale` 与目的地 `config_changed`。
- 按 R3 把备忘录保存改为带 `revision` 条件的原子 `UPDATE` 并检查 rowcount，并发保存只允许一个写入者成功，另一个拿到 409。
- 按 R7 把规划循环从 `range(2, MAX_STEPS + 2)` 收到 `range(2, MAX_STEPS + 1)`，工具轨迹最多 5 步，不再出现第 6 步。
- 按 R8 在确认页和任务页显示本次请求目的地主机与模型名；目的地/模型/Key 指纹变化时任务停在 `config_changed`，需重新确认。
- 按 R5 增加反馈分支测试：同一决策器在「有问题」与「无问题」两种 observation 下选择不同动作；另加 5 步上限测试。
- 版本 `0.1.4 → 0.1.5`。

## 0.1.4 · 2026-12-03

- 新增 AI 配置矩阵复核台：受限只读工具（`matrix_context`/`pending_issues`/`issue_context`/`reconcile_basis`）、判断风险下限、引用白名单、领域计数首条解释点、可编辑备忘录与乐观锁 409 回填、Markdown 导出。
- 复核记录复用旧 `records` 表，kind=`config-review`；模型 Key、设置、原始表单和环境示例值不进模型。
- 版本 `0.1.3 → 0.1.4`；开发依赖补 `playwright`；本地 21 条测试、coverage `73.07%`、mypy 20 个源文件 0 问题。
- 边界：真实模型连接与真实用户试用未由开发者 Key 代验；本地桩只证明协议与业务集成。

## 0.1.3 · 2026-12-01

- 设置保存改为 303 到 `/app/settings?saved=1`，页面显示「设置已保存」；去查询串刷新后提示消失，称呼和团队保留。
- `CONFIG_MAP_SETTINGS` 现在真正覆盖设置文件路径；测试与隔离采集不再写默认 `data/settings.json`。
- 开发依赖补 `pytest-cov`、`mypy`；CI 新增 mypy 与 coverage 门槛 70%，JUnit 与 coverage XML 一起上传。
- 本机 18 条测试、coverage `73.60%`、mypy 19 个源文件 0 问题；tag CI 以同提交结果为准。
- UI 证据补 1280 / 768 / 390 设置保存与刷新、390 样例 → 矩阵 → 详情 → 真实 `config-pack.zip` 下载 2,317 bytes → 记录列表回访；23 项检查全 true。
- 边界：真实模型 Key、真实用户试用、真实手机键盘、弱网、Safari/Firefox 仍未覆盖；UI 为 Edge headless 本机实跑，不是 CI 截图。

## 0.1.2 · 2026-12-01

- 领域层从「字段对照」重做为真正的环境键名矩阵：解析 `key,required,aliases,owner`、`[env]` 块、`KEY=value` / `KEY`、废弃键；只保留键名，环境值解析后立即丢弃。
- 新增缺必填、废弃、旧名、重复、未登记、重复 schema、别名冲突、非法键名/环境名/格式的检测；矩阵、环境概览、处理清单和 `matrix.csv` / `issues.csv` / `actions.md` / `manifest.json` / `SHA256SUMS.txt` / `config-pack.zip` 同源生成。
- 新增 `Workspace` 草稿模型和 Alembic `0002_workspace.py`；工作台保存草稿带 revision，旧页面提交返回真实 409，不覆盖已保存内容。
- 新增 `/health`、404 页面、六类下载路由和固定时间戳的 `config-pack.zip`；记录页可打开产物，旧 `.csv` / `.md` 链接仍兼容。
- 工作台改为双栏输入；结果页增加环境概览、18 行键名矩阵和 7 项处理清单；手机 390 / 360 无页面级横向溢出。
- 新增 `examples/env-sample` 真实样例：3 环境、6 键、2 个环境缺必填、7 项待处理；样例包 SHA-256 `62e76cf5b813bd0eb3181efd69667777727387ec8101b9094e4c510840f69585`。
- 设置页和 AI 助手页改回工作台同一套视觉；默认单位改为「默认负责团队」（`platform`）。
- 测试从 3 个扩到 17 个：覆盖真实样例计数、环境值不落库、幂等 ZIP、非法 schema、六类下载、409、404、未配置助手。
- 边界：真实模型连接与真实用户试用仍需你用自己的 Key/真实任务验证；不以开发者 Key 代验；本机 Windows 未构建 Docker。

## 0.1.1 · 2026-11-29

- 新增独立模型设置页 `/app/settings/ai`：OpenAI 兼容 Base URL、模型名、Key；Key 以 Fernet 密文本机保存，页面只显示末四位。
- 保存配置不请求模型；测试连接才发一次最小请求，失败码进页面。
- AI 助手改为真实模型适配器：只提出字段候选，每条标“待确认”；无模型/超时/JSON 错误保留原文，不再用本地规则假装 AI。
- 工作台顶部显示最近处理摘要，并加入“让 AI 帮我填”入口。
- CI 使用 `set -o pipefail`，pytest 失败码不被 `tee` 吞掉；同提交 JUnit 写入 job summary 和公开日志。
- 边界：真实模型连接与真实用户试用仍需你用自己的 Key/真实任务验证；不以开发者 Key 代验。

## 0.1.0 · 2026-11-28

- 首个可运行版本：配置矩阵主流程、Web 工作台、CLI、SQLite 持久化与导出。
- 样例：2 个环境缺必填。
