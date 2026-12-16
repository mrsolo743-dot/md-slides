"""Темы оформления: встроенные и пользовательские CSS-файлы.

Тема — это набор CSS-переменных на селекторе ``[data-theme="имя"]``.
Пользовательский файл может объявить одну или несколько тем::

    [data-theme="brand"] {
      --bg: #f2f4f8; --slide-bg: #fff; --fg: #111; --accent: #e4572e;
      ...
    }
    [data-theme="brand"] .slide h1 { text-transform: uppercase; }

Переменные, которые тема не задала, берутся из светлой темы (она же —
значения по умолчанию на ``:root``), поэтому неполная тема не ломает слайды,
а ``md-slides theme check`` и ``md-slides lint`` подскажут, чего не хватает.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Optional

BUILTIN_THEMES = ("light", "dark", "terminal", "sepia")

# Переменные, которые должна задать полноценная тема, с пояснениями для шаблона.
THEME_VARIABLES: dict[str, str] = {
    "--bg": "фон страницы вокруг слайда",
    "--slide-bg": "фон слайда",
    "--fg": "основной цвет текста",
    "--muted": "второстепенный текст: колонтитул, подписи, h4–h6",
    "--accent": "акцент: заголовки h2, ссылки, жирный, прогресс-бар",
    "--code-bg": "фон блоков кода и шапки таблиц",
    "--code-fg": "текст в блоках кода",
    "--border": "рамки таблиц, кода, панелей",
    "--quote": "полоса слева у цитат",
    "--tok-keyword": "подсветка: ключевые слова",
    "--tok-string": "подсветка: строки",
    "--tok-comment": "подсветка: комментарии",
    "--tok-number": "подсветка: числа",
    "--tok-builtin": "подсветка: встроенные функции и типы",
    "--tok-function": "подсветка: имена функций",
    "--tok-decorator": "подсветка: декораторы",
    "--tok-variable": "подсветка: переменные ($var в Bash)",
}
OPTIONAL_VARIABLES = {"--font": "основной шрифт", "--mono": "моноширинный шрифт"}

THEME_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
_THEME_SELECTOR_RE = re.compile(r"\[\s*data-theme\s*=\s*[\"']?([\w-]+)[\"']?\s*\]")
_VAR_DECL_RE = re.compile(r"(--[\w-]+)\s*:\s*([^;}]+)")
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)


class ThemeError(ValueError):
    """Ошибка в файле темы, понятная пользователю."""


@dataclass
class ThemeFile:
    path: Path
    css: str
    names: list[str]
    variables: dict[str, dict[str, str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def missing(self, name: str) -> list[str]:
        defined = self.variables.get(name, {})
        return [v for v in THEME_VARIABLES if v not in defined]


def _top_level_blocks(css: str):
    """Даёт пары (селектор, тело) для блоков верхнего уровня и внутри @media.

    Простой разбор по фигурным скобкам: для объявлений переменных этого
    достаточно, полноценный CSS-парсер здесь не нужен.
    """
    css = _COMMENT_RE.sub("", css)
    depth = 0
    start = 0
    selector_start = 0
    for i, ch in enumerate(css):
        if ch == "{":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                raise ThemeError("лишняя закрывающая скобка «}»")
            if depth == 0:
                selector = css[selector_start:start - 1].rsplit(";", 1)[-1].strip()
                inner = css[start:i]
                if selector.startswith("@"):
                    yield from _top_level_blocks(inner)
                else:
                    yield selector, inner
                selector_start = i + 1
    if depth != 0:
        raise ThemeError("не закрыта фигурная скобка «{»")


def parse_theme_css(css: str, path: Optional[Path] = None) -> ThemeFile:
    """Находит темы в CSS и переменные каждой из них."""
    names: list[str] = []
    variables: dict[str, dict[str, str]] = {}
    warnings: list[str] = []
    for selector, inner in _top_level_blocks(css):
        found = _THEME_SELECTOR_RE.findall(selector)
        for name in found:
            if name not in names:
                names.append(name)
        # переменные считаем только у «чистого» селектора темы, без потомков
        for part in selector.split(","):
            part = part.strip()
            m = _THEME_SELECTOR_RE.fullmatch(part)
            if not m:
                continue
            decls = variables.setdefault(m.group(1), {})
            for var, value in _VAR_DECL_RE.findall(inner):
                decls[var] = value.strip()
    if not names:
        raise ThemeError('в файле нет ни одной темы: ожидается селектор вида [data-theme="имя"]')
    for name in names:
        if not THEME_NAME_RE.match(name):
            raise ThemeError(f"недопустимое имя темы {name!r}: латиница в нижнем регистре, цифры и дефис")
    tf = ThemeFile(path=path or Path("<css>"), css=css, names=names, variables=variables, warnings=warnings)
    if re.search(r"@import\b|url\(\s*[\"']?(?:https?:)?//", _COMMENT_RE.sub("", css), re.I):
        warnings.append("тема загружает внешние ресурсы (@import или url(http…)) — без интернета они не появятся")
    for name in names:
        if name in BUILTIN_THEMES:
            warnings.append(f"тема {name!r} переопределяет встроенную")
        missing = tf.missing(name)
        if missing and name not in BUILTIN_THEMES:
            warnings.append(
                f"в теме {name!r} не заданы {len(missing)} перем.: {', '.join(missing[:5])}"
                + (" …" if len(missing) > 5 else "") + " (берутся из light)"
            )
    return tf


def load_theme_file(path: Path) -> ThemeFile:
    path = Path(path)
    if not path.is_file():
        raise ThemeError(f"файл темы не найден: {path}")
    try:
        css = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ThemeError(f"файл темы не в UTF-8: {path}") from exc
    return parse_theme_css(css, path)


def safe_inline_css(css: str) -> str:
    """CSS для вставки в <style>: последовательность «</» не должна закрыть тег."""
    return css.replace("</", "<\\/")


def builtin_variables(theme: str) -> dict[str, str]:
    """Значения переменных встроенной темы (из style.css)."""
    css = resources.files("md_slides").joinpath("assets", "style.css").read_text(encoding="utf-8")
    tf = parse_theme_css(css)
    if theme not in BUILTIN_THEMES:
        raise ThemeError(f"неизвестная встроенная тема {theme!r}; доступны: {', '.join(BUILTIN_THEMES)}")
    return tf.variables.get(theme, {})


def new_theme_css(name: str, base: str = "light") -> str:
    """Шаблон пользовательской темы на основе встроенной."""
    if not THEME_NAME_RE.match(name):
        raise ThemeError(f"недопустимое имя темы {name!r}: латиница в нижнем регистре, цифры и дефис")
    values = builtin_variables(base)
    width = max(len(v) for v in THEME_VARIABLES) + 1
    lines = [
        f"/* Тема «{name}» для md-slides (основа: {base}).",
        " *",
        f" * Подключение:  md-slides build talk.md --theme-file {name}.css",
        f" * или во front matter:  theme-file: {name}.css",
        " * Проверка:     md-slides theme check " + f"{name}.css",
        " */",
        "",
        f'[data-theme="{name}"] {{',
    ]
    for var, hint in THEME_VARIABLES.items():
        value = values.get(var, "#000")
        lines.append(f"  {(var + ':').ljust(width)} {value};".ljust(width + 28) + f" /* {hint} */")
    font = values.get("--font")
    if font:
        lines.append(f"  {'--font:'.ljust(width)} {font};")
    else:
        lines.append(f"  /* {'--font:'.ljust(width)} Georgia, serif;   — свой шрифт */")
    lines += [
        "}",
        "",
        "/* Можно стилизовать и отдельные элементы, но только внутри своей темы: */",
        f'[data-theme="{name}"] .slide h2 {{ letter-spacing: 0; }}',
        "",
    ]
    return "\n".join(lines)
