"""Командная строка md-slides.

    md-slides build talk.md [-o out.html] [--theme dark] [--theme-file brand.css] [--aspect 4:3]
                            [--embed-images] [--watch]
    md-slides serve talk.md [--port 8000] [--open]
    md-slides lint talk.md [--format text|json|github] [--fail-on error|warning|info|never]
    md-slides theme new brand.css [--from dark] [--name brand]
    md-slides theme check brand.css
    md-slides init [talk.md]
    md-slides outline talk.md
    md-slides themes
"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .deck import parse_deck
from .render import ASPECTS, THEMES, BuildError, BuildOptions, build_file, theme_file_path
from .themes import ThemeError, load_theme_file, new_theme_css


def _print_warnings(opts: BuildOptions) -> None:
    for w in dict.fromkeys(opts.warnings):  # без повторов, с сохранением порядка
        print(f"  ⚠ {w}", file=sys.stderr)


def _theme_file_arg(args: argparse.Namespace) -> Optional[Path]:
    value = getattr(args, "theme_file", None)
    return Path(value) if value else None


def _build_once(args: argparse.Namespace) -> int:
    opts = BuildOptions(theme=args.theme, aspect=args.aspect, embed_images=args.embed_images,
                        theme_file=_theme_file_arg(args))
    try:
        out = build_file(Path(args.source), Path(args.output) if args.output else None, opts)
    except BuildError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    deck_size = out.stat().st_size / 1024
    print(f"✓ {args.source} → {out} ({deck_size:.0f} КБ)")
    _print_warnings(opts)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    code = _build_once(args)
    if not args.watch:
        return code
    from .watch import FileWatcher

    source = Path(args.source)

    def extra_files():
        opts = BuildOptions(theme_file=_theme_file_arg(args), base_dir=source.parent)
        path = theme_file_path(parse_deck(source.read_text(encoding="utf-8")), opts)
        return [path] if path else []

    print(f"Слежу за {args.source}. Ctrl+C — выход.")
    watcher = FileWatcher(source, lambda: _build_once(args), extra=extra_files)
    try:
        watcher.run()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import create_server

    source = Path(args.source)
    if not source.is_file():
        print(f"Ошибка: файл не найден: {source}", file=sys.stderr)
        return 1
    try:
        server, watcher, _state = create_server(source, port=args.port, theme=args.theme, aspect=args.aspect,
                                                theme_file=_theme_file_arg(args))
    except OSError as exc:
        print(f"Ошибка: не удалось занять порт {args.port}: {exc}", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Предпросмотр: {url}  (страница обновится сама при сохранении файла). Ctrl+C — выход.")
    watcher.start()
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        watcher.stop()
        server.server_close()
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    from importlib import resources

    target = Path(args.path)
    if target.exists() and not args.force:
        print(f"Ошибка: {target} уже существует (используйте --force)", file=sys.stderr)
        return 1
    text = resources.files("md_slides").joinpath("assets", "example.md").read_text(encoding="utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"✓ Создан {target}. Дальше: md-slides serve {target}")
    return 0


def cmd_outline(args: argparse.Namespace) -> int:
    source = Path(args.source)
    if not source.is_file():
        print(f"Ошибка: файл не найден: {source}", file=sys.stderr)
        return 1
    deck = parse_deck(source.read_text(encoding="utf-8"))
    print(f"{deck.title} — слайдов: {len(deck.slides)}")
    for s in deck.slides:
        marks = []
        if s.notes:
            marks.append("заметки")
        if s.directives:
            marks.append(", ".join(f"{k}={v}" for k, v in s.directives.items()))
        suffix = f"  [{'; '.join(marks)}]" if marks else ""
        print(f"{s.index + 1:>3}. {s.title}{suffix}")
    return 0


def cmd_themes(_args: argparse.Namespace) -> int:
    print("Темы:", ", ".join(THEMES))
    print("Соотношения сторон:", ", ".join(ASPECTS))
    print("Своя тема: md-slides theme new brand.css, затем --theme-file brand.css")
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    from .lint import Limits, format_github, format_json, format_text, lint_deck, rules_table

    if args.list_rules:
        print(rules_table())
        return 0
    if not args.source:
        print("Ошибка: укажите файл презентации", file=sys.stderr)
        return 2
    source = Path(args.source)
    if not source.is_file():
        print(f"Ошибка: файл не найден: {source}", file=sys.stderr)
        return 2
    from .lint import RULES

    disabled = {r.strip() for item in args.disable for r in item.split(",") if r.strip()}
    unknown = sorted(disabled - set(RULES))
    if unknown:
        print(f"Ошибка: неизвестные правила: {', '.join(unknown)} (список: md-slides lint --list-rules)",
              file=sys.stderr)
        return 2
    opts = BuildOptions(theme=args.theme, aspect=args.aspect, theme_file=_theme_file_arg(args),
                        base_dir=source.parent)
    limits = Limits(max_bullets=args.max_bullets, max_words=args.max_words,
                    max_code_line=args.max_code_line, max_code_lines=args.max_code_lines)
    result = lint_deck(parse_deck(source.read_text(encoding="utf-8")), opts, limits, disabled,
                       source_name=args.source)
    if args.format == "json":
        print(format_json(result))
    elif args.format == "github":
        out = format_github(result)
        if out:
            print(out)
    else:
        print(format_text(result, min_level="info" if args.verbose else "warning"))
    return 1 if result.fails(args.fail_on) else 0


def cmd_theme_new(args: argparse.Namespace) -> int:
    target = Path(args.path)
    name = args.name or target.stem.lower()
    if target.exists() and not args.force:
        print(f"Ошибка: {target} уже существует (используйте --force)", file=sys.stderr)
        return 1
    try:
        css = new_theme_css(name, args.base)
    except ThemeError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(css, encoding="utf-8")
    print(f"✓ Создана тема «{name}» в {target} (основа: {args.base}).")
    print(f"  Подключение: md-slides build talk.md --theme-file {target}")
    return 0


def cmd_theme_check(args: argparse.Namespace) -> int:
    try:
        tf = load_theme_file(Path(args.path))
    except ThemeError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1
    code = 0
    for name in tf.names:
        missing = tf.missing(name)
        if missing:
            print(f"⚠ {name}: не заданы {len(missing)} перем.: {', '.join(missing)} (будут взяты из light)")
            code = 1 if args.strict else code
        else:
            print(f"✓ {name}: все {len(tf.variables.get(name, {}))} переменных на месте")
    for w in tf.warnings:
        if "не заданы" not in w:
            print(f"  ⚠ {w}")
    return code


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="md-slides", description="Автономные HTML-презентации из Markdown.")
    p.add_argument("--version", action="version", version=f"md-slides {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def style_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--theme", type=str.lower,
                        help=f"тема: {', '.join(THEMES)} или имя из --theme-file (по умолчанию из front matter)")
        sp.add_argument("--theme-file", metavar="CSS", help="CSS-файл с собственными темами")
        sp.add_argument("--aspect", choices=list(ASPECTS), help="соотношение сторон (по умолчанию 16:9)")

    b = sub.add_parser("build", help="собрать HTML")
    b.add_argument("source", help="исходный .md")
    b.add_argument("-o", "--output", help="куда записать .html (по умолчанию рядом с исходником)")
    style_args(b)
    b.add_argument("--embed-images", action="store_true", help="встроить локальные картинки в HTML")
    b.add_argument("-w", "--watch", action="store_true", help="пересобирать при изменении файла")
    b.set_defaults(func=cmd_build)

    s = sub.add_parser("serve", help="предпросмотр с живой перезагрузкой")
    s.add_argument("source")
    s.add_argument("-p", "--port", type=int, default=8000)
    s.add_argument("--open", action="store_true", help="открыть браузер")
    style_args(s)
    s.set_defaults(func=cmd_serve)

    i = sub.add_parser("init", help="создать пример презентации")
    i.add_argument("path", nargs="?", default="slides.md")
    i.add_argument("--force", action="store_true", help="перезаписать существующий файл")
    i.set_defaults(func=cmd_init)

    o = sub.add_parser("outline", help="показать список слайдов")
    o.add_argument("source")
    o.set_defaults(func=cmd_outline)

    t = sub.add_parser("themes", help="список тем")
    t.set_defaults(func=cmd_themes)

    lt = sub.add_parser("lint", help="проверить презентацию: переполненные слайды, опечатки, картинки")
    lt.add_argument("source", nargs="?")
    style_args(lt)
    lt.add_argument("--format", choices=("text", "json", "github"), default="text")
    lt.add_argument("--fail-on", choices=("error", "warning", "info", "never"), default="error",
                    help="с какого уровня возвращать код 1 (по умолчанию error)")
    lt.add_argument("--disable", action="append", default=[], metavar="RULE",
                    help="отключить правило (можно несколько раз или через запятую)")
    lt.add_argument("-v", "--verbose", action="store_true", help="показывать и заметки (info)")
    lt.add_argument("--max-bullets", type=int, default=8)
    lt.add_argument("--max-words", type=int, default=90)
    lt.add_argument("--max-code-line", type=int, default=80)
    lt.add_argument("--max-code-lines", type=int, default=15)
    lt.add_argument("--list-rules", action="store_true", help="список правил")
    lt.set_defaults(func=cmd_lint)

    th = sub.add_parser("theme", help="свои темы: создать шаблон или проверить файл")
    th_sub = th.add_subparsers(dest="theme_command", required=True)
    tn = th_sub.add_parser("new", help="создать CSS-шаблон темы")
    tn.add_argument("path", help="куда записать, например brand.css")
    tn.add_argument("--name", help="имя темы (по умолчанию — имя файла)")
    tn.add_argument("--from", dest="base", choices=THEMES, default="light", help="встроенная тема-основа")
    tn.add_argument("--force", action="store_true", help="перезаписать существующий файл")
    tn.set_defaults(func=cmd_theme_new)
    tc = th_sub.add_parser("check", help="проверить файл темы")
    tc.add_argument("path")
    tc.add_argument("--strict", action="store_true", help="код 1, если заданы не все переменные")
    tc.set_defaults(func=cmd_theme_check)
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
