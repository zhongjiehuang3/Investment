"""Exercise the private application in real Chrome. Production runs only read records and end their sessions."""

import getpass
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent
HOST = "investment.zhongjiehuang.com"
PAGES = {
    "overview": "总览",
    "cognition": "认知",
    "decision": "决策",
    "learning": "学习",
    "validation": "验证",
}


def check(account, password, output, local=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    address = local or "https://" + HOST
    result = {}
    readings = {}
    with sync_playwright() as pw:
        for size, width, height, entry, ip in [
            ("desktop", 1440, 940, "2", "13.42.147.134"),
            ("mobile", 390, 844, "1", "8.211.120.109"),
        ]:
            opts = {
                "executable_path": os.environ.get(
                    "INV_CHROME",
                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                )
            }
            if not local:
                opts["args"] = [
                    "--no-proxy-server",
                    "--host-resolver-rules=MAP " + HOST + " " + ip,
                ]
            browser = pw.chromium.launch(**opts)
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                locale="zh-CN",
                device_scale_factor=1,
            )
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.set_default_timeout(12000)
            response = page.goto(address)
            assert response.status == 200
            if not local:
                assert response.header_value("x-investment-entry") == entry
            assert (
                page.evaluate("async()=> (await fetch('/api/workspace')).status") == 401
            )
            # A Chinese browser locale alone must not change the default.
            page.wait_for_selector('html[lang="en-GB"]')
            page.locator('[data-cookie-choice="necessary"]').click()
            page.locator('[data-language]').first.click()
            page.wait_for_selector('html[lang="zh-CN"]')
            assert page.evaluate("localStorage.getItem('investment.language')") is None
            page.locator("#login-form [name=username]").fill(account)
            page.locator("#login-form [name=password]").fill(password)
            page.locator("#login-form button[type=submit]").click()
            page.get_by_role("heading", name="总览", exact=True).wait_for()

            if not local:
                readings[entry] = page.evaluate("""async() => {
                  const d=await (await fetch('/api/workspace')).json();
                  return {observed_at:d.as_of, decision:{id:d.latest.id,reference:d.latest.as_of,action:d.latest.action,
                    status:d.latest.status,candidates:d.latest.candidates.length}, book:{cash:d.book.cash,equity:d.book.equity,
                    order_count:d.book.order_count,holdings:d.book.positions.length}, forward:d.forward, methods:d.methods.counts,
                    world:d.world.counters, sources_updated:d.world.updated_at, archive:d.archive, research_snapshots:d.snapshots.length,
                    calibration:{status:d.calibration.status,published:d.calibration.count,matured:d.calibration.matured},
                    competition_status:d.methods.status,worker:d.runtime.worker,model:d.runtime.model,
                    last_job:d.jobs.length?{status:d.jobs[0].status,created:d.jobs[0].created_at}:null};
                }""")

            def fit():
                return page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )

            def capture(label, anchor=None):
                if anchor:
                    anchor.first.evaluate(
                        "(e)=>window.scrollTo(0,Math.max(0,scrollY+e.getBoundingClientRect().top-96))"
                    )
                else:
                    page.evaluate("window.scrollTo(0,0)")
                page.evaluate(
                    "async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}"
                )
                page.screenshot(
                    path=str(output / (size + "-" + label + ".png")),
                    animations="disabled",
                    caret="hide",
                )

            if not local:
                assert (
                    page.locator("[data-entry]:visible").inner_text()
                    == "服务器 " + entry
                )
            assert page.evaluate(
                "async()=>document.querySelector('[data-expiry]').dateTime===(await (await fetch('/api/session')).json()).expires_at"
            )
            visited = []
            for path, name in PAGES.items():
                page.locator(".top-nav [data-route=" + path + "]").click()
                page.get_by_role("heading", name=name, exact=True).first.wait_for()
                assert (
                    page.locator(".top-nav [aria-current=page]").inner_text().strip()
                    == name
                )
                if path == "cognition":
                    page.locator("[data-node]").first.wait_for()
                    page.locator("[data-edge]").first.click()
                    assert (
                        page.locator("#detail-body")
                        .get_by_text("反证", exact=True)
                        .count()
                    )
                    assert page.locator("#detail-body a[href^='https://']").count()
                    page.locator("#close-detail").click()
                    page.locator("[data-node]").last.click()
                    assert page.get_by_role("dialog").get_by_text("尚无下一期核验原件", exact=True).count()
                    assert page.locator("#detail-body a[href^='https://']").count() == 0
                    page.locator("#close-detail").click()
                    picker = page.get_by_label("观察企业", exact=False)
                    picker.select_option("NVDA")
                    inventory = page.locator("[data-hyp-pick] option").filter(has_text="库存")
                    if inventory.count():
                        page.locator("[data-hyp-pick]").select_option(inventory.first.get_attribute("value"))
                        if size == "mobile":
                            assert page.locator("[data-hyp-pick]").evaluate("""select => {
                              const range=document.createRange();
                              range.selectNodeContents(select.parentElement.firstChild);
                              return range.getClientRects().length === 1 && select.offsetHeight >= 44;
                            }""")
                            assert page.locator("[data-edge]").first.bounding_box()["width"] >= 44
                    page.locator("button[data-act=measure]").filter(has_text="库存周转天数").first.click()
                    page.get_by_text("各期原件", exact=True).last.click()
                    filings = page.get_by_role("dialog")
                    expected = page.evaluate("""async() => {
                      const d=await (await fetch('/api/workspace')).json();
                      return d.world.rows.find(x=>x.symbol==='NVDA' && x.kind==='inventory_days').newer_sources;
                    }""")
                    for source in expected:
                        title = "较新定期报告" if source["role"] == "newer_periodic_filing" else "较新业绩公告"
                        assert source["source_url"] in filings.get_by_role("link", name=title).evaluate_all(
                            "links => links.map(a=>a.href)"
                        )
                    page.locator("#close-detail").click()
                if path == "decision":
                    page.locator("[data-find]").fill("does-not-exist")
                    assert page.get_by_text("没有符合筛选条件的企业").count()
                    page.locator("[data-find]").fill("NVDA")
                    page.locator("button[data-act=candidate][data-id=NVDA]").click()
                    assert (
                        page.get_by_role("dialog")
                        .get_by_text("失效条件", exact=True)
                        .count()
                    )
                    assert (
                        page.get_by_role("dialog").locator("a[href*='sec.gov']").count()
                    )
                    capture("evidence")
                    page.locator("#close-detail").click()
                    page.locator("[data-find]").fill("")
                if path == "learning":
                    page.locator("button[data-act=world-example]").first.click()
                    assert (
                        page.get_by_role("dialog")
                        .get_by_text("实际", exact=True)
                        .count()
                        >= 2
                    )
                    page.locator("#close-detail").click()
                    page.get_by_text("查看已冻结的影子判断", exact=False).first.click()
                    assert page.locator("details[open]").count() >= 1
                    page.get_by_text("查看已冻结的影子判断", exact=False).first.click()
                    contest = page.get_by_text("竞赛口径和当前进度", exact=True)
                    contest.click()
                    assert page.get_by_text("方法来源", exact=True).is_visible()
                    assert page.get_by_text("交易权限", exact=True).is_visible()
                    contest.click()
                if path == "validation":
                    page.locator("[data-series] .iw-chart").wait_for()
                    assert page.get_by_text(
                        "这一组策略绩效无法完整核验", exact=True
                    ).count()
                    page.locator("[data-cohort]").select_option("nov_2024")
                    page.locator("[data-series] .iw-chart").wait_for()
                    page.locator("[data-series] input[type=range]").focus()
                    page.keyboard.press("Home")
                    assert "2024-12-31" in page.locator("[data-reading]").inner_text()
                    page.locator("[data-series] input[type=checkbox]").first.uncheck()
                    page.locator("[data-series] input[type=checkbox]").first.check()
                    page.keyboard.press("Tab")
                    page.locator("[data-series] input[type=range]").focus()
                    page.keyboard.press("End")
                assert fit(), path
                assert (
                    not page.locator("main")
                    .get_by_text("paper-us-", exact=False)
                    .count()
                )
                capture(path)
                visited.append(path)
            page.goto(address.rstrip("/") + "/?lang=zh#lab")
            page.get_by_role("heading", name="估值实验室", exact=True).wait_for()
            assert page.url.endswith("#decision/valuation") and fit()
            slider = page.locator("main input[type=range]").first
            if slider.count():
                slider.focus()
                before = slider.input_value()
                page.keyboard.press("ArrowRight")
                assert slider.input_value() != before
            page.goto(address.rstrip("/") + "/?lang=zh#company")
            page.get_by_role("heading", name="公司研究", exact=True).wait_for()
            assert page.url.endswith("#cognition/company") and fit()
            if size == "mobile":
                page.set_viewport_size({"width": 320, "height": 800})
                for path, name in PAGES.items():
                    page.goto(address.rstrip("/") + "/?lang=zh#" + path)
                    page.get_by_role("heading", name=name, exact=True).first.wait_for()
                    assert fit(), ("320px", path)
            assert not errors, errors
            page.locator("[data-action=logout]").click()
            page.locator("#login-form [name=username]").wait_for()
            assert (
                page.evaluate("async()=> (await fetch('/api/workspace')).status") == 401
            )
            result[size] = {
                "width": width,
                "tested_widths": [width, 320] if size == "mobile" else [width],
                "entry": "local" if local else entry,
                "routes": visited,
                "session_expiry_matches_server": True,
                "workspace_status_before_login_and_after_logout": [401, 401],
                "checked_interactions": [
                    "source_and_counterevidence", "unobserved_next_period", "newer_filing_sources",
                    "company_filter", "frozen_shadow_cases", "method_generation_and_approval_boundary", "opposing_historical_examples",
                    "cohort_switch_and_daily_values", "valuation_slider_and_old_links",
                ],
                "overflow": False,
                "js_errors": errors,
            }
            ctx.close()
            browser.close()
    (output.parent / ("browser-local.json" if local else "browser.json")).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    if readings:
        assert len(readings) == 2
        for field in ("book", "decision", "methods", "world", "forward"):
            assert readings["1"][field] == readings["2"][field], field
        (output.parent / "production.json").write_text(json.dumps(readings, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    check(
        os.environ.get("INV_QA_USER") or input("Website account: ").strip(),
        getpass.getpass("Website password: "),
        OUT / "screens",
        os.environ.get("INV_QA_LOCAL"),
    )
