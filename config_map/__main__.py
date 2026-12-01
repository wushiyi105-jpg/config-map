"""CLI 入口：python -m config_map web / demo / seed / doctor。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import typer
import uvicorn

from config_map import __version__
from config_map.adapters.db import DB_PATH, init_db
from config_map.app.service import execute
from config_map.domain.engine import pack_artifacts, sanitize_envs
from config_map.iface.config import PRODUCT

app = typer.Typer(help="Config Map：环境配置矩阵")
ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "env-sample"


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 工作台。"""
    init_db()
    uvicorn.run("config_map.iface.web:app", host=host, port=port, reload=False)


def _print_result(result: dict) -> None:
    typer.echo(result["summary"])
    for section in result["sections"]:
        typer.echo(f"\n## {section['heading']}")
        if section.get("type") == "table":
            for row in section["rows"]:
                typer.echo(" | ".join(str(v) for v in row))
        elif section.get("type") == "list":
            for item in section["items"]:
                typer.echo(f"- {item}")


@app.command()
def demo(json_out: bool = False) -> None:
    """用内置样例跑一次，输出结果。"""
    data = execute(PRODUCT["sample"])
    if json_out:
        typer.echo(json.dumps(data["result"], ensure_ascii=False, indent=2))
        return
    _print_result(data["result"])


@app.command()
def seed() -> None:
    """把内置样例写成可打开的 examples/env-sample 六件套。"""
    data = execute(PRODUCT["sample"])
    result = data["result"]
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    (EXAMPLES / "schema.csv").write_text(PRODUCT["sample"]["schema"].strip() + "\n", encoding="utf-8", newline="\n")
    (EXAMPLES / "envs.txt").write_text(sanitize_envs(PRODUCT["sample"]["envs"]), encoding="utf-8", newline="\n")
    for name, content in result["artifacts"].items():
        (EXAMPLES / name).write_text(content, encoding="utf-8", newline="\n")
    package = pack_artifacts(result["artifacts"])
    (EXAMPLES / "config-pack.zip").write_bytes(package)
    (EXAMPLES / "README.md").write_text(
        "# Config Map 真实样例\n\n"
        f"- 结果：{result['summary']}\n"
        "- 输入只保留键名，环境值未写入仓库。\n"
        "- `schema.csv`：键名规则；`envs.txt`：三个环境的键名。\n"
        "- `matrix.csv` / `issues.csv` / `actions.md` / `manifest.json` / `SHA256SUMS.txt` / `config-pack.zip`：同一份结果。\n"
        f"- 样例包 SHA-256：`{hashlib.sha256(package).hexdigest()}`\n",
        encoding="utf-8", newline="\n",
    )
    typer.echo(f"wrote {EXAMPLES} · {result['summary']}")


@app.command()
def doctor() -> None:
    """输出本机状态，不读取环境值。"""
    data = execute(PRODUCT["sample"])
    result = data["result"]
    counts = result["artifacts"]["manifest.json"]
    typer.echo(f"version={__version__} status=ok environments={len(result['raw']['environments'])} "
               f"keys={len(json.loads(counts)['keys'])} issues={result['raw']['issues']} db={DB_PATH}")


if __name__ == "__main__":
    app()
