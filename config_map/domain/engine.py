"""环境配置键矩阵：别名、缺项、废弃；只处理键名。"""
from __future__ import annotations

from typing import Any

from ._base import DomainError, finish, list_section, rows, table_section


def run(fields: dict[str, Any]) -> dict[str, Any]:
    schema = rows(str(fields.get("schema", "")), ("key", "required", "aliases"), "键名规则")
    envs: dict[str, list[str]] = {}
    for line in str(fields.get("envs", "")).splitlines():
        if not line.strip():
            continue
        if ":" not in line:
            raise DomainError(f"环境行格式应为 env:key;key：{line}")
        env, keys = line.split(":", 1)
        envs[env.strip()] = [k.strip() for k in keys.split(";") if k.strip()]
    deprecated = {x.strip() for x in str(fields.get("deprecated", "")).split(",") if x.strip()}
    canonical: dict[str, str] = {}
    for s in schema:
        for alias in [x.strip() for x in s["aliases"].split(",") if x.strip()]:
            canonical[alias] = s["key"]
    out, issues = [], []
    missing_envs: set[str] = set()
    for env, keys in envs.items():
        normalized = {canonical.get(k, k) for k in keys}
        for s in schema:
            req = s["required"].lower() in {"yes", "y", "true"}
            present = s["key"] in normalized
            if req and not present:
                issues.append(f"{env} 缺 {s['key']}")
                missing_envs.add(env)
            elif s["key"] in normalized:
                pass
            out.append([s["key"], env, "有" if present else ("缺" if req else "可选"), "必备" if req else "可选"])
        for k in keys:
            if k in deprecated:
                issues.append(f"{env} 含废弃键 {k}")
            if k in canonical:
                issues.append(f"{env} 使用旧名 {k}，应改为 {canonical[k]}")
    status = "partial" if issues else "ok"
    summary = f"{len(missing_envs)} 个环境缺必填，{len(issues)} 项待处理。"
    sections = [table_section("键名矩阵", ["键", "环境", "状态", "要求"], out),
                list_section("待处理", issues or ["全部环境键名齐套。"])]
    return finish(status, "环境配置矩阵", summary,
                  [{"label": "环境", "value": str(len(envs))}, {"label": "键", "value": str(len(schema))},
                   {"label": "问题", "value": str(len(issues)), "tone": "bad" if issues else "good"}],
                  sections, "配置待办.csv", ["key", "env", "state", "required"], out)
