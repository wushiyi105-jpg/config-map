# UI 证据

以下 11 张截图由 Playwright 1.65 驱动 Microsoft Edge 158（headless）在本机 `127.0.0.1:8144` 实跑后截取。截图来自 v0.1.3 工作副本，不是效果图；v0.1.2 的 13 张历史截图保留在 `assets/shots/`，不作为本版同提交证据。

## 设置：1280 / 768 / 390

| 文件 | 视口 / 图片尺寸 | 页面 | 说明 |
| --- | --- | --- | --- |
| `assets/shots/config-map-v0.1.3-settings-1280-initial.png` | 1280×996 | 设置 `/app/settings` | 默认「本机用户 / platform」，无保存提示 |
| `assets/shots/config-map-v0.1.3-settings-1280-saved.png` | 1280×1055 | 设置保存后 | 真实 POST 303 到 `?saved=1`，显示「设置已保存」 |
| `assets/shots/config-map-v0.1.3-settings-1280-refreshed.png` | 1280×996 | 去查询串刷新 | 提示消失，罗师傅 / 间保留 |
| `assets/shots/config-map-v0.1.3-settings-768-saved.png` | 768×1092 | 平板保存后 | 768 宽度单列，提示与值可见 |
| `assets/shots/config-map-v0.1.3-settings-768-refreshed.png` | 768×1033 | 平板刷新 | 提示消失，值保留，无横向溢出 |
| `assets/shots/config-map-v0.1.3-settings-390-saved.png` | 390×1114 | 手机保存后 | 390 宽度提示可见 |
| `assets/shots/config-map-v0.1.3-settings-390-refreshed.png` | 390×1055 | 手机刷新 | 提示消失，值保留，390/390 |

## 手机矩阵：核对 → 导出 → 回访

| 文件 | 视口 / 图片尺寸 | 页面 | 说明 |
| --- | --- | --- | --- |
| `assets/shots/config-map-v0.1.3-workbench-390.png` | 390×2184 | 工作台 | 填入真实样例后的 390 单列输入 |
| `assets/shots/config-map-v0.1.3-result-390.png` | 390×2834 | 结果详情 | `record_id=a0e4394ff823`，2 个环境缺必填、7 项待处理；表在容器内横滑 |
| `assets/shots/config-map-v0.1.3-records-390.png` | 390×844 | 记录列表 | 一条真实记录，可回访 |
| `assets/shots/config-map-v0.1.3-result-1280.png` | 1280×2246 | 结果详情 | 同记录桌面重开，页面无横向溢出 |

## 已核对的交互

- 设置：1280 / 768 / 390 三个宽度都真实提交 `POST /app/settings`，返回 303 到 `?saved=1`；保存后显示「设置已保存」，去查询串刷新后提示消失，罗师傅 / 间保留。
- 手机 390：`填入样例` → `生成矩阵` → 进入 `/app/records/a0e4394ff823`，页面摘要为 `2 个环境缺必填，7 项待处理。`。
- 手机真实点击 `config-pack.zip` 下载成功：2,317 bytes，SHA-256 `62e76cf5b813bd0eb3181efd69667777727387ec8101b9094e4c510840f69585`，与 `examples/env-sample/config-pack.zip` 一致。
- 手机记录列表可见同一摘要，点击后回到同一 `record_id`；桌面 1280 也重开同一条记录。
- 390 / 768 / 1280 页面级 `scrollWidth == clientWidth`；宽表只在 `.mini-table` 内横滑，不造成页面级横向溢出。
- 23 项检查全部为 `true`，原始记录见 `assets/evidence/config-map-v0.1.3-ui-evidence.json`（4,299 bytes，SHA-256 `989a4136…`）。
- 代码提交：`dcd2648e955e13dc4ad2ae75da751a14b5e21672`。

## 当前证据边界

- 截图是本机 Edge 158 headless 实跑，不是 GitHub Actions 产物；CI 只跑 pytest、coverage、mypy 与迁移，不重生成截图。
- 未做真实用户试用、真实手机键盘、弱网、Safari/Firefox、旧安卓兼容测试。
- AI 助手只验证未配置/超时保留原文的边界，没有用真实第三方 Key 做成功连接验收。
- 本机 Windows 未构建 Docker；容器只在 tag CI 构建。

## 真实路由截图（D5）

- 截图不是离线模板渲染：同提交启动 uvicorn，SQLite 中创建真实暂停任务，Playwright 访问 `/app/review-tasks/{task_id}`。
- 宽度：1280 / 768 / 390 / 360；证据 JSON 同时记录取消 POST、恢复 POST 与完成态页面检查。
