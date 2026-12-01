# 配置处理清单

## dev

- [high] `REGION`：dev 缺必填 REGION；在 dev 增加 REGION

## staging

- [medium] `DB_URL`：staging 使用旧名 DB_URL，应改为 DATABASE_URL；把 DB_URL 替换为 DATABASE_URL，并更新部署配置
- [medium] `MAIL_HOST`：staging 使用旧名 MAIL_HOST，应改为 SMTP_HOST；把 MAIL_HOST 替换为 SMTP_HOST，并更新部署配置
- [high] `OLD_KEY`：staging 含废弃键 OLD_KEY（第 14、15 行）；删除 OLD_KEY，或按新键名替换后重新运行
- [high] `OLD_KEY`：staging 重复定义 OLD_KEY（第 14、15 行）；只保留一个 OLD_KEY，删除其余重复行

## prod

- [medium] `UNKNOWN_FLAG`：prod 含未登记键 UNKNOWN_FLAG（第 22 行）；确认 UNKNOWN_FLAG 是否应登记到键名规则；不再使用则删除
- [high] `REGION`：prod 缺必填 REGION；在 prod 增加 REGION
