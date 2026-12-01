# Config Map v0.1.2 发布说明

状态：**本地自检通过；master CI `46570146368` 绿（17/17）；准备打 tag。**

## 这版是什么

Config Map 是本机运行的环境键名矩阵：粘贴 `key,required,aliases,owner` 规则和每个环境的键名，系统只比较键，不保存值；输出缺必填、废弃、旧名、重复、未登记，以及可带走的处理清单。

## 真实结果

- 3 个环境、6 个键。
- 2 个环境缺必填：`dev`、`prod` 均缺 `REGION`。
- 7 项待处理：2 个缺必填、2 个旧名（`DB_URL`、`MAIL_HOST`）、1 个废弃键（`OLD_KEY`）、1 个重复（`OLD_KEY`）、1 个未登记（`UNKNOWN_FLAG`）。
- `examples/env-sample` 八件套已生成；`config-pack.zip` SHA-256 `62e76cf5b813bd0eb3181efd69667777727387ec8101b9094e4c510840f69585`。

## 新增与修复

- 领域层重做为真正的环境键名矩阵，只保留键名；环境值解析后丢弃。
- 新增草稿 `Workspace`、revision 冲突 409、`/health`、404 页面、六类下载和确定性 ZIP。
- 修复设置页 / AI 助手页沿用旧模板类名导致的版面问题。
- 测试 17 个全绿，ruff 全绿；master CI `46570146368` / job `142378992984`，JUnit 17/17，artifact `15450276141`。
- 本地 13 张 Playwright 截图；390 / 360 页面级 `scrollWidth` 等于视口宽。

## 仍未验证

- 真实用户试用 0；真实模型 Key 未接入验证。
- 弱网、真实手机键盘、Safari / Firefox、旧安卓未真机实测。
- 本机 Windows 未构建 Docker；GHCR 只在 tag CI 构建后验证。

## 发布后回填

- tag、target、tag CI / release workflow、GHCR digest、Release 资产和 SHA-256 在发布完成后补到本文件。
