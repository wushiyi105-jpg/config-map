"""v0.1.3 UI 证据：设置保存/刷新、768 宽度、手机矩阵核对/导出/回访。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "assets" / "shots"
EVIDENCE = ROOT / "assets" / "evidence" / "config-map-v0.1.3-ui-evidence.json"
BASE = "http://127.0.0.1:8144"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shot(page, name: str) -> dict:
    path = SHOTS / name
    page.screenshot(path=path, full_page=True)
    return {
        "file": str(path.relative_to(ROOT)).replace("\\", "/"),
        "width": page.evaluate("document.documentElement.scrollWidth"),
        "height": page.evaluate("document.documentElement.scrollHeight"),
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    checks: dict[str, bool] = {}
    settings: dict[str, dict] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)

        # 桌面设置：真实 POST 303、保存提示、去查询串刷新后提示消失。
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(f"{BASE}/app/settings", wait_until="networkidle")
        page.wait_for_selector("text=工作资料")
        initial = shot(page, "config-map-v0.1.3-settings-1280-initial.png")
        checks["settings_initial_defaults"] = (
            page.locator('input[name="display_name"]').input_value() == "本机用户"
            and page.locator('input[name="unit"]').input_value() == "platform"
        )
        page.fill('input[name="display_name"]', "罗师傅")
        page.fill('input[name="unit"]', "间")
        with page.expect_navigation():
            page.get_by_role("button", name="保存设置").click()
        checks["settings_post_303_location"] = page.url.endswith("/app/settings?saved=1")
        saved = shot(page, "config-map-v0.1.3-settings-1280-saved.png")
        checks["settings_saved_prompt"] = page.get_by_text("设置已保存").is_visible()
        checks["settings_saved_values"] = (
            page.locator('input[name="display_name"]').input_value() == "罗师傅"
            and page.locator('input[name="unit"]').input_value() == "间"
        )
        page.goto(f"{BASE}/app/settings", wait_until="networkidle")
        refreshed = shot(page, "config-map-v0.1.3-settings-1280-refreshed.png")
        checks["settings_refresh_prompt_gone"] = not page.get_by_text("设置已保存").is_visible()
        checks["settings_refresh_values_kept"] = (
            page.locator('input[name="display_name"]').input_value() == "罗师傅"
            and page.locator('input[name="unit"]').input_value() == "间"
        )
        checks["settings_1280_no_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        settings["desktop_1280"] = {"initial": initial, "saved": saved, "refreshed": refreshed}

        # 768：平板宽度下 POST、保存提示、刷新状态与页面宽度。
        page.set_viewport_size({"width": 768, "height": 900})
        page.goto(f"{BASE}/app/settings", wait_until="networkidle")
        page.fill('input[name="display_name"]', "罗师傅")
        page.fill('input[name="unit"]', "间")
        with page.expect_navigation():
            page.get_by_role("button", name="保存设置").click()
        checks["settings_768_post_saved"] = page.url.endswith("/app/settings?saved=1")
        tablet_saved = shot(page, "config-map-v0.1.3-settings-768-saved.png")
        checks["settings_768_prompt"] = page.get_by_text("设置已保存").is_visible()
        page.goto(f"{BASE}/app/settings", wait_until="networkidle")
        tablet_refreshed = shot(page, "config-map-v0.1.3-settings-768-refreshed.png")
        checks["settings_768_no_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        checks["settings_768_refresh_prompt_gone"] = not page.get_by_text("设置已保存").is_visible()
        settings["tablet_768"] = {"saved": tablet_saved, "refreshed": tablet_refreshed}

        # 390：手机设置保存/刷新。
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{BASE}/app/settings", wait_until="networkidle")
        page.fill('input[name="display_name"]', "罗师傅")
        page.fill('input[name="unit"]', "间")
        with page.expect_navigation():
            page.get_by_role("button", name="保存设置").click()
        mobile_saved = shot(page, "config-map-v0.1.3-settings-390-saved.png")
        checks["settings_390_prompt"] = page.get_by_text("设置已保存").is_visible()
        page.goto(f"{BASE}/app/settings", wait_until="networkidle")
        mobile_refreshed = shot(page, "config-map-v0.1.3-settings-390-refreshed.png")
        checks["settings_390_no_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        checks["settings_390_refresh_prompt_gone"] = not page.get_by_text("设置已保存").is_visible()
        settings["mobile_390"] = {"saved": mobile_saved, "refreshed": mobile_refreshed}

        # 390：填入样例、生成矩阵、打开记录、真实点击导出、记录列表回访。
        page.goto(f"{BASE}/app", wait_until="networkidle")
        page.click("#fill-sample")
        workbench = shot(page, "config-map-v0.1.3-workbench-390.png")
        checks["mobile_workbench_no_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        with page.expect_navigation():
            page.get_by_role("button", name="生成矩阵").click()
        checks["mobile_result_route"] = "/app/records/" in page.url
        record_id = page.url.rstrip("/").split("/")[-1]
        result = shot(page, "config-map-v0.1.3-result-390.png")
        checks["mobile_result_summary"] = "2 个环境缺必填，7 项待处理。" in page.content()
        checks["mobile_result_no_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )
        with page.expect_download() as download_info:
            page.get_by_role("link", name="config-pack.zip").click()
        download = download_info.value
        download_path = Path(download.path())
        download_bytes = download_path.stat().st_size
        download_sha = sha256(download_path)
        checks["mobile_zip_download"] = download_bytes > 0 and "config-pack.zip" in download.suggested_filename
        page.goto(f"{BASE}/app/records", wait_until="networkidle")
        records = shot(page, "config-map-v0.1.3-records-390.png")
        checks["mobile_records_has_record"] = page.get_by_role("link").filter(has_text="2 个环境缺必填").count() > 0
        with page.expect_navigation():
            page.locator(".record-row").first.click()
        checks["mobile_revisit_same_record"] = page.url.endswith(f"/app/records/{record_id}")

        # 桌面结果页的同记录重开。
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{BASE}/app/records/{record_id}", wait_until="networkidle")
        desktop_result = shot(page, "config-map-v0.1.3-result-1280.png")
        checks["desktop_revisit_same_record"] = page.get_by_text("2 个环境缺必填，7 项待处理。").is_visible()
        checks["desktop_result_no_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth === document.documentElement.clientWidth"
        )

        browser.close()

    evidence = {
        "version": "0.1.3",
        "code_sha": "4d6db1b",
        "captured_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "base_url": BASE,
        "browser": "Microsoft Edge 158 headless / Playwright 1.65",
        "record_id": record_id,
        "mobile_zip": {"bytes": download_bytes, "sha256": download_sha},
        "settings": settings,
        "shots": {
            "workbench_390": workbench,
            "result_390": result,
            "records_390": records,
            "result_1280": desktop_result,
        },
        "checks": checks,
    }
    assert all(checks.values()), checks
    EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"record_id": record_id, "checks": len(checks), "zip": download_bytes}, ensure_ascii=False))


if __name__ == "__main__":
    main()
