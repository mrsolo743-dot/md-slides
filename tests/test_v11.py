"""Сборка, CLI и сервер: возможности v1.1 (темы, автоподгонка, lint, номера строк)."""

import json
import os
import re

import pytest

from md_slides.cli import main
from md_slides.deck import parse_deck
from md_slides.render import BuildError, BuildOptions, build_html
from md_slides.server import PreviewState
from md_slides.watch import FileWatcher

BRAND = '[data-theme="brand"] { --bg: #000; --accent: #e4572e; }\n'


def config_of(page):
    raw = re.search(r'id="md-slides-config">(.*?)</script>', page, re.S).group(1)
    return json.loads(raw)


def bump(path, text):
    path.write_text(text, encoding="utf-8")
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


# ------------------------------------------------------------------ deck
def test_slide_line_numbers_and_locate():
    deck = parse_deck("---\ntitle: T\n---\n\n# A\n---\n<!-- class: x -->\n\n## B\n![](img.png)")
    a, b = deck.slides
    assert (a.line, b.line) == (5, 7)
    assert b.locate("(img.png") == 10
    assert b.locate("нет такого") == b.line


def test_new_directives_are_not_rendered_as_text():
    deck = parse_deck("<!-- fit: off -->\n<!-- lint-disable: no-title -->\nтекст")
    assert deck.slides[0].directives == {"fit": "off", "lint-disable": "no-title"}
    assert "lint-disable" not in build_html(deck).split("<main")[1].split("</main>")[0]


# ------------------------------------------------------------------ render
def test_content_wrapper_and_fit_attributes():
    page = build_html(parse_deck("# A\n---\n<!-- fit: off -->\n# B\n---\n<!-- fit: on -->\n# C"))
    assert page.count('<div class="slide-content">') == 3
    assert 'data-fit="off"' in page and 'data-fit="on"' in page
    assert config_of(page)["fit"] is True
    assert config_of(build_html(parse_deck("---\nfit: no\n---\n# A")))["fit"] is False


def test_bad_fit_values():
    with pytest.raises(BuildError, match="fit"):
        build_html(parse_deck("---\nfit: maybe\n---\n# A"))
    opts = BuildOptions()
    build_html(parse_deck("<!-- fit: sometimes -->\n# A"), opts)
    assert any("fit" in w for w in opts.warnings)


def test_theme_file_option(tmp_path):
    css = tmp_path / "brand.css"
    css.write_text(BRAND + "/* </style><script>alert(1)</script> */", encoding="utf-8")
    opts = BuildOptions(theme_file=css)
    page = build_html(parse_deck("# A"), opts)
    assert 'data-theme="brand"' in page  # тема из файла становится темой по умолчанию
    assert config_of(page)["themes"] == ["light", "dark", "terminal", "sepia", "brand"]
    assert "--accent: #e4572e" in page
    assert "</style><script>" not in page
    assert any("не заданы" in w for w in opts.warnings)
    # явная тема важнее
    assert 'data-theme="dark"' in build_html(parse_deck("# A"), BuildOptions(theme_file=css, theme="dark"))


def test_theme_file_from_front_matter(tmp_path):
    (tmp_path / "themes").mkdir()
    (tmp_path / "themes" / "brand.css").write_text(BRAND, encoding="utf-8")
    deck = parse_deck("---\ntheme-file: themes/brand.css\n---\n# A")
    page = build_html(deck, BuildOptions(base_dir=tmp_path))
    assert 'data-theme="brand"' in page
    with pytest.raises(BuildError, match="не найден"):
        build_html(deck, BuildOptions(base_dir=tmp_path / "themes"))


def test_theme_file_errors_become_build_errors(tmp_path):
    bad = tmp_path / "bad.css"
    bad.write_text(".slide { color: red }", encoding="utf-8")
    with pytest.raises(BuildError, match="нет ни одной темы"):
        build_html(parse_deck("# A"), BuildOptions(theme_file=bad))


# ------------------------------------------------------------------ watcher / server
def test_watcher_follows_extra_files(tmp_path):
    src, css = tmp_path / "a.md", tmp_path / "t.css"
    src.write_text("# A", encoding="utf-8")
    css.write_text(BRAND, encoding="utf-8")
    calls = []
    w = FileWatcher(src, lambda: calls.append(1), interval=0, extra=lambda: [css])
    assert w.check() is False
    bump(css, BRAND + "/* v2 */")
    assert w.check() is True
    assert calls == [1]


def test_watcher_extra_errors_are_ignored(tmp_path):
    src = tmp_path / "a.md"
    src.write_text("# A", encoding="utf-8")

    def broken():
        raise ValueError("boom")

    w = FileWatcher(src, lambda: None, interval=0, extra=broken)
    assert w.check() is False


def test_preview_state_tracks_theme_file(tmp_path):
    src = tmp_path / "a.md"
    src.write_text("---\ntheme-file: brand.css\n---\n# A", encoding="utf-8")
    (tmp_path / "brand.css").write_text(BRAND, encoding="utf-8")
    state = PreviewState(src)
    assert state.watched == [tmp_path / "brand.css"]
    assert 'data-theme="brand"' in state.snapshot()[1]


# ------------------------------------------------------------------ CLI
def test_cli_build_with_theme_file(tmp_path, capsys):
    src = tmp_path / "a.md"
    src.write_text("# A", encoding="utf-8")
    css = tmp_path / "brand.css"
    css.write_text(BRAND, encoding="utf-8")
    assert main(["build", str(src), "--theme-file", str(css)]) == 0
    assert 'data-theme="brand"' in (tmp_path / "a.html").read_text(encoding="utf-8")
    assert "не заданы" in capsys.readouterr().err


def test_cli_theme_new_and_check(tmp_path, capsys):
    css = tmp_path / "Corp.css"
    assert main(["theme", "new", str(css), "--from", "terminal"]) == 0
    assert '[data-theme="corp"]' in css.read_text(encoding="utf-8")
    assert main(["theme", "new", str(css)]) == 1  # уже есть
    assert main(["theme", "new", str(css), "--force", "--name", "corp2"]) == 0
    assert main(["theme", "check", str(css)]) == 0
    assert "все 17 переменных" in capsys.readouterr().out

    partial = tmp_path / "p.css"
    partial.write_text(BRAND, encoding="utf-8")
    assert main(["theme", "check", str(partial)]) == 0
    assert main(["theme", "check", str(partial), "--strict"]) == 1
    assert main(["theme", "check", str(tmp_path / "none.css")]) == 1
    assert main(["theme", "new", str(tmp_path / "x.css"), "--name", "Bad Name"]) == 1


def test_cli_lint_exit_codes_and_formats(tmp_path, capsys):
    src = tmp_path / "talk.md"
    src.write_text("---\ntitel: x\n---\n# A\n![](nope.png)\n---\nбез заголовка", encoding="utf-8")
    assert main(["lint", str(src)]) == 1  # missing-image — ошибка
    out = capsys.readouterr().out
    assert "картинка не найдена" in out and "no-title" not in out
    assert main(["lint", str(src), "--disable", "missing-image"]) == 0
    capsys.readouterr()
    assert main(["lint", str(src), "--disable", "missing-image", "--fail-on", "warning"]) == 1
    assert main(["lint", str(src), "--fail-on", "never", "-v"]) == 0
    assert "no-title" in capsys.readouterr().out
    assert main(["lint", str(src), "--format", "json", "--fail-on", "never"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["error"] == 1
    assert main(["lint", str(src), "--format", "github", "--fail-on", "never"]) == 0
    assert "::error file=" in capsys.readouterr().out


def test_cli_lint_misc(tmp_path, capsys):
    assert main(["lint", "--list-rules"]) == 0
    assert "overflow" in capsys.readouterr().out
    assert main(["lint"]) == 2
    assert main(["lint", str(tmp_path / "none.md")]) == 2
    src = tmp_path / "a.md"
    src.write_text("# A", encoding="utf-8")
    assert main(["lint", str(src), "--disable", "nope"]) == 2
    assert "неизвестные правила" in capsys.readouterr().err
    assert main(["lint", str(src)]) == 0
    assert "замечаний нет" in capsys.readouterr().out


def test_examples_are_lint_clean():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    for name in ("examples/demo.md", "md_slides/assets/example.md"):
        assert main(["lint", str(root / name), "--fail-on", "warning"]) == 0, name
