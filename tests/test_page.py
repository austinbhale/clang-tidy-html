"""The report in a real browser, opened from disk. Any network request or script error fails the test."""

from html import escape
from pathlib import Path

import pytest

from clang_html.log_parser import parse
from clang_html.report import render

sync_api = pytest.importorskip("playwright.sync_api", reason="needs the browser dependency group")
expect = sync_api.expect
LOG = (Path(__file__).parent / "logs" / "clang-tidy-23.log").read_text("utf-8")


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def open_report(browser, tmp_path):
    contexts, problems = [], []

    def open_report(log=LOG, name="clang.html", anchor="", **options):
        report = tmp_path / name
        report.write_text(render(parse(log), log), "utf-8")
        if not contexts:
            contexts.append(browser.new_context(**options))
        page = contexts[0].new_page()
        page.on("request", lambda request: request.url.startswith("file:") or problems.append(request.url))
        page.on("pageerror", lambda error: problems.append(error))
        page.on("console", lambda message: message.type == "error" and problems.append(message.text))
        page.on("dialog", lambda dialog: (problems.append(dialog.message), dialog.dismiss()))
        page.goto(report.as_uri() + anchor)
        return page

    yield open_report
    for context in contexts:
        context.close()
    assert problems == []


def serve(browser, body, policy=""):
    page = browser.new_page()
    headers = {"Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": policy}
    page.route("http://ci.test/*", lambda route: route.fulfill(body=body, headers=headers))
    page.goto("http://ci.test/clang.html")
    return page


def choose(page, name):
    page.get_by_role("navigation").get_by_role("link", name=name).click()


def warnings(page):
    return page.locator("article:visible")


def star(page, name):
    return page.get_by_role("button", name=f"Star {name}")


def starred(page):
    return page.get_by_role("button", pressed=True)


def test_opens_on_all_results(open_report):
    page = open_report()
    expect(warnings(page)).to_have_count(12)
    expect(page.get_by_role("status")).to_have_text("Showing 12 of 12")
    expect(page.locator("#log-text")).to_be_hidden()
    expect(page.get_by_role("link", name="List of all checks")).to_have_attribute(
        "href", "https://clang.llvm.org/extra/clang-tidy/checks/list.html"
    )


def test_choosing_a_check(open_report):
    page = open_report()
    choose(page, "readability-magic-numbers 3")
    expect(page.get_by_role("heading", level=2)).to_have_text("readability-magic-numbers")
    expect(page.locator("nav [aria-current=true]")).to_have_text("readability-magic-numbers 3")
    expect(warnings(page)).to_have_count(3)
    expect(page.get_by_role("link", name="Documentation")).to_have_attribute(
        "href", "https://clang.llvm.org/extra/clang-tidy/checks/readability/magic-numbers.html"
    )
    page.go_back()
    expect(warnings(page)).to_have_count(12)


def test_links_describe_the_current_view(open_report):
    page = open_report()
    documentation = page.locator("#docs")
    expect(documentation).to_have_accessible_name("List of all checks (new tab)")
    expect(documentation).to_have_attribute("title", "Open the documentation of all checks in a new tab")
    check = page.get_by_role("navigation").get_by_role("link", name="readability-magic-numbers")
    expect(check).to_have_accessible_name("readability-magic-numbers 3 results")
    check.click()
    expect(documentation).to_have_accessible_name("Documentation of readability-magic-numbers (new tab)")
    expect(documentation).to_have_attribute("title", "Open the documentation of readability-magic-numbers in a new tab")
    page.get_by_role("searchbox").fill("widget.h")
    expect(check).to_have_accessible_name("readability-magic-numbers 1 result")


def test_check_without_documentation(open_report):
    page = open_report("a.cpp:1:1: warning: x [company-style]\n", anchor="#check-company-style")
    expect(page.get_by_role("heading", level=2)).to_have_text("company-style")
    expect(page.locator("#docs")).to_be_hidden()


def test_address_opens_a_check_with_symbols_in_its_name(open_report):
    log = "a.cpp:1:1: warning: x [clang-diagnostic-#warnings]\na.cpp:2:1: warning: y [clang-diagnostic-c++17-extensions]\n"
    page = open_report(log, anchor="#check-clang-diagnostic-%23warnings")
    expect(warnings(page)).to_contain_text("a.cpp:1:1")
    choose(page, "clang-diagnostic-c++17-extensions")
    expect(warnings(page)).to_contain_text("a.cpp:2:1")


def test_checks_named_like_the_other_views(open_report):
    page = open_report("a.cpp:1:1: warning: x [all]\na.cpp:2:1: warning: y [log]\n")
    choose(page, "all 1")
    expect(warnings(page)).to_have_count(1)
    expect(warnings(page)).to_contain_text("a.cpp:1:1")
    choose(page, "log 1")
    expect(warnings(page)).to_contain_text("a.cpp:2:1")
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_be_visible()
    choose(page, "All results 2")
    expect(warnings(page)).to_have_count(2)


def test_original_log(open_report):
    page = open_report()
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_have_text(LOG)
    expect(warnings(page)).to_have_count(0)
    expect(page.get_by_role("heading", level=2)).to_have_text("Original log")
    expect(page.get_by_role("searchbox")).to_be_hidden()


@pytest.mark.parametrize(
    "anchor, start", [("#log", "#log-text"), ("#check-readability-magic-numbers", "article:visible")]
)
@pytest.mark.parametrize("width", [1280, 390])
def test_bar_does_not_cover_the_start(open_report, anchor, start, width):
    page = open_report(anchor=anchor, viewport={"width": width, "height": 600})
    bar, first = page.locator("#bar").bounding_box(), page.locator(start).first.bounding_box()
    assert first["y"] >= bar["y"] + bar["height"]


def test_skipping_the_checks_keeps_the_view(open_report):
    page = open_report(anchor="#check-modernize-use-nullptr")
    page.get_by_role("link", name="Skip to the results").press("Enter")
    expect(page).to_have_url(page.url.partition("#")[0] + "#main")
    expect(warnings(page)).to_have_count(1)


def test_filter(open_report):
    page = open_report()
    box = page.get_by_role("searchbox")
    box.fill("WIDGET.h")
    expect(warnings(page)).to_have_count(3)
    expect(page.get_by_role("status")).to_have_text("Showing 3 of 12")
    expect(page.get_by_role("navigation").get_by_role("link")).to_have_text(
        [
            "All results 3",
            "cppcoreguidelines-avoid-magic-numbers 1",
            "readability-magic-numbers 1",
            "google-explicit-constructor 1",
            "readability-make-member-function-const 1",
            "Original log",
        ]
    )
    choose(page, "readability-magic-numbers 1")
    expect(page.get_by_role("status")).to_have_text("Showing 1 of 3")
    box.fill("constant a.cpp:8")
    expect(warnings(page)).to_contain_text("10 is a magic number")
    box.fill("no such text")
    expect(page.get_by_text("No results to show")).to_be_visible()
    box.fill("")
    expect(warnings(page)).to_have_count(3)


def test_notes_count_as_results(open_report):
    page = open_report("a.cpp:1:1: note: x [misc-x]\nb.cpp:1:1: note: y [misc-y]\n")
    page.get_by_role("searchbox").fill("a.cpp")
    expect(page.get_by_role("navigation").get_by_role("link")).to_have_text(
        ["All results 1", "misc-x 1", "Original log"]
    )


def test_stars_are_kept_for_this_report_only(open_report):
    page = open_report()
    clear = page.get_by_role("button", name="Clear stars")
    expect(clear).to_be_hidden()
    star(page, "modernize-use-nullptr").click()
    page.reload()
    expect(starred(page)).to_have_count(1)
    expect(star(page, "modernize-use-nullptr")).to_have_attribute("aria-pressed", "true")

    other = open_report(name="other.html")
    expect(starred(other)).to_have_count(0)

    star(page, "modernize-use-nullptr").click()
    expect(starred(page)).to_have_count(0)
    star(page, "modernize-use-nullptr").click()
    clear.click()
    expect(clear).to_be_hidden()
    page.reload()
    expect(starred(page)).to_have_count(0)


def test_choosing_and_starring_do_not_move_the_list(open_report):
    page = open_report()
    link = page.get_by_role("navigation").get_by_role("link", name="readability-make-member-function-const")
    before = link.bounding_box()
    link.click()
    star(page, "readability-make-member-function-const").click()
    expect(starred(page)).to_have_count(1)
    assert link.bounding_box() == before


def test_works_where_storage_is_blocked(browser):
    page = serve(browser, render(parse(LOG), LOG), "sandbox allow-scripts")
    with pytest.raises(sync_api.Error, match="(?i)secur|denied|sandbox"):
        page.evaluate("localStorage")
    choose(page, "modernize-use-nullptr 1")
    expect(warnings(page)).to_have_count(1)
    star(page, "modernize-use-nullptr").click()
    expect(starred(page)).to_have_count(1)
    page.close()


def test_check_links_work_with_jenkins_default_policy(browser):
    """It blocks scripts and styles."""
    policy = "sandbox allow-same-origin; default-src 'none'; img-src 'self'; style-src 'self';"
    page = serve(browser, render(parse(LOG), LOG), policy)
    page.set_viewport_size({"width": 1000, "height": 300})
    expect(warnings(page)).to_have_count(12)
    first = page.get_by_role("heading", name="7 is a magic number")
    expect(first).not_to_be_in_viewport()
    choose(page, "readability-magic-numbers 3")
    expect(first).to_be_in_viewport()
    page.close()


def test_check_links_work_in_an_embedded_preview(browser):
    """Azure DevOps shows reports in this kind of frame."""
    page = serve(browser, f'<iframe srcdoc="{escape(render(parse(LOG), LOG))}" width="1000" height="600"></iframe>')
    report = page.frame_locator("iframe")
    choose(report, "modernize-use-nullptr 1")
    expect(report.get_by_role("heading", level=2)).to_have_text("modernize-use-nullptr")
    expect(warnings(report)).to_have_count(1)
    page.close()


def test_stars_in_an_embedded_preview_are_not_kept(browser):
    """Every embedded report has the same address, so saved stars would show up in all of them."""
    page = serve(browser, f'<iframe srcdoc="{escape(render(parse(LOG), LOG))}" width="1000" height="600"></iframe>')
    report = page.frame_locator("iframe")
    star(report, "modernize-use-nullptr").click()
    expect(starred(report)).to_have_count(1)
    page.reload()
    expect(warnings(report)).to_have_count(12)
    expect(starred(report)).to_have_count(0)
    page.close()


def test_hiding_the_checks(open_report):
    page = open_report()
    toggle, checks = page.get_by_role("button", name="Checks", exact=True), page.get_by_role("navigation")
    toggle.press("Enter")
    expect(checks).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    page.keyboard.press("Enter")
    expect(checks).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")


def test_checks_open_over_the_page_on_a_phone(open_report):
    page = open_report(viewport={"width": 390, "height": 844})
    toggle, checks = page.get_by_role("button", name="Checks", exact=True), page.get_by_role("navigation")
    expect(checks).to_be_hidden()
    expect(page.get_by_text("12 warnings from 8 checks")).to_be_in_viewport()
    toggle.click()
    expect(checks).to_be_in_viewport()
    page.get_by_role("searchbox").focus()
    expect(page.get_by_role("searchbox")).not_to_be_focused()  # it is behind the list
    assert page.evaluate("document.querySelector('#sidebar').scrollWidth") == 390
    choose(page, "All results 12")
    expect(checks).to_be_hidden()
    toggle.click()
    choose(page, "modernize-use-nullptr 1")
    expect(checks).to_be_hidden()
    expect(warnings(page)).to_have_count(1)
    page.set_viewport_size({"width": 1280, "height": 800})
    expect(checks).to_be_visible()


def test_log_cannot_run_scripts(open_report):
    attack = "<img src=x onerror=alert(1)></pre></script><script>alert(2)</script>"
    log = f"{attack}/a.cpp:1:1: warning: {attack} [misc-x]\n  {attack}\na.cpp:1:1: warning: x ['\"><svg/onload=alert(3)>-x]\n"
    page = open_report(log, anchor="#check-misc-x")
    expect(warnings(page)).to_contain_text(attack)
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_have_text(log)


@pytest.mark.parametrize("anchor", ["#all", "#check-cppcoreguidelines-avoid-magic-numbers", "#log"])
def test_fits_a_phone(open_report, anchor):
    page = open_report(anchor=anchor, viewport={"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_readable_without_javascript(open_report):
    page = open_report(java_script_enabled=False)
    expect(warnings(page)).to_have_count(12)
    expect(page.locator("#log-text")).to_be_visible()
    expect(page.get_by_role("button")).to_have_count(0)


def test_readable_where_scripts_are_removed(browser):
    page = serve(browser, render(parse(LOG), LOG).rpartition("<script>")[0])
    expect(warnings(page)).to_have_count(12)
    page.close()


def test_results_are_not_drawn_while_they_load(browser):
    """Browsers can draw them again at every step, which took up to 12 seconds for 27,000 warnings."""
    page = serve(browser, render(parse(LOG), LOG).partition("</article>")[0])
    expect(page.locator("article")).to_have_count(1)
    expect(warnings(page)).to_have_count(0)
    page.close()


def test_log_without_warnings(open_report):
    page = open_report("make: Nothing to be done for 'all'.\n")
    expect(page.get_by_text("No results to show")).to_be_visible()
    choose(page, "Original log")
    expect(page.locator("#log-text")).to_contain_text("Nothing to be done")
