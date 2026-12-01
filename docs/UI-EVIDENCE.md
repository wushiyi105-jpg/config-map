# UI 证据

以下 13 张截图由 Playwright 驱动 Chromium（headless）在本机 `python -m config_map web --port 8123` 实跑后截取。截图来自当前工作副本，不是效果图，也不是 v0.1.1 旧图。

| 文件 | 视口 / 图片尺寸 | 页面 | 说明 |
| --- | --- | --- | --- |
| `assets/shots/config-map-landing-1440.png` | 1440×1000 | 落地页 `/` | 真实样例的 3 环境 / 6 键 / 2 缺必填 / 7 项问题 |
| `assets/shots/config-map-workbench-1280.png` | 1280×1402（full page） | 工作台 `/app` | 填入样例后的双栏输入、revision 0、最近处理空态 |
| `assets/shots/config-map-result-1440.png` | 1440×2246（full page） | 结果详情 | 指标、环境概览、18 行键名矩阵、7 项待处理、六类下载 |
| `assets/shots/config-map-result-390.png` | 390×2834（full page） | 结果详情 | 390px 单列；表格在容器内横滑；状态文字不依赖颜色 |
| `assets/shots/config-map-workbench-390.png` | 390×844 | 工作台首屏 | 390px，页面级 `scrollWidth == 390` |
| `assets/shots/config-map-workbench-360.png` | 360×800 | 工作台首屏 | 360px，页面级 `scrollWidth == 360` |
| `assets/shots/config-map-landing-390.png` | 390×1535（full page） | 落地页 | 手机单列，无页面级横向溢出 |
| `assets/shots/config-map-settings-1440.png` | 1440×1000 | 设置 `/app/settings` | 本机资料、模型连接入口 |
| `assets/shots/config-map-settings-ai-1440.png` | 1440×1405（full page） | 模型设置 `/app/settings/ai` | 未配置状态、Base URL / 模型名 / Key 表单 |
| `assets/shots/config-map-assistant-1440.png` | 1440×1219（full page） | AI 助手 `/app/assistant` | 未配置模型时明确提示，不伪造候选 |
| `assets/shots/config-map-records-1440.png` | 1440×1000 | 记录列表 `/app/records` | 一条真实样例记录 |
| `assets/shots/config-map-409.png` | 1440×1000 | 409 冲突页 | 先用 revision 1 保存草稿，再用 revision 0 提交，服务端返回真实 409 |
| `assets/shots/config-map-404.png` | 1440×1000 | 404 页 | 访问不存在的记录 ID，返回真实 404 |

## 已核对的交互

- 工作台「填入样例」→「生成矩阵」：落结果页，真实结果 `2 个环境缺必填，7 项待处理。`，status `blocked`。
- 结果详情六类下载：`matrix.csv`、`issues.csv`、`actions.md`、`manifest.json`、`SHA256SUMS.txt`、`config-pack.zip` 均返回 200；`tests/test_web.py` 覆盖。
- 409：第一次保存草稿 revision 0→1；第二次仍用 base_revision 0 提交，返回 409 页面，文案明确「没有覆盖任何已保存内容」。
- 404：不存在的记录 ID 返回 404 页面，不抛堆栈。
- 390 / 360 视口：`document.documentElement.scrollWidth` 分别等于 390 / 360；宽表在 `.mini-table` 内横滑，不造成页面级横向溢出。
- 截图中的样例包 SHA-256：`62e76cf5b813bd0eb3181efd69667777727387ec8101b9094e4c510840f69585`，与 `examples/env-sample/config-pack.zip` 一致。

## 当前证据边界

- 截图是当前工作副本的本地实跑，不是 GitHub Actions 的产物；CI 只跑 pytest 与 CLI smoke，不重生成截图。
- 未做真实用户试用、真实手机键盘、弱网、Safari/Firefox、旧安卓兼容测试。
- AI 助手只验证未配置/超时保留原文的边界，没有用真实第三方 Key 做成功连接验收。
- 本机 Windows 未构建 Docker；容器只在 tag CI 构建。
- v0.1.1 的旧截图已从 `assets/shots/` 移除，避免被误当作 v0.1.2 证据。
