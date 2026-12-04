import hashlib
import io
import zipfile

from fastapi.testclient import TestClient

from config_map.iface.config import PRODUCT
from config_map.iface.web import app


def test_landing_workbench_and_health():
    client = TestClient(app)
    home = client.get("/")
    assert home.status_code == 200
    assert "Config Map" in home.text
    assert "真实样例" in home.text
    assert client.get("/app").status_code == 200
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["version"] == "0.1.10"


def test_run_detail_and_six_downloads():
    client = TestClient(app)
    response = client.post("/app/run", data=PRODUCT["sample"], follow_redirects=False)
    assert response.status_code == 303
    url = response.headers["location"]
    detail = client.get(url)
    assert detail.status_code == 200
    assert "2 个环境缺必填，7 项待处理。" in detail.text
    assert "UNKNOWN_FLAG" in detail.text
    for name in ["matrix.csv", "issues.csv", "actions.md", "manifest.json", "SHA256SUMS.txt", "config-pack.zip"]:
        export = client.get(f"{url}/download/{name}")
        assert export.status_code == 200, name
        assert export.content
    package = client.get(f"{url}/download/config-pack.zip").content
    names = zipfile.ZipFile(io.BytesIO(package)).namelist()
    assert set(names) == {"matrix.csv", "issues.csv", "actions.md", "manifest.json", "SHA256SUMS.txt"}
    sums = client.get(f"{url}/download/SHA256SUMS.txt").text
    matrix = client.get(f"{url}/download/matrix.csv").content
    digest = hashlib.sha256(matrix).hexdigest()
    assert f"{digest}  matrix.csv" in sums


def test_legacy_exports_still_work():
    client = TestClient(app)
    response = client.post("/app/run", data=PRODUCT["sample"], follow_redirects=False)
    url = response.headers["location"]
    assert client.get(url + ".csv").status_code == 200
    assert client.get(url + ".md").status_code == 200


def test_bad_input_returns_form_error():
    client = TestClient(app)
    response = client.post("/app/run", data={f["name"]: "" for f in PRODUCT["fields"]})
    assert response.status_code == 400
    assert "alert" in response.text


def test_stale_draft_returns_409_and_does_not_overwrite():
    client = TestClient(app)
    first = client.post("/app/draft", data={**PRODUCT["sample"], "base_revision": "0"}, follow_redirects=False)
    assert first.status_code == 303
    stale = client.post("/app/draft", data={**PRODUCT["sample"], "base_revision": "0"})
    assert stale.status_code == 409
    assert "已经" in stale.text
    assert "没有覆盖" in stale.text


def test_settings_save_shows_saved_only_after_post():
    client = TestClient(app)
    response = client.post("/app/settings", data={"display_name": "罗师傅", "unit": "间"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/app/settings?saved=1"
    saved = client.get("/app/settings?saved=1")
    assert "设置已保存" in saved.text
    assert "罗师傅" in saved.text and "间" in saved.text
    refreshed = client.get("/app/settings")
    assert "设置已保存" not in refreshed.text
    assert "罗师傅" in refreshed.text


def test_missing_record_returns_404_page():
    client = TestClient(app)
    response = client.get("/app/records/does-not-exist")
    assert response.status_code == 404
    assert "不存在" in response.text


def test_unconfigured_assistant_keeps_text():
    client = TestClient(app)
    text = "没有模型也不能假装成功"
    response = client.post("/app/assistant", data={"text": text})
    assert response.status_code == 200
    assert text in response.text
    assert "尚未保存" in response.text
