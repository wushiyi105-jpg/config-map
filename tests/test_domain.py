import hashlib
import json

import pytest

from config_map.domain.engine import DomainError, pack_artifacts, run, sanitize_envs
from config_map.iface.config import PRODUCT


def test_sample_is_blocked_with_expected_counts():
    result = run(PRODUCT["sample"])
    assert result["summary"] == "2 个环境缺必填，7 项待处理。"
    assert result["status"] == "blocked"
    assert [m["value"] for m in result["metrics"]] == ["3", "6", "2", "7"]
    assert result["artifacts"]["matrix.csv"].startswith("key,env,state,required,source,owner\n")
    assert "UNKNOWN_FLAG" in result["artifacts"]["issues.csv"]
    assert "REGION" in result["artifacts"]["actions.md"]
    assert json.loads(result["artifacts"]["manifest.json"])["status"] == "blocked"


def test_environment_values_are_never_kept():
    result = run(PRODUCT["sample"])
    all_text = "".join(result["artifacts"].values()) + json.dumps(result["sections"], ensure_ascii=False)
    assert "postgresql://" not in all_text
    assert "demo-secret" not in all_text
    assert "postgresql://" not in sanitize_envs(PRODUCT["sample"]["envs"])
    assert "DATABASE_URL" in sanitize_envs(PRODUCT["sample"]["envs"])


def test_clean_input_is_ok_and_zip_is_deterministic():
    sample = {
        "schema": "key,required,aliases,owner\nDATABASE_URL,yes,,platform\nSMTP_PORT,no,,notify",
        "envs": "[dev]\nDATABASE_URL=postgresql://u:secret@host/db\nSMTP_PORT=5432\n[prod]\nDATABASE_URL=postgresql://u:secret@host/prod\nSMTP_PORT=25\n",
        "deprecated": "",
    }
    first = run(sample)
    second = run(sample)
    assert first["status"] == "ok"
    assert first["summary"] == "全部环境键名齐套，没有发现缺项、废弃项、重复或未登记键。"
    assert first["metrics"][2]["value"] == "0"
    assert first["artifacts"]["matrix.csv"] == second["artifacts"]["matrix.csv"]
    assert pack_artifacts(first["artifacts"]) == pack_artifacts(second["artifacts"])


def test_required_missing_is_blocked():
    result = run({"schema": "key,required,aliases,owner\nTOKEN,yes,,platform\nPORT,no,,ops", "envs": "[dev]\nPORT=5432", "deprecated": ""})
    assert result["status"] == "blocked"
    assert "1 个环境缺必填，1 项待处理。" == result["summary"]


def test_invalid_schema_is_explicit():
    with pytest.raises(DomainError, match="重复"):
        run({"schema": "key,required,aliases,owner\nTOKEN,yes,,a\nTOKEN,no,,b", "envs": "[dev]\nTOKEN=x", "deprecated": ""})
    with pytest.raises(DomainError, match="required"):
        run({"schema": "key,required,aliases,owner\nTOKEN,maybe,,a", "envs": "[dev]\nTOKEN=x", "deprecated": ""})
    with pytest.raises(DomainError, match="为空"):
        run({"{first}": ""})


def test_sha256sums_matches_artifacts():
    result = run(PRODUCT["sample"])
    for line in result["artifacts"]["SHA256SUMS.txt"].splitlines():
        digest, name = line.split("  ", 1)
        assert digest == hashlib.sha256(result["artifacts"][name].encode("utf-8")).hexdigest()
