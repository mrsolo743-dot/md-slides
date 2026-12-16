"""Браузерные проверки возможностей v1.1: автоподгонка, окно докладчика, свои темы."""

import pytest

from md_slides.deck import parse_deck
from md_slides.render import BuildOptions, build_html

sync_api = pytest.importorskip("playwright.sync_api")

LONG_LIST = "\n".join(f"- пункт номер {i} с достаточно длинным текстом" for i in range(1, 17))

DECK = f"""---
title: Подгонка
---
# Обычный слайд
Немного текста
---
## Длинный список
{LONG_LIST}
---
<!-- fit: off -->
## Без подгонки
{LONG_LIST}
---
<!-- class: center -->
<!-- fragments -->
## По центру
- a
- b
Note: заметка третьего
"""

BRAND = """
[data-theme="brand"] {
  --bg: #101010; --slide-bg: #fafafa; --fg: #111111; --accent: rgb(228, 87, 46);
}
"""


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # браузер не скачан
            pytest.skip(f"Chromium недоступен: {exc}")
        yield b
        b.close()


def _watch_errors(pg, errors):
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)


@pytest.fixture
def context(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    errors = []
    ctx.errors = errors
    ctx.on("page", lambda pg: _watch_errors(pg, errors))
    yield ctx
    ctx.close()
    assert errors == [], errors


def open_deck(context, tmp_path, text, name="deck.html", **opts):
    path = tmp_path / name
    path.write_text(build_html(parse_deck(text), BuildOptions(**opts)), encoding="utf-8")
    pg = context.new_page()
    pg.goto(path.as_uri())
    return pg


# ------------------------------------------------------------------ автоподгонка
def test_long_slide_is_scaled_to_fit(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    assert pg.evaluate("mdSlides.scaleOf(0)") == 1
    scale = pg.evaluate("mdSlides.scaleOf(1)")
    assert 0.5 <= scale < 1
    pg.keyboard.press("ArrowRight")
    slide = pg.locator(".slide.active").bounding_box()
    last = pg.locator(".slide.active li").last.bounding_box()
    # последний пункт виден целиком внутри слайда
    assert last["y"] + last["height"] <= slide["y"] + slide["height"] + 1


def test_fit_off_directive_and_front_matter(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    assert pg.evaluate("mdSlides.scaleOf(2)") == 1
    assert pg.get_attribute(".stage > .slide >> nth=2", "data-fit") == "off"
    pg2 = open_deck(context, tmp_path, DECK.replace("title: Подгонка", "title: Подгонка\nfit: false"), "nofit.html")
    assert pg2.evaluate("mdSlides.scaleOf(1)") == 1


def test_scaled_slide_in_overview_and_print(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    pg.keyboard.press("o")
    thumb_style = pg.locator(".thumb >> nth=1").locator(".slide-content").get_attribute("style")
    assert "scale(" in thumb_style  # миниатюра повторяет подгонку
    pg.keyboard.press("Escape")
    pg.emulate_media(media="print")
    assert pg.evaluate("mdSlides.scaleOf(1)") < 1


# ------------------------------------------------------------------ окно докладчика
def test_speaker_window_syncs_both_ways(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    with pg.expect_popup() as info:
        pg.keyboard.press("s")
    sp = info.value
    sp.wait_for_load_state()
    assert sp.evaluate("mdSlides.speaker") is True
    assert "speaker" in sp.get_attribute("body", "class")
    assert sp.is_visible(".presenter-ui")
    sp.wait_for_function("document.getElementById('pres-status').textContent.includes('подключено')")

    # докладчик листает — зал следует
    sp.keyboard.press("ArrowRight")
    pg.wait_for_function("mdSlides.current === 1")
    sp.keyboard.press("End")
    pg.wait_for_function("mdSlides.current === 3")
    assert "заметка третьего" in sp.inner_text(".pres-notes")

    # фрагменты синхронизируются тоже
    sp.keyboard.press("Home")
    pg.wait_for_function("mdSlides.current === 0")
    pg.keyboard.press("End")
    sp.wait_for_function("mdSlides.current === 3")
    sp.wait_for_function("mdSlides.visibleFragments === 2")
    pg.keyboard.press("ArrowLeft")
    sp.wait_for_function("mdSlides.visibleFragments === 1")

    # затемнение с пульта докладчика гасит зал, но не сам пульт
    sp.keyboard.press("b")
    pg.wait_for_function("document.body.classList.contains('blackout')")
    assert "экран затемнён" in sp.inner_text("#pres-status")
    assert sp.locator(".viewport").evaluate("e => getComputedStyle(e).visibility") == "visible"
    assert pg.locator(".viewport").evaluate("e => getComputedStyle(e).visibility") == "hidden"
    sp.keyboard.press("b")
    pg.wait_for_function("!document.body.classList.contains('blackout')")


def test_speaker_opens_on_current_slide(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    pg.keyboard.press("ArrowRight")
    pg.keyboard.press("ArrowRight")
    with pg.expect_popup() as info:
        pg.keyboard.press("s")
    sp = info.value
    sp.wait_for_function("mdSlides.current === 2")
    assert "?speaker" in sp.url


def test_blocked_popup_shows_toast(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    pg.evaluate("window.open = () => null")
    pg.keyboard.press("s")
    assert "заблокировал" in pg.inner_text(".toast")
    assert pg.is_visible(".toast")


def test_help_lists_speaker_key(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    pg.keyboard.press("?")
    assert "Окно докладчика" in pg.inner_text("#help")


# ------------------------------------------------------------------ свои темы
def test_custom_theme_applied_and_in_cycle(context, tmp_path):
    css = tmp_path / "brand.css"
    css.write_text(BRAND, encoding="utf-8")
    pg = open_deck(context, tmp_path, "# A\n**акцент**", theme_file=css)
    assert pg.get_attribute("body", "data-theme") == "brand"
    color = pg.locator(".slide.active strong").evaluate("e => getComputedStyle(e).color")
    assert color == "rgb(228, 87, 46)"
    # незаданные переменные берутся из light
    kw = pg.evaluate("getComputedStyle(document.body).getPropertyValue('--tok-keyword').trim()")
    assert kw == "#a626a4"
    pg.keyboard.press("t")
    assert pg.get_attribute("body", "data-theme") == "light"  # brand — последняя в списке
    themes = pg.evaluate("JSON.parse(document.getElementById('md-slides-config').textContent).themes")
    assert themes[-1] == "brand"


def test_scale_never_below_minimum(context, tmp_path):
    huge = "\n".join(f"- строка {i}" for i in range(80))
    pg = open_deck(context, tmp_path, f"# Огромный\n{huge}")
    assert pg.evaluate("mdSlides.scaleOf(0)") == 0.5


def test_fit_uses_available_height(context, tmp_path):
    para = "Длинный абзац текста для проверки переносов строк на слайде. " * 14
    pg = open_deck(context, tmp_path, f"## Абзацы\n{para}\n\n{para}")
    scale = pg.evaluate("mdSlides.scaleOf(0)")
    assert 0.5 < scale < 1
    fill = pg.evaluate("""() => {
        const s = document.querySelector('.slide.active'), cs = getComputedStyle(s);
        const avail = s.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
        const kids = Array.from(s.querySelector('.slide-content').children);
        const top = s.getBoundingClientRect().top, sc = s.getBoundingClientRect().height / s.clientHeight;
        const bottom = Math.max(...kids.map(k => k.getBoundingClientRect().bottom));
        return ((bottom - top) / sc - parseFloat(cs.paddingTop)) / avail;
    }""")
    assert 0.85 < fill <= 1.01  # подгонка не оставляет большой пустоты снизу


def test_theme_switch_refits(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    expected = pg.evaluate("mdSlides.scaleOf(1)")
    # «портим» подгонку и проверяем, что смена темы пересчитывает её заново
    pg.evaluate("document.querySelectorAll('.stage > .slide')[1].dataset.scale = '0.99'")
    pg.keyboard.press("t")
    assert pg.evaluate("mdSlides.scaleOf(1)") == expected


def test_speaker_title_kept_after_navigation(context, tmp_path):
    pg = open_deck(context, tmp_path, DECK)
    with pg.expect_popup() as info:
        pg.keyboard.press("s")
    sp = info.value
    sp.wait_for_load_state()
    sp.keyboard.press("ArrowRight")
    assert sp.title().startswith("Докладчик — ")
    assert not pg.title().startswith("Докладчик")


def test_audience_ignores_messages_from_its_opener(context, tmp_path):
    # презентацию открыла чужая страница (портал): её сообщения не должны листать слайды
    path = tmp_path / "deck.html"
    path.write_text(build_html(parse_deck(DECK)), encoding="utf-8")
    portal_file = tmp_path / "portal.html"
    portal_file.write_text("<!doctype html><title>portal</title>", encoding="utf-8")
    portal = context.new_page()
    portal.goto(portal_file.as_uri())
    with portal.expect_popup() as info:
        portal.evaluate(f"window.w = window.open({path.as_uri()!r})")
    deck = info.value
    deck.wait_for_load_state()
    portal.evaluate("""() => window.w.postMessage({type: 'md-slides', kind: 'state', from: 'x', seq: 1,
        deck: 'Подгонка', index: 2, fragments: 0, blackout: true}, '*')""")
    deck.wait_for_timeout(200)
    assert deck.evaluate("mdSlides.current") == 0
    assert "blackout" not in (deck.get_attribute("body", "class") or "")
