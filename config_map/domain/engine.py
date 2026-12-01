"""环境配置键矩阵：只处理键名，不读取或保存示例值。"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from collections import OrderedDict
from typing import Any

from ._base import DomainError, list_section, table_section

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ENV_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
TRUE = {"yes", "y", "true", "1", "是", "必填"}
FALSE = {"no", "n", "false", "0", "否", "可选"}
VERSION = "0.1.2"


def _key(value: str, where: str) -> str:
    key = value.strip()
    if not KEY_RE.fullmatch(key):
        raise DomainError(f"{where}键名不合法：{key or '（空）'}")
    return key


def _parse_schema(text: str) -> list[dict[str, Any]]:
    if not text.strip():
        raise DomainError("键名规则为空")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise DomainError("键名规则缺少表头")
    required_columns = {"key", "required"}
    missing = required_columns - set(reader.fieldnames)
    if missing:
        raise DomainError(f"键名规则缺少列：{', '.join(sorted(missing))}")
    schema: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in reader:
        line = reader.line_num
        raw_key = (row.get("key") or "").strip()
        if not raw_key and not any((value or "").strip() for value in row.values()):
            continue
        key = _key(raw_key, f"键名规则第 {line} 行")
        if key in seen:
            raise DomainError(f"键名规则第 {line} 行重复定义 {key}")
        seen.add(key)
        required_raw = (row.get("required") or "").strip().lower()
        if required_raw in TRUE:
            required = True
        elif required_raw in FALSE:
            required = False
        else:
            raise DomainError(f"键名规则第 {line} 行 required 只能是 yes/no")
        aliases: list[str] = []
        for item in (row.get("aliases") or "").split(","):
            if not item.strip():
                continue
            alias = _key(item, f"键名规则第 {line} 行别名")
            if alias == key:
                raise DomainError(f"键名规则第 {line} 行别名不能等于键名 {key}")
            if alias in aliases:
                raise DomainError(f"键名规则第 {line} 行别名重复：{alias}")
            aliases.append(alias)
        schema.append({"key": key, "required": required, "aliases": aliases,
                       "owner": (row.get("owner") or "").strip()})
    if not schema:
        raise DomainError("键名规则没有有效数据行")
    canonical: dict[str, str] = {}
    for item in schema:
        if item["key"] in canonical:
            raise DomainError(f"键名规则别名与键名冲突：{item['key']}")
        canonical[item["key"]] = item["key"]
        for alias in item["aliases"]:
            previous = canonical.get(alias)
            if previous and previous != item["key"]:
                raise DomainError(f"别名 {alias} 同时指向 {previous} 和 {item['key']}")
            canonical[alias] = item["key"]
    return schema


def _parse_envs(text: str) -> "OrderedDict[str, dict[str, Any]]":
    if not text.strip():
        raise DomainError("环境键名为空")
    envs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
    current: str | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            if not ENV_RE.fullmatch(name):
                raise DomainError(f"第 {number} 行环境名不合法：{name or '（空）'}")
            current = name
            envs.setdefault(name, {"name": name, "items": []})
            continue
        if current is not None and ":" in line and "=" not in line:
            head, tail = line.split(":", 1)
            if ENV_RE.fullmatch(head.strip()) and tail.strip():
                current = head.strip()
                envs.setdefault(current, {"name": current, "items": []})
                for item in re.split(r"[;,]", tail):
                    if item.strip():
                        key = _key(item, f"第 {number} 行")
                        envs[current]["items"].append({"name": key, "line": number})
                continue
        if current is None:
            raise DomainError(f"第 {number} 行前缺少 [环境] 标题")
        body = line[7:].strip() if line.lower().startswith("export ") else line
        key_part = body.split("=", 1)[0].strip()
        key = _key(key_part, f"第 {number} 行")
        envs[current]["items"].append({"name": key, "line": number})
    if not envs:
        raise DomainError("环境键名为空")
    return envs


def sanitize_envs(text: str) -> str:
    """把环境块规整为只有键名的文本；示例值一律丢弃。"""
    envs = _parse_envs(text)
    lines: list[str] = []
    for name, data in envs.items():
        lines.append(f"[{name}]")
        seen: set[str] = set()
        for item in data["items"]:
            if item["name"] in seen:
                continue
            seen.add(item["name"])
            lines.append(item["name"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _issue(severity: str, env: str, key: str, kind: str, message: str, action: str) -> dict[str, str]:
    return {"severity": severity, "env": env, "key": key, "type": kind,
            "message": message, "action": action}


def _sha(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def _actions(issues: list[dict[str, str]]) -> str:
    lines = ["# 配置处理清单", ""]
    if not issues:
        lines += ["全部环境键名齐套。", ""]
        return "\n".join(lines)
    groups: "OrderedDict[str, list[dict[str, str]]]" = OrderedDict()
    for item in issues:
        groups.setdefault(item["env"], []).append(item)
    for env, items in groups.items():
        lines += [f"## {env}", ""]
        for item in items:
            lines.append(f"- [{item['severity']}] `{item['key']}`：{item['message']}；{item['action']}")
        lines.append("")
    return "\n".join(lines)


def pack_artifacts(artifacts: dict[str, str]) -> bytes:
    """把文本产物固定时间戳打成确定性 ZIP。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(artifacts):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, artifacts[name].encode("utf-8"))
    return buffer.getvalue()


def run(fields: dict[str, Any]) -> dict[str, Any]:
    schema = _parse_schema(str(fields.get("schema", "")))
    envs = _parse_envs(str(fields.get("envs", "")))
    deprecated = {x.strip() for x in str(fields.get("deprecated", "")).split(",") if x.strip()}
    canonical = {spec["key"]: spec["key"] for spec in schema}
    for spec in schema:
        for alias in spec["aliases"]:
            canonical[alias] = spec["key"]

    matrix: list[list[str]] = []
    issues: list[dict[str, str]] = []
    env_rows: list[list[Any]] = []
    missing_envs: set[str] = set()
    seen_issues: set[tuple[str, str, str, str]] = set()

    def add_issue(severity: str, env: str, key: str, kind: str, message: str, action: str) -> None:
        marker = (env, key, kind, message)
        if marker not in seen_issues:
            seen_issues.add(marker)
            issues.append(_issue(severity, env, key, kind, message, action))

    for env, data in envs.items():
        items: list[dict[str, Any]] = data["items"]
        by_name: "OrderedDict[str, list[int]]" = OrderedDict()
        for item in items:
            by_name.setdefault(item["name"], []).append(item["line"])
        duplicate_names = {name for name, lines in by_name.items() if len(lines) > 1}
        deprecated_names = {name for name in by_name if name in deprecated}
        alias_names = {name for name in by_name if name in canonical and name not in {s["key"] for s in schema}}
        unknown_names = {name for name in by_name if name not in canonical and name not in deprecated}
        for name, lines in by_name.items():
            locations = "、".join(str(line) for line in lines)
            if name in deprecated_names:
                add_issue("high", env, name, "deprecated", f"{env} 含废弃键 {name}（第 {locations} 行）",
                          f"删除 {name}，或按新键名替换后重新运行")
            elif name in alias_names:
                add_issue("medium", env, name, "alias", f"{env} 使用旧名 {name}，应改为 {canonical[name]}",
                          f"把 {name} 替换为 {canonical[name]}，并更新部署配置")
            elif name in unknown_names:
                add_issue("medium", env, name, "unknown", f"{env} 含未登记键 {name}（第 {locations} 行）",
                          f"确认 {name} 是否应登记到键名规则；不再使用则删除")
            if name in duplicate_names:
                add_issue("high", env, name, "duplicate", f"{env} 重复定义 {name}（第 {locations} 行）",
                          f"只保留一个 {name}，删除其余重复行")

        env_missing = 0
        for spec in schema:
            raw_hits = [name for name in by_name if canonical.get(name, name) == spec["key"]]
            present = bool(raw_hits)
            duplicate_hit = any(name in duplicate_names for name in raw_hits)
            deprecated_hit = any(name in deprecated_names for name in raw_hits)
            alias_hit = any(name in alias_names for name in raw_hits)
            if not present and spec["required"]:
                state = "缺必填"
                env_missing += 1
                missing_envs.add(env)
                add_issue("high", env, spec["key"], "missing",
                          f"{env} 缺必填 {spec['key']}", f"在 {env} 增加 {spec['key']}")
            elif not present:
                state = "未设置"
            elif duplicate_hit:
                state = "重复"
            elif deprecated_hit:
                state = "废弃"
            elif alias_hit:
                state = "旧名"
            else:
                state = "有"
            matrix.append([spec["key"], env, state, "必备" if spec["required"] else "可选",
                           "/".join(raw_hits), spec["owner"]])

        env_rows.append([env, len(by_name), env_missing, len(deprecated_names),
                         len(duplicate_names), len(unknown_names)])

    total_required = sum(1 for spec in schema if spec["required"])
    blocked = bool(missing_envs) or any(item["type"] == "duplicate" for item in issues)
    status = "blocked" if blocked else ("partial" if issues else "ok")
    summary = f"{len(missing_envs)} 个环境缺必填，{len(issues)} 项待处理。"
    if not issues:
        summary = "全部环境键名齐套，没有发现缺项、废弃项、重复或未登记键。"

    metrics = [
        {"label": "环境", "value": str(len(envs))},
        {"label": "键", "value": str(len(schema))},
        {"label": "缺必填", "value": str(len(missing_envs)), "tone": "bad" if missing_envs else "good"},
        {"label": "问题", "value": str(len(issues)), "tone": "bad" if issues else "good"},
    ]
    sections = [
        table_section("环境概览", ["环境", "键数", "缺必填", "废弃", "重复", "未登记"], env_rows),
        table_section("键名矩阵", ["键", "环境", "状态", "要求", "来源键", "负责人"], matrix),
    ]
    if issues:
        labels = {"missing": "缺必填", "deprecated": "废弃", "alias": "旧名",
                  "duplicate": "重复", "unknown": "未登记"}
        sections.append(table_section("待处理", ["级别", "环境", "键", "类型", "问题", "处理建议"],
                                      [[i["severity"], i["env"], i["key"], labels.get(i["type"], i["type"]),
                                        i["message"], i["action"]] for i in issues]))
    else:
        sections.append(list_section("待处理", ["全部环境键名齐套。"]))

    matrix_csv = _csv(["key", "env", "state", "required", "source", "owner"], matrix)
    issues_csv = _csv(["severity", "env", "key", "type", "message", "action"],
                      [[i["severity"], i["env"], i["key"], i["type"], i["message"], i["action"]] for i in issues])
    actions_md = _actions(issues)
    manifest = {
        "version": VERSION,
        "title": "环境配置矩阵",
        "status": status,
        "summary": summary,
        "counts": {
            "environments": len(envs),
            "keys": len(schema),
            "required": total_required,
            "missing_required": sum(1 for i in issues if i["type"] == "missing"),
            "missing_environments": len(missing_envs),
            "deprecated": sum(1 for i in issues if i["type"] == "deprecated"),
            "duplicate": sum(1 for i in issues if i["type"] == "duplicate"),
            "unknown": sum(1 for i in issues if i["type"] == "unknown"),
            "alias": sum(1 for i in issues if i["type"] == "alias"),
            "issues": len(issues),
        },
        "environments": list(envs.keys()),
        "keys": [spec["key"] for spec in schema],
        "value_policy": "key-only; env values are ignored and never stored",
    }
    manifest_json = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    artifacts = {
        "matrix.csv": matrix_csv,
        "issues.csv": issues_csv,
        "actions.md": actions_md,
        "manifest.json": manifest_json,
    }
    sums = "".join(f"{_sha(content)}  {name}\n" for name, content in artifacts.items())
    artifacts["SHA256SUMS.txt"] = sums
    return {
        "status": status,
        "title": "环境配置矩阵",
        "summary": summary,
        "metrics": metrics,
        "sections": sections,
        "artifact": {"name": "matrix.csv", "content": matrix_csv},
        "artifacts": artifacts,
        "package": {"name": "config-pack.zip", "files": sorted(artifacts)},
        "fields_sanitized": {
            "schema": str(fields.get("schema", "")).strip() + "\n",
            "envs": sanitize_envs(str(fields.get("envs", ""))),
            "deprecated": ", ".join(sorted(deprecated)),
        },
        "raw": {"matrix_rows": len(matrix), "issues": len(issues), "environments": list(envs.keys())},
    }
