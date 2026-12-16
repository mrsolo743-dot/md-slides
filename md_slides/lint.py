"""Проверка презентации до показа: `md-slides lint talk.md`.

Линтер не открывает браузер, поэтому высоту слайда он *оценивает*: рендерит
Markdown тем же парсером, что и сборка, и складывает высоты блоков по
размерам шрифтов из style.css. Оценка грубая (±15 %), но надёжно находит
слайды, которые в браузере будут уменьшены автоподгонкой или обрежутся.
"""

from __future__ import annotations

import difflib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable, Optional

from .deck import _DIRECTIVE_RE, _FENCE_RE, _NOTE_RE, KNOWN_DIRECTIVES, KNOWN_META, Deck, Slide
from .markdown import MarkdownRenderer
from .render import _SAFE_CLASS, _SAFE_CSS_VALUE, _FALSE, _TRUE, ASPECTS, BuildOptions, theme_file_path
from .themes import BUILTIN_THEMES, ThemeError, load_theme_file

LEVELS = ("error", "warning", "info")
LEVEL_RANK = {"error": 3, "warning": 2, "info": 1, "never": 99}

# имя правила → (уровень, описание)
RULES: dict[str, tuple[str, str]] = {
    "unknown-meta": ("warning", "неизвестный ключ во front matter (опечатка?)"),
    "bad-meta-value": ("error", "недопустимое значение theme / aspect / paginate / fit"),
    "theme-file": ("error", "файл темы не найден или в нём нет тем"),
    "theme-incomplete": ("warning", "в пользовательской теме заданы не все переменные"),
    "unknown-directive": ("warning", "комментарий похож на директиву, но директивы с таким именем нет — он появится на слайде как текст"),
    "bad-directive-value": ("error", "недопустимое значение директивы class / background / color / id / fit"),
    "empty-slide": ("warning", "на слайде нет содержимого"),
    "no-title": ("info", "у слайда нет заголовка — в обзоре и переходе по G он будет «Слайд N»"),
    "duplicate-title": ("info", "одинаковые заголовки у разных слайдов"),
    "overflow": ("warning", "содержимое не помещается: автоподгонка уменьшит текст или он обрежется"),
    "too-many-bullets": ("warning", "слишком много пунктов списка на одном слайде"),
    "too-many-words": ("warning", "слишком много текста на одном слайде"),
    "long-code-line": ("warning", "строка кода длиннее, чем помещается по ширине"),
    "long-code-block": ("warning", "блок кода выше слайда — появится прокрутка"),
    "missing-image": ("error", "локальная картинка не найдена"),
    "image-no-alt": ("warning", "у картинки нет альтернативного текста"),
}

# Размеры из style.css (px). Изменили стили — поправьте и здесь.
_PADDING_X, _PADDING_Y = 88, 64
_FONT = 30
_LH = 1.45
_CHAR_W = 0.56        # средняя ширина символа пропорционального шрифта, доля от кегля
_MONO_W = 0.6         # ширина символа моноширинного шрифта
_HEADINGS = {"h1": 64, "h2": 50, "h3": 38, "h4": 32, "h5": 32, "h6": 32}
_CODE_FONT, _CODE_LH, _CODE_PAD, _CODE_MAX = 22, 1.5, 22, 520
_TABLE_FONT = 26
_IMG_H = 400
MIN_FIT = 0.5         # минимальный масштаб автоподгонки (как в app.js)

_IMG_MD_RE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_EXTERNAL_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.I)


@dataclass
class Limits:
    max_bullets: int = 8
    max_words: int = 90
    max_code_line: int = 80
    max_code_lines: int = 15


@dataclass
class Issue:
    rule: str
    level: str
    message: str
    slide: Optional[int] = None   # номер слайда с 1
    line: Optional[int] = None    # строка исходного файла
    hint: str = ""

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}


@dataclass
class LintResult:
    source: str
    slides: int
    issues: list[Issue] = field(default_factory=list)
    estimates: dict[int, float] = field(default_factory=dict)  # номер слайда → доля высоты

    def count(self, level: str) -> int:
        return sum(1 for i in self.issues if i.level == level)

    def fails(self, fail_on: str) -> bool:
        threshold = LEVEL_RANK[fail_on]
        return any(LEVEL_RANK[i.level] >= threshold for i in self.issues)


# ------------------------------------------------------------------ оценка высоты
class _BlockCollector(HTMLParser):
    """Собирает блоки отрендеренного слайда: (тег, глубина списка, текст)."""

    BLOCKS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "tr", "img", "hr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[list] = []   # [tag, list_depth, quote_depth, text]
        self._open: list[list] = []
        self.list_depth = 0
        self.quote_depth = 0
        self.lists = 0                 # число списков верхнего уровня
        self.tables = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("ul", "ol"):
            if self.list_depth == 0:
                self.lists += 1
            self.list_depth += 1
        elif tag == "blockquote":
            self.quote_depth += 1
        elif tag == "table":
            self.tables += 1
        if tag in self.BLOCKS:
            block = [tag, self.list_depth, self.quote_depth, ""]
            self.blocks.append(block)
            if tag not in ("img", "hr"):
                self._open.append(block)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in ("ul", "ol"):
            self.list_depth -= 1
        elif tag == "blockquote":
            self.quote_depth -= 1
        if tag in self.BLOCKS and self._open and self._open[-1][0] == tag:
            self._open.pop()

    def handle_data(self, data):
        if self._open:
            self._open[-1][3] += data


def _text_height(text: str, font: float, width: float, lh: float = _LH, char_w: float = _CHAR_W) -> float:
    lines = 0
    per_line = max(1, int(width / (font * char_w)))
    for part in (text.strip() or " ").split("\n"):
        lines += max(1, math.ceil(len(part) / per_line))
    return lines * font * lh


def estimate_height(html_text: str, width: float) -> float:
    """Оценка высоты содержимого слайда в пикселях."""
    c = _BlockCollector()
    c.feed(html_text)
    total = 0.0
    for tag, depth, quote, text in c.blocks:
        w = width - quote * 40
        if tag in _HEADINGS:
            fs = _HEADINGS[tag]
            total += _text_height(text, fs, w, 1.15) + fs * 0.5
        elif tag == "p":
            total += _text_height(text, _FONT, w) + _FONT * 0.7
        elif tag == "li":
            fs = _FONT * (0.9 ** max(0, depth - 1))
            total += _text_height(text, fs, w - depth * 1.3 * _FONT) + fs * 0.2
        elif tag == "pre":
            lines = text.rstrip("\n").count("\n") + 1
            total += min(lines * _CODE_FONT * _CODE_LH + 2 * _CODE_PAD, _CODE_MAX) + _FONT * 0.7
        elif tag == "tr":
            total += _TABLE_FONT * _LH + _TABLE_FONT * 0.7
        elif tag == "img":
            total += _IMG_H
        elif tag == "hr":
            total += 2 + _FONT * 1.2
    total += (c.lists + c.tables) * _FONT * 0.7
    return total


# ------------------------------------------------------------------ правила
def _suggest(name: str, options: Iterable[str]) -> str:
    match = difflib.get_close_matches(name, list(options), n=1, cutoff=0.6)
    return f"возможно, имелось в виду «{match[0]}»" if match else ""


def _closes(line: str, marker: str, fence: str) -> bool:
    """Закрывает ли строка-ограда открытый блок (как в markdown.py: тот же символ, не короче)."""
    return marker[0] == fence[0] and len(marker) >= len(fence) and not line.strip().strip(marker[0])


def _code_blocks(slide: Slide) -> list[tuple[int, list[str]]]:
    """Блоки кода слайда: (номер строки открывающей ограды в исходном файле, строки кода).

    Идём по исходным строкам куска (slide.raw), чтобы номера строк были точными;
    заметки (после `Note:` вне кода) не проверяем — их не видно на слайде.
    """
    blocks: list[tuple[int, list[str]]] = []
    current: Optional[list[str]] = None
    fence: Optional[str] = None
    opened = 0
    for k, line in enumerate(slide.raw):
        m = _FENCE_RE.match(line)
        if fence is None and not m and _NOTE_RE.match(line):
            break
        if m:
            marker = m.group(1)
            if fence is None:
                fence, current, opened = marker, [], slide.raw_start + k
                continue
            if _closes(line, marker, fence):
                blocks.append((opened, current))
                fence, current = None, None
                continue
        if current is not None:
            current.append(line)
    if current is not None:
        blocks.append((opened, current))
    return blocks


def _strip_code(source: str) -> str:
    out, fence = [], None
    for line in source.split("\n"):
        m = _FENCE_RE.match(line)
        if m:
            marker = m.group(1)
            if fence is None:
                fence = marker
                continue
            if _closes(line, marker, fence):
                fence = None
                continue
        if fence is None:
            out.append(line)
    return "\n".join(out)


def _disabled_rules(slide: Slide) -> set[str]:
    raw = slide.directives.get("lint-disable", "")
    return {r.strip() for r in re.split(r"[,\s]+", raw) if r.strip()}


def _lint_meta(deck: Deck, opts: BuildOptions, add) -> list[str]:
    """Проверяет front matter и тему. Возвращает список доступных тем."""
    def at(key: str) -> int:
        return deck.meta_lines.get(key, 1)

    for key in deck.meta:
        if key not in KNOWN_META:
            add("unknown-meta", f"неизвестный ключ «{key}»", line=at(key), hint=_suggest(key, KNOWN_META))
    themes = list(BUILTIN_THEMES)
    path = theme_file_path(deck, opts)
    if path is not None:
        try:
            tf = load_theme_file(path)
        except ThemeError as exc:
            add("theme-file", str(exc), line=at("theme-file"))
        else:
            themes += [n for n in tf.names if n not in themes]
            for name in tf.names:
                missing = tf.missing(name)
                if missing and name not in BUILTIN_THEMES:
                    add("theme-incomplete", f"в теме «{name}» не заданы: {', '.join(missing)}", line=at("theme-file"),
                        hint=f"сравните с шаблоном: md-slides theme new {name}.css")
    theme = (opts.theme or deck.meta.get("theme") or "").lower()
    if theme and theme not in themes:
        add("bad-meta-value", f"неизвестная тема «{theme}»", line=at("theme"),
            hint=_suggest(theme, themes) or "доступны: " + ", ".join(themes))
    aspect = opts.aspect or deck.meta.get("aspect")
    if aspect and aspect not in ASPECTS:
        add("bad-meta-value", f"неизвестное соотношение сторон «{aspect}»", line=at("aspect"),
            hint="доступны: " + ", ".join(ASPECTS))
    for key in ("paginate", "fit"):
        value = deck.meta.get(key)
        if value is not None and value.lower() not in _TRUE + _FALSE:
            add("bad-meta-value", f"{key} ожидает true/false, получено «{value}»", line=at(key))
    return themes


def lint_deck(deck: Deck, opts: Optional[BuildOptions] = None, limits: Optional[Limits] = None,
              disabled: Iterable[str] = (), source_name: str = "<deck>") -> LintResult:
    opts = opts or BuildOptions()
    limits = limits or Limits()
    disabled = set(disabled)
    base_dir = opts.base_dir or Path.cwd()
    result = LintResult(source=source_name, slides=len(deck.slides))
    width_px, height_px = ASPECTS.get(opts.aspect or deck.meta.get("aspect") or "16:9", ASPECTS["16:9"])
    content_w = width_px - 2 * _PADDING_X
    content_h = height_px - 2 * _PADDING_Y
    if deck.meta.get("footer") or deck.meta.get("paginate", "").lower() in _TRUE:
        content_h -= 20  # колонтитул съедает нижний край
    deck_fit = deck.meta.get("fit", "on").lower() not in _FALSE

    def make_add(slide: Optional[Slide], local_off: set[str]):
        def add(rule: str, message: str, line: Optional[int] = None, hint: str = "", level: Optional[str] = None):
            if rule in disabled or rule in local_off:
                return
            result.issues.append(Issue(
                rule=rule, level=level or RULES[rule][0], message=message,
                slide=slide.index + 1 if slide else None,
                line=line if line is not None else (slide.line if slide else None), hint=hint,
            ))
        return add

    _lint_meta(deck, opts, make_add(None, set()))

    if not deck.slides:
        make_add(None, set())("empty-slide", "в файле нет ни одного слайда", line=1)
        return result

    titles: dict[str, int] = {}
    for slide in deck.slides:
        local_off = _disabled_rules(slide)
        unknown_local = [r for r in local_off if r not in RULES]
        add = make_add(slide, local_off)
        for r in unknown_local:
            add("unknown-directive", f"lint-disable: неизвестное правило «{r}»", hint=_suggest(r, RULES))
        text_only = _strip_code(slide.source)

        # директивы, которые не распознаны и останутся на слайде текстом
        for line in text_only.split("\n"):
            m = _DIRECTIVE_RE.match(line)
            name = m.group(1).lower() if m else ""
            if m and name not in KNOWN_DIRECTIVES and (m.group(2) is not None or _suggest(name, KNOWN_DIRECTIVES)):
                add("unknown-directive", f"директива «{m.group(1)}» неизвестна и будет показана как текст",
                    line=slide.locate(line.strip()), hint=_suggest(m.group(1).lower(), KNOWN_DIRECTIVES))

        # значения директив
        for cls in slide.directives.get("class", "").split():
            if not _SAFE_CLASS.match(cls):
                add("bad-directive-value", f"недопустимый класс «{cls}»", line=slide.locate("class:"))
        for key in ("background", "color"):
            value = slide.directives.get(key)
            if value and not _SAFE_CSS_VALUE.match(value):
                add("bad-directive-value", f"недопустимое значение {key}: «{value}»", line=slide.locate(f"{key}:"))
        slide_id = slide.directives.get("id")
        if slide_id and not _SAFE_CLASS.match(slide_id):
            add("bad-directive-value", f"недопустимый id «{slide_id}»", line=slide.locate("id:"))
        fit_value = slide.directives.get("fit", "").lower()
        if fit_value and fit_value not in _TRUE + _FALSE:
            add("bad-directive-value", f"fit ожидает on/off, получено «{fit_value}»", line=slide.locate("fit:"))
        slide_fit = deck_fit if not fit_value else fit_value in _TRUE

        if not slide.source.strip():
            add("empty-slide", "слайд пустой (только заметки или директивы)")
            continue

        # заголовки
        has_heading = any(re.match(r"^ {0,3}#{1,6}[ \t]+", ln) for ln in text_only.split("\n"))
        if not has_heading:
            add("no-title", "у слайда нет заголовка")
        else:
            key = slide.title.strip().lower()
            if key in titles:
                add("duplicate-title", f"заголовок «{slide.title}» уже был на слайде {titles[key]}")
            else:
                titles[key] = slide.index + 1

        # картинки
        for alt, src in _IMG_MD_RE.findall(text_only):
            img_line = slide.locate(f"({src}")
            if not alt.strip():
                add("image-no-alt", f"картинка {src} без подписи: ![описание]({src})", line=img_line)
            if not _EXTERNAL_RE.match(src):
                local = src.split("#")[0].split("?")[0]
                if not (base_dir / local).is_file():
                    add("missing-image", f"картинка не найдена: {src}", line=img_line)

        # объём текста
        bullets = sum(1 for ln in text_only.split("\n") if re.match(r"^\s*(?:[-*+]|\d{1,9}[.)])[ \t]+\S", ln))
        if bullets > limits.max_bullets:
            add("too-many-bullets", f"{bullets} пунктов списка (рекомендуется не больше {limits.max_bullets})",
                hint="разбейте на два слайда или включите <!-- fragments -->")
        words = len(re.findall(r"[\wА-Яа-яЁё]+(?:[-'][\wА-Яа-яЁё]+)*", re.sub(r"[#>*_`|~\[\]()!-]", " ", text_only)))
        if words > limits.max_words:
            add("too-many-words", f"{words} слов (рекомендуется не больше {limits.max_words})",
                hint="перенесите подробности в заметки (Note:)")

        # код
        for fence_line, block in _code_blocks(slide):
            widths = [len(ln.expandtabs(4)) for ln in block]
            longest = max(widths, default=0)
            if longest > limits.max_code_line:
                add("long-code-line", f"строка кода из {longest} символов (помещается ~{limits.max_code_line})",
                    line=fence_line + 1 + widths.index(longest), hint="перенесите строку или сократите пример")
            if len(block) > limits.max_code_lines:
                add("long-code-block", f"блок кода из {len(block)} строк (помещается ~{limits.max_code_lines})",
                    line=fence_line, hint="оставьте на слайде главное, остальное — в репозиторий")

        # оценка высоты
        rendered = MarkdownRenderer().render(slide.source)
        ratio = estimate_height(rendered, content_w) / content_h
        result.estimates[slide.index + 1] = round(ratio, 2)
        if ratio > 1.05:
            pct = round(100 * ratio)
            if not slide_fit:
                add("overflow", f"содержимое ≈{pct}% высоты слайда, автоподгонка выключена — низ обрежется",
                    level="error", hint="уберите <!-- fit: off --> или сократите слайд")
            elif 1 / ratio < MIN_FIT:
                add("overflow", f"содержимое ≈{pct}% высоты слайда: даже при уменьшении до {int(MIN_FIT * 100)}% не поместится",
                    level="error", hint="разбейте слайд на несколько")
            else:
                add("overflow", f"содержимое ≈{pct}% высоты слайда — текст будет уменьшен примерно до {round(100 / ratio)}%",
                    hint="разбейте слайд или перенесите детали в заметки")
    result.issues.sort(key=lambda i: (i.line or 0, -LEVEL_RANK[i.level], i.rule))
    return result


# ------------------------------------------------------------------ вывод
_ICONS = {"error": "✗", "warning": "⚠", "info": "ℹ"}
_LEVEL_RU = {"error": "ошибка", "warning": "предупреждение", "info": "заметка"}


def format_text(result: LintResult, min_level: str = "info") -> str:
    rank = LEVEL_RANK[min_level]
    shown = [i for i in result.issues if LEVEL_RANK[i.level] >= rank]
    lines = []
    for i in shown:
        where = f"{result.source}:{i.line}" if i.line else result.source
        slide = f" [слайд {i.slide}]" if i.slide else ""
        lines.append(f"{where}{slide} {_ICONS[i.level]} {i.message}  ({i.rule})")
        if i.hint:
            lines.append(f"    → {i.hint}")
    errors, warnings, infos = (result.count(level) for level in LEVELS)
    if not result.issues:
        lines.append(f"✓ {result.source}: слайдов {result.slides}, замечаний нет")
    else:
        hidden = len(result.issues) - len(shown)
        tail = f" (скрыто: {hidden})" if hidden else ""
        lines.append(f"\nСлайдов: {result.slides}. Ошибок: {errors}, предупреждений: {warnings}, заметок: {infos}{tail}")
    return "\n".join(lines)


def format_json(result: LintResult) -> str:
    data = {
        "source": result.source,
        "slides": result.slides,
        "summary": {level: result.count(level) for level in LEVELS},
        "issues": [i.as_dict() for i in result.issues],
        "height_estimates": {str(k): v for k, v in result.estimates.items()},
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


def _gh_escape(value: str, prop: bool = False) -> str:
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if prop:
        value = value.replace(":", "%3A").replace(",", "%2C")
    return value


def format_github(result: LintResult) -> str:
    """Аннотации GitHub Actions: ::warning file=…,line=…,title=…::сообщение"""
    kind = {"error": "error", "warning": "warning", "info": "notice"}
    out = []
    for i in result.issues:
        props = [f"file={_gh_escape(result.source, True)}"]
        if i.line:
            props.append(f"line={i.line}")
        props.append(f"title={_gh_escape('md-slides ' + i.rule, True)}")
        msg = i.message + (f" — {i.hint}" if i.hint else "")
        out.append(f"::{kind[i.level]} {','.join(props)}::{_gh_escape(msg)}")
    return "\n".join(out)


def rules_table() -> str:
    width = max(len(r) for r in RULES)
    return "\n".join(f"{name.ljust(width)}  {level:<8} {desc}" for name, (level, desc) in RULES.items())
