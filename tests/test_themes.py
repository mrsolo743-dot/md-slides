import pytest

from md_slides.themes import (
    BUILTIN_THEMES, THEME_VARIABLES, ThemeError, builtin_variables, load_theme_file,
    new_theme_css, parse_theme_css, safe_inline_css,
)


def test_builtin_themes_define_all_variables():
    for name in BUILTIN_THEMES:
        values = builtin_variables(name)
        assert set(THEME_VARIABLES) <= set(values), name


def test_parse_names_and_variables():
    tf = parse_theme_css("""
    /* комментарий [data-theme="ghost"] */
    [data-theme="a"], [data-theme='b'] { --bg: #000; --fg: #fff; }
    [data-theme="a"] .slide h1 { color: red; --not-a-theme-var: 1; }
    @media (min-width: 10px) { [data-theme=c] { --accent: red } }
    """)
    assert tf.names == ["a", "b", "c"]
    assert tf.variables["a"] == {"--bg": "#000", "--fg": "#fff"}
    assert tf.variables["c"] == {"--accent": "red"}
    assert "--accent" in tf.missing("a")
    assert any("не заданы" in w for w in tf.warnings)


def test_no_theme_selector_is_error():
    with pytest.raises(ThemeError, match="нет ни одной темы"):
        parse_theme_css(".slide { color: red }")


@pytest.mark.parametrize("css,msg", [
    ('[data-theme="a"] { --bg: red;', "не закрыта"),
    ('[data-theme="a"] { --bg: red; }}', "лишняя"),
    ('[data-theme="Bad_Name"] { --bg: red; }', "недопустимое имя"),
])
def test_broken_css(css, msg):
    with pytest.raises(ThemeError, match=msg):
        parse_theme_css(css)


def test_override_builtin_and_external_warnings():
    tf = parse_theme_css('@import url("https://x/y.css");\n[data-theme="dark"] { --accent: red; }')
    assert tf.names == ["dark"]
    assert any("переопределяет" in w for w in tf.warnings)
    assert any("внешние ресурсы" in w for w in tf.warnings)
    assert not any("не заданы" in w for w in tf.warnings)  # для встроенной недостающее не важно


def test_new_theme_template_roundtrip(tmp_path):
    css = new_theme_css("brand", "sepia")
    path = tmp_path / "brand.css"
    path.write_text(css, encoding="utf-8")
    tf = load_theme_file(path)
    assert tf.names == ["brand"]
    assert tf.missing("brand") == []
    assert tf.variables["brand"]["--accent"] == builtin_variables("sepia")["--accent"]
    assert "--theme-file brand.css" in css


def test_new_theme_validates_name_and_base():
    with pytest.raises(ThemeError):
        new_theme_css("Плохое имя")
    with pytest.raises(ThemeError):
        new_theme_css("ok", "neon")


def test_load_missing_and_non_utf8(tmp_path):
    with pytest.raises(ThemeError, match="не найден"):
        load_theme_file(tmp_path / "nope.css")
    bad = tmp_path / "bad.css"
    bad.write_bytes("[data-theme=\"a\"] { --bg: red } /* тест */".encode("cp1251"))
    with pytest.raises(ThemeError, match="UTF-8"):
        load_theme_file(bad)


def test_safe_inline_css():
    assert "</style" not in safe_inline_css("a::after { content: '</style><script>' }")
