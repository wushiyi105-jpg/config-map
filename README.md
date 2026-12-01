# Config Map

**配置矩阵。只处理键名，不读示例值；按必填、可选和废弃标出各环境差异，导出时也不带敏感值。**

Config Map 只解决一个明确时刻：新环境起不来，是缺了哪个键。输入是用户手里的键名规则和环境键名，输出是一份能带走、能复核的处理清单。

当前版本：`0.1.3`。

## 真实样例

内置样例有三个环境、六个键，实际结果是 **2 个环境缺必填、7 项待处理**：

- `dev`：缺 `REGION`。
- `staging`：`DB_URL` 是旧名、`MAIL_HOST` 是旧名、`OLD_KEY` 已废弃且重复定义。
- `prod`：缺 `REGION`，另有未登记键 `UNKNOWN_FLAG`。

样例文件和结果不是效果图，落地页、工作台详情和导出使用同一次 `run()` 返回值：

- `schema.csv` 199 B
- `envs.txt` 192 B（只有键名）
- `matrix.csv` 853 B
- `issues.csv` 878 B
- `actions.md` 861 B
- `manifest.json` 615 B
- `SHA256SUMS.txt` 311 B
- `config-pack.zip` 2,317 B

样例包 SHA-256：`62e76cf5b813bd0eb3181efd69667777727387ec8101b9094e4c510840f69585`。真实文件在 [`examples/env-sample`](examples/env-sample)。

## 跑起来

```powershell
uv sync --locked
uv run python -m config_map demo
uv run python -m config_map seed
uv run python -m config_map web --port 8000
```

打开 `http://127.0.0.1:8000`。数据库默认 `data/config-map.db`，可用 `CONFIG_MAP_DB` 覆盖；设置默认 `data/settings.json`，可用 `CONFIG_MAP_SETTINGS` 覆盖。

## 主流程

1. 粘贴键名规则：`key,required,aliases,owner`；`required` 只能是 yes/no。
2. 粘贴环境键名：`[dev]` 标题下写 `KEY=值` 或一行一个 `KEY`；也支持 `dev:KEY1;KEY2` 的兼容写法。
3. 填已废弃键，用逗号分隔。
4. 生成矩阵：缺必填、旧名、废弃、重复、未登记逐项落到处理清单。
5. 打开记录页下载 CSV / Markdown / manifest / ZIP；也可先保存草稿，稍后继续。

环境值只用于判断键是否存在，解析后立即丢弃；数据库里的输入只保留键名。这是本产品最重要的隐私边界。

## 页面

| 页面 | 路径 | 用途 |
| --- | --- | --- |
| 落地页 | `/` | 用途、真实结果、开始入口 |
| 工作台 | `/app` | 规则、环境键名、样例、草稿 revision、最近处理 |
| 记录列表 | `/app/records` | 历史结果 |
| 结果详情 | `/app/records/{id}` | 指标、环境概览、键名矩阵、待处理、输入回访 |
| 六类下载 | `/app/records/{id}/download/{name}` | matrix.csv、issues.csv、actions.md、manifest.json、SHA256SUMS.txt、config-pack.zip |
| 旧导出 | `/app/records/{id}.csv`、`.md` | 兼容旧链接 |
| AI 助手 | `/app/assistant` | 文本 → 字段草稿，用户确认 |
| 个人主页 | `/app/me` | 本机身份与偏好 |
| 设置 | `/app/settings` | 显示名、默认单位、模型配置 |
| 帮助 | `/help` | 输入格式、隐私边界、失败恢复 |
| 健康检查 | `/health` | 版本、记录数 |

## 业务规则

- 键名和别名必须匹配 `[A-Za-z_][A-Za-z0-9_]*`；环境名只允许字母、数字、下划线和短横线。
- 同一环境重复定义同一个键：标为「重复」，是阻塞项。
- 同一 schema 重复键、别名冲突、`required` 不是 yes/no：直接 400，不产生半份结果。
- 必填键缺失：标为「缺必填」，是阻塞项；可选键缺失只标「未设置」。
- 使用别名：标为「旧名」，建议改成 canonical key。
- 出现在废弃列表：标为「废弃」，建议删除或替换。
- 不在 schema 也不在废弃列表：标为「未登记」，要求确认或删除。
- 草稿保存带 revision；旧页面提交返回 409，不覆盖已保存内容。
- 导出清单和页面矩阵来自同一份结果；ZIP 固定时间戳，同一平台同内容同字节。

## AI 边界

助手通过 OpenAI 兼容的 `/chat/completions` 提取字段候选，每条标「待确认」；保存仍走原表单校验。未配置、鉴权失败、限流、超时或 JSON 不合法时保留原文，用户可手填继续；不再用本地规则假装 AI。模型设置页 `/app/settings/ai` 支持保存、替换、删除 Key 和主动测试连接；Key 以 Fernet 密文本机保存，页面只显示末四位。真实模型连接待用户用自己的 Key 验证，CI 不调用第三方模型。

## 工程

FastAPI + Jinja + SQLite + SQLAlchemy + Alembic + Pydantic + Typer，Python ≥3.10。分层为 `domain/`、`app/`、`ports/`、`adapters/`、`iface/`；Web 与 CLI 共用 `app/service.execute`。

```powershell
uv run ruff check .
uv run mypy config_map
uv run pytest -q --cov=config_map --cov-report=term-missing --cov-report=xml:assets/evidence/config-map-v0.1.3-coverage.xml --cov-fail-under=70
uv run alembic upgrade head
```

本版 18 条测试、coverage `73.60%`、mypy 19 个源文件 0 问题；CI 将 mypy、coverage 与 JUnit 一起跑。

## 已知边界

- 本地单机版，无多用户登录；身份与偏好存 `data/settings.json`。
- 没有做真实用户试用；真实模型 Key、弱网、Safari/Firefox、旧安卓真机未验证。
- 本机 Windows 未构建 Docker；GHCR 容器只在 tag CI 构建。
- 只处理键名，不解析或保存环境值；不判断值的格式、权限或服务端实际生效状态。

## 许可

MIT。

## 界面证据

以下为本机实跑、Playwright + Edge 158 headless 截图的真实页面，不是效果图：

![工作台 390](assets/shots/config-map-v0.1.3-workbench-390.png)

![结果 390](assets/shots/config-map-v0.1.3-result-390.png)

![结果 1280](assets/shots/config-map-v0.1.3-result-1280.png)

![设置 768 保存后](assets/shots/config-map-v0.1.3-settings-768-saved.png)

![设置 390 保存后](assets/shots/config-map-v0.1.3-settings-390-saved.png)

![记录 390](assets/shots/config-map-v0.1.3-records-390.png)

- v0.1.3：设置桌面 1280、平板 768、手机 390 均真实 POST 303 + `?saved=1`，去查询串刷新后提示消失、称呼/团队保留；390 完成样例填入 → 生成矩阵 → 打开记录 → 真实点击 `config-pack.zip` 下载 2,317 bytes（SHA-256 `62e76cf5…`）→ 记录列表回访同一 `record_id`。
- v0.1.3 的 11 张截图在 `assets/shots/config-map-v0.1.3-*.png`，逐项说明与证据 JSON 见 `docs/UI-EVIDENCE.md`；本版命令与 CI 记录见 `docs/V0.1.3-VERIFICATION.md`；v0.1.2 的 13 张历史截图保留。
- 390 / 768 / 1280 页面级 `scrollWidth == clientWidth`；宽表在 `.mini-table` 内横滑。
- v0.1.2 的历史截图仍是旧页脚；不要把它们当作 v0.1.3 的同提交证据。

## 作者

John Abuhl · 邮箱 JohnAbuhl@outlook.com
