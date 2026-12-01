# Config Map v0.1.2 发布说明

状态：**已发布（2026-12-01）**。Release：https://github.com/wushiyi105-jpg/config-map/releases/tag/v0.1.2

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
- 测试 17 个全绿，ruff 全绿。
- 本地 13 张 Playwright 截图；390 / 360 页面级 `scrollWidth` 等于视口宽。

## 发布信息

- annotated tag object：`eb6d163cab6c104c5de0c4352efdecca6cb02e58`
- target：`fcce2051f0be38b48bc74340ca7f81a7a8402b66`
- tag test CI：run `46570433772` / job `142379939082`，success，JUnit 17/17，artifact `15449662341`
- GHCR release：run `46570434147` / job `142379940932`，success
- 镜像：`ghcr.io/wushiyi105-jpg/config-map:v0.1.2`，digest `sha256:424686be354b5f06ac893f1663f8d78929e785594ab5c9d8c3b351d13f4ee0b2`
- 本机 Windows 无 Docker，未在本机拉取镜像；容器由 tag CI 构建。

## 仍未验证

- 真实用户试用 0；真实模型 Key 未接入验证。
- 弱网、真实手机键盘、Safari / Firefox、旧安卓未真机实测。
- 容器只在 CI 构建，未在本机二次启动验证。
