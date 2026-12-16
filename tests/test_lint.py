import json

from md_slides.deck import parse_deck
from md_slides.lint import (
    RULES, Limits, estimate_height, format_github, format_json, format_text, lint_deck,
)
from md_slides.markdown import MarkdownRenderer
from md_slides.render import BuildOptions


def rules(text, tmp_path=None, **kw):
    opts = BuildOptions(base_dir=tmp_path) if tmp_path else None
    return [i.rule for i in lint_deck(parse_deck(text), opts, **kw).issues]


def test_clean_deck_has_no_issues():
    result = lint_deck(parse_deck("---\ntitle: T\n---\n# Привет\nТекст\n---\n## Второй\n- a\n- b"))
    assert result.issues == []
    assert not result.fails("info")
    assert "замечаний нет" in format_text(result)


def test_unknown_meta_with_suggestion():
    issues = lint_deck(parse_deck("---\ntitel: X\npaginate: maybe\n---\n# A")).issues
    unknown = next(i for i in issues if i.rule == "unknown-meta")
    assert "title" in unknown.hint and unknown.line == 2
    assert any(i.rule == "bad-meta-value" and "paginate" in i.message for i in issues)


def test_bad_theme_and_aspect():
    issues = lint_deck(parse_deck("---\ntheme: drak\naspect: 21:9\n---\n# A")).issues
    msgs = [i.message for i in issues if i.rule == "bad-meta-value"]
    assert any("drak" in m for m in msgs) and any("21:9" in m for m in msgs)
    assert any("dark" in i.hint for i in issues)


def test_custom_theme_name_is_known(tmp_path):
    (tmp_path / "brand.css").write_text('[data-theme="brand"] { --bg: red; }', encoding="utf-8")
    found = rules("---\ntheme-file: brand.css\ntheme: brand\n---\n# A", tmp_path)
    assert "bad-meta-value" not in found
    assert "theme-incomplete" in found


def test_missing_theme_file(tmp_path):
    assert "theme-file" in rules("---\ntheme-file: nope.css\n---\n# A", tmp_path)


def test_unknown_directive_is_reported_with_line():
    text = "# A\n---\n## B\n<!-- clas: center -->\nтекст"
    issue = next(i for i in lint_deck(parse_deck(text)).issues if i.rule == "unknown-directive")
    assert issue.slide == 2 and issue.line == 4
    assert "class" in issue.hint


def test_plain_html_comment_without_colon_is_ignored():
    assert "unknown-directive" not in rules("# A\n<!-- todo -->")
    assert "unknown-directive" in rules("# A\n<!-- fragmets -->")


def test_bad_directive_values():
    found = rules("<!-- class: a;b -->\n<!-- background: url(javascript:x) -->\n<!-- fit: maybe -->\n# A")
    assert found.count("bad-directive-value") == 3


def test_titles_and_empty_slides():
    issues = lint_deck(parse_deck("# A\n---\nтекст без заголовка\n---\n# A\n---\nNote: только заметка")).issues
    by_rule = {i.rule: i for i in issues}
    assert by_rule["no-title"].slide == 2
    assert "слайде 1" in by_rule["duplicate-title"].message
    assert by_rule["empty-slide"].slide == 4


def test_images(tmp_path):
    (tmp_path / "ok.png").write_bytes(b"x")
    found = rules("# A\n![](ok.png)\n![схема](missing.png)\n![лого](https://e.com/a.png)", tmp_path)
    assert found.count("missing-image") == 1
    assert found.count("image-no-alt") == 1


def test_code_rules_and_limits():
    long_line = "x = " + "1 + " * 30
    block = "\n".join(f"line{i}" for i in range(20))
    text = f"# A\n```python\n{long_line}\n```\n---\n# B\n```\n{block}\n```"
    found = rules(text)
    assert "long-code-line" in found and "long-code-block" in found
    assert "long-code-block" not in rules(text, limits=Limits(max_code_lines=30))


def test_bullets_and_words():
    many = "\n".join(f"- {i}" for i in range(10))
    assert "too-many-bullets" in rules(f"# A\n{many}")
    words = " ".join(["слово"] * 120)
    assert "too-many-words" in rules(f"# A\n{words}")


def test_overflow_levels():
    medium = "\n".join(f"- пункт номер {i} с длинным текстом" for i in range(16))
    huge = "\n".join(f"- пункт {i}" for i in range(60))
    res = lint_deck(parse_deck(f"# A\n{medium}"), disabled={"too-many-bullets", "too-many-words"})
    (issue,) = res.issues
    assert issue.rule == "overflow" and issue.level == "warning" and "уменьшен" in issue.message
    off = lint_deck(parse_deck(f"<!-- fit: off -->\n# A\n{medium}")).issues
    assert any(i.rule == "overflow" and i.level == "error" and "обрежется" in i.message for i in off)
    deck_off = lint_deck(parse_deck(f"---\nfit: false\n---\n# A\n{medium}")).issues
    assert any(i.rule == "overflow" and i.level == "error" for i in deck_off)
    big = lint_deck(parse_deck(f"# A\n{huge}")).issues
    assert any(i.rule == "overflow" and i.level == "error" and "50%" in i.message for i in big)


def test_estimate_grows_with_content():
    r = MarkdownRenderer()
    small = estimate_height(r.render("# A\nтекст"), 1104)
    big = estimate_height(r.render("# A\n" + "\n".join(f"- {i}" for i in range(10))), 1104)
    assert 0 < small < big


def test_lint_disable_directive_and_global_disable():
    text = "<!-- lint-disable: no-title, too-many-words -->\n" + " ".join(["слово"] * 120)
    assert rules(text) == []
    assert "no-title" not in rules("текст", disabled={"no-title"})
    assert "unknown-directive" in rules("<!-- lint-disable: no-such-rule -->\n# A")


def test_fail_on_levels():
    res = lint_deck(parse_deck("текст"))  # только info: no-title
    assert not res.fails("warning")
    assert res.fails("info")
    assert not res.fails("never")


def test_formats():
    res = lint_deck(parse_deck("---\ntitel: x\n---\n# A\n![](a.png)"), source_name="talk.md")
    data = json.loads(format_json(res))
    assert data["summary"]["error"] == 1 and data["slides"] == 1
    assert {i["rule"] for i in data["issues"]} >= {"unknown-meta", "missing-image"}
    gh = format_github(res)
    assert "::error file=talk.md,line=5,title=md-slides missing-image::" in gh
    text = format_text(res)
    assert "talk.md:5 [слайд 1] ✗ картинка не найдена" in text
    assert "Ошибок: 1" in text


def test_text_hides_info_unless_verbose():
    res = lint_deck(parse_deck("текст"))
    assert "no-title" not in format_text(res, min_level="warning")
    assert "no-title" in format_text(res, min_level="info")


def test_every_rule_documented():
    for name, (level, desc) in RULES.items():
        assert level in ("error", "warning", "info") and desc


def test_code_issue_points_to_exact_line():
    text = "# A\n\n```\nshort\n" + "y" * 100 + "\n```"
    (issue,) = lint_deck(parse_deck(text)).issues
    assert issue.rule == "long-code-line" and issue.line == 5


def test_line_numbers_follow_front_matter():
    res = lint_deck(parse_deck("---\ntitle: T\n---\n\n# A\n---\n\n\nтекст"))
    (issue,) = res.issues
    assert issue.line == 9


def test_longer_fence_content_is_not_linted_as_text():
    text = "# A\n````markdown\n```python\nprint(1)\n```\n<!-- clas: x -->\n![](missing.png)\n- a\n````"
    assert rules(text) == []


def test_code_block_lines_are_exact():
    big = "\n".join(f"y{i}" for i in range(20))
    text = (
        "# A\nТекст с x = 1 внутри\n\n```\nx = 1\n```\n\n```\nx = 1\n" + big + "\n```\n"
        "Note: в заметках ```длинный``` код не проверяется\n```\n" + "z" * 200 + "\n```"
    )
    issues = lint_deck(parse_deck(text)).issues
    (block,) = [i for i in issues if i.rule == "long-code-block"]
    assert block.line == 8
    assert not [i for i in issues if i.rule == "long-code-line"]


def test_meta_issues_point_to_their_lines():
    issues = lint_deck(parse_deck("---\ntitle: T\nthme: x\naspect: 21:9\n---\n# A")).issues
    lines = {i.rule: i.line for i in issues}
    assert lines == {"unknown-meta": 3, "bad-meta-value": 4}
