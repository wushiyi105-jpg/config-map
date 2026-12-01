"""产品配置：文案、字段、样例和主题只在这里改。"""

from typing import Any

PRODUCT: dict[str, Any] = {
  "name": "Config Map",
  "scope": "local",
  "slug": "config-map",
  "pkg": "config_map",
  "cn": "配置矩阵",
  "kicker": "环境键名缺项与废弃项",
  "headline": "新环境起不来，是缺了哪个键。",
  "deck": "只处理键名，不读示例值；按必填、可选和废弃标出各环境差异，导出时也不带敏感值。",
  "action": "生成矩阵",
  "steps": [
    "粘贴键名规则",
    "对齐环境键名",
    "导出处理清单"
  ],
  "fields": [
    {
      "name": "schema",
      "label": "键名规则（CSV：key, required, aliases, owner）",
      "rows": 12,
      "placeholder": "key,required,aliases,owner\nDATABASE_URL,yes,DB_URL,platform"
    },
    {
      "name": "envs",
      "label": "环境键名（[环境] + KEY=值 或 KEY）",
      "rows": 12,
      "placeholder": "[dev]\nDATABASE_URL=postgresql://demo/app\nSECRET_KEY=demo-secret"
    },
    {
      "name": "deprecated",
      "label": "已废弃键（逗号分隔）",
      "rows": 1,
      "placeholder": "OLD_KEY, LEGACY_TOKEN"
    }
  ],
  "sample": {
    "schema": "key,required,aliases,owner\nDATABASE_URL,yes,DB_URL,platform\nSECRET_KEY,yes,,platform\nSMTP_HOST,no,MAIL_HOST,notify\nSMTP_PORT,no,MAIL_PORT,notify\nREGION,yes,REGION_CODE,platform\nFEATURE_X,no,,product",
    "envs": "[dev]\nDATABASE_URL=postgresql://demo/app\nSECRET_KEY=demo-secret\nSMTP_HOST=smtp.dev.example.com\nSMTP_PORT=587\nFEATURE_X=1\n\n[staging]\nDATABASE_URL=postgresql://demo/staging\nDB_URL=postgresql://legacy/staging\nSECRET_KEY=demo-secret\nMAIL_HOST=smtp.staging.example.com\nREGION=cn-east\nOLD_KEY=legacy\nOLD_KEY=duplicate\n\n[prod]\nDATABASE_URL=postgresql://demo/prod\nSECRET_KEY=demo-secret\nSMTP_HOST=smtp.prod.example.com\nSMTP_PORT=465\nUNKNOWN_FLAG=1",
    "deprecated": "OLD_KEY,LEGACY_TOKEN"
  },
  "theme": {
    "bg": "#e8ecef",
    "surface": "#f9fcfd",
    "ink": "#202b31",
    "muted": "#65737a",
    "line": "#cfd9de",
    "accent": "#245f73",
    "accent2": "#a7653a",
    "radius": "4px",
    "font": "system-ui, sans-serif",
    "serif": "Georgia, serif"
  },
  "layout": "matrix"
}
