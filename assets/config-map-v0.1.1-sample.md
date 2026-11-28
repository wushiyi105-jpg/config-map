# 环境配置矩阵

2 个环境缺必填，5 项待处理。

- **环境**：3
- **键**：5
- **问题**：5

## 键名矩阵
| 键 | 环境 | 状态 | 要求 |
| --- | --- | --- | --- |
| DATABASE_URL | dev | 有 | 必备 |
| SECRET_KEY | dev | 有 | 必备 |
| SMTP_HOST | dev | 可选 | 可选 |
| PORT | dev | 有 | 可选 |
| FEATURE_X | dev | 可选 | 可选 |
| DATABASE_URL | staging | 有 | 必备 |
| SECRET_KEY | staging | 缺 | 必备 |
| SMTP_HOST | staging | 有 | 可选 |
| PORT | staging | 可选 | 可选 |
| FEATURE_X | staging | 可选 | 可选 |
| DATABASE_URL | test | 缺 | 必备 |
| SECRET_KEY | test | 缺 | 必备 |
| SMTP_HOST | test | 可选 | 可选 |
| PORT | test | 有 | 可选 |
| FEATURE_X | test | 可选 | 可选 |

## 待处理
- staging 缺 SECRET_KEY
- staging 使用旧名 DB_URL，应改为 DATABASE_URL
- staging 含废弃键 OLD_KEY
- test 缺 DATABASE_URL
- test 缺 SECRET_KEY
