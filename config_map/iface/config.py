"""产品配置：文案、字段、样例和主题只在这里改。"""

PRODUCT = {
  "name": "Config Map",
  "scope": "local",
  "slug": "config-map",
  "pkg": "config_map",
  "cn": "配置矩阵",
  "kicker": "环境键名缺项与废弃项",
  "headline": "新环境起不来，是缺了哪个键。",
  "deck": "只处理键名，不读示例值；按必填、可选和废弃标出各环境差异，导出时也不带敏感值。",
  "action": "核对环境配置",
  "steps": [
    "导入键名清单",
    "对齐环境差异",
    "导出待办清单"
  ],
  "fields": [
    {
      "name": "schema",
      "label": "键名规则（key,required,aliases）",
      "rows": 8
    },
    {
      "name": "envs",
      "label": "环境键名（env:key;key）",
      "rows": 5
    },
    {
      "name": "deprecated",
      "label": "已废弃键（逗号分隔）",
      "rows": 1
    }
  ],
  "sample": {
    "schema": "key,required,aliases\nDATABASE_URL,yes,DB_URL\nSECRET_KEY,yes,\nSMTP_HOST,no,MAIL_HOST\nPORT,no,\nFEATURE_X,no,",
    "envs": "dev:DATABASE_URL;SECRET_KEY;PORT\nstaging:DATABASE_URL;DB_URL;SMTP_HOST;OLD_KEY\ntest:PORT",
    "deprecated": "OLD_KEY"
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
