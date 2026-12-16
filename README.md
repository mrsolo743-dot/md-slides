# md-slides

Генератор презентаций из **Markdown** в **один автономный HTML-файл**. Пишете слайды в любимом редакторе, храните их в git рядом с кодом и получаете страницу, которая открывается в любом браузере без интернета и без установки чего-либо.

Без внешних зависимостей: парсер Markdown, подсветка кода, сервер предпросмотра и интерфейс показа написаны с нуля на Python и чистом JavaScript.

![Слайд с подсветкой кода](docs/screenshot.png)

## Возможности

- **Один файл:** CSS, JS и (по желанию) картинки встраиваются прямо в HTML.
- **Markdown:** заголовки, абзацы, списки (вложенные, нумерованные, чекбоксы), цитаты, таблицы с выравниванием, ссылки, картинки, `код`, **жирный**, *курсив*, ~~зачёркнутый~~.
- **Подсветка кода** для Python, JavaScript/TypeScript, Bash, CSS, HTML/XML и JSON.
- **4 темы:** `light`, `dark`, `terminal`, `sepia`. Во время показа тема переключается клавишей `T`.
- **Свои темы** *(новое в 1.1)*: CSS-файл с переменными, `md-slides theme new` создаёт шаблон, `--theme-file` или `theme-file:` во front matter подключает его.
- **Режим докладчика** (`P`): заметки, таймер, текущее время, превью следующего слайда.
- **Окно докладчика на втором экране** *(новое в 1.1)*: клавиша `S` открывает отдельное окно. Окна листаются синхронно в обе стороны, затемнение (`B`) из окна докладчика гасит только экран зала.
- **Автоподгонка** *(новое в 1.1)*: если текст не помещается, содержимое слайда аккуратно уменьшается (не меньше чем до 50 %). Отключается директивой `<!-- fit: off -->` или `fit: false`.
- **Линтер** *(новое в 1.1)*: `md-slides lint` до показа находит переполненные слайды, опечатки в директивах и front matter, битые картинки, длинный код. 16 правил, вывод text / JSON / аннотации GitHub.
- **Пошаговое появление** пунктов списка (директива `<!-- fragments -->`).
- **Навигация:** стрелки, пробел, свайпы, клики; переход по номеру или заголовку (`G`); обзор всех слайдов (`O`); ссылки вида `#5` на конкретный слайд.
- **Живой предпросмотр:** `md-slides serve` пересобирает презентацию при сохранении, и страница обновляется сама.
- **Режим `--watch`** для пересборки файла при изменениях.
- **PDF:** печать из браузера (`Ctrl+P` → «Сохранить как PDF»), каждый слайд на отдельной странице, все фрагменты раскрыты.
- **Соотношение сторон** 16:9, 4:3 или 16:10; нижний колонтитул и нумерация слайдов.
- **Безопасность:** «сырой» HTML экранируется, ссылки `javascript:` не создаются, значения директив проверяются.

![Режим докладчика](docs/presenter.png)

### Окно докладчика (`S`)

![Окно докладчика: текущий слайд, статус связи с залом, следующий слайд, заметки](docs/speaker.png)

### Своя тема

![Демо в теме examples/ocean.css](docs/theme-ocean.png)

## Установка

Нужен Python 3.9 или новее.

```bash
git clone https://github.com/mrsolo743-dot/md-slides.git
cd md-slides
pip install .            # команда md-slides появится в PATH
```

Можно обойтись без установки и запускать прямо из папки: `python -m md_slides …`.

## Быстрый старт

```bash
md-slides init talk.md          # пример презентации
md-slides serve talk.md --open  # предпросмотр на http://127.0.0.1:8000
md-slides lint talk.md          # проверить перед показом
md-slides build talk.md         # готовый talk.html рядом с исходником
```

## Команды

| Команда | Что делает |
|---|---|
| `md-slides build talk.md` | собирает `talk.html` |
| `  -o dist/index.html` | путь к результату |
| `  --theme dark` | тема: `light`, `dark`, `terminal`, `sepia` или своя из `--theme-file` |
| `  --theme-file brand.css` | подключить CSS-файл со своими темами |
| `  --aspect 4:3` | соотношение сторон: `16:9`, `4:3`, `16:10` |
| `  --embed-images` | встроить локальные картинки (data: URI) |
| `  --watch` | пересобирать при каждом сохранении |
| `md-slides serve talk.md [-p 8000] [--open]` | предпросмотр с автообновлением |
| `md-slides init [talk.md] [--force]` | создать пример презентации |
| `md-slides outline talk.md` | список слайдов с отметками о заметках и директивах |
| `md-slides themes` | доступные темы и соотношения сторон |
| `md-slides lint talk.md` | проверить презентацию (код 1 при ошибках) |
| `  --format text\|json\|github` | формат отчёта; `github` — аннотации для GitHub Actions |
| `  --fail-on error\|warning\|info\|never` | с какого уровня возвращать код 1 (по умолчанию `error`) |
| `  --disable overflow,no-title` | отключить правила |
| `  -v` | показывать и заметки уровня `info` |
| `  --max-bullets 8 --max-words 90` | пороги правил `too-many-bullets` и `too-many-words` |
| `  --max-code-line 80 --max-code-lines 15` | пороги правил для кода |
| `  --list-rules` | список правил |
| `md-slides theme new brand.css [--from dark] [--name brand]` | шаблон своей темы на основе встроенной |
| `md-slides theme check brand.css [--strict]` | проверить, все ли переменные темы заданы |

## Формат файла

```markdown
---
title: Мой доклад
author: Тимур
theme: dark
aspect: 16:9
footer: Конференция 2026
paginate: true
---

# Первый слайд

Текст слайда

Note: заметка для докладчика (видна только в режиме P)

---

<!-- class: center -->
<!-- fragments -->
## Второй слайд
- появится первым
- появится вторым
```

- Слайды разделяются строкой `---`. Внутри блоков кода она игнорируется.
- Front matter (первый блок между `---`) необязателен. Ключи: `title`, `author`, `description`, `theme`, `theme-file`, `aspect`, `footer`, `paginate`, `lang`, `fit`.
- Заметки начинаются со строки `Note:` (или `Notes:`, `Заметки:`) и продолжаются до конца слайда.
- Директивы слайда:

| Директива | Пример | Эффект |
|---|---|---|
| `class` | `<!-- class: center title -->` | CSS-классы слайда (`center` — по центру, `title` — крупный заголовок) |
| `fragments` | `<!-- fragments -->` | пункты списков появляются по одному |
| `background` | `<!-- background: #1d3b8a -->` | фон слайда |
| `color` | `<!-- color: white -->` | цвет текста |
| `id` | `<!-- id: demo -->` | id слайда |
| `fit` | `<!-- fit: off -->` | выключить (или `on` — включить) автоподгонку для слайда |
| `lint-disable` | `<!-- lint-disable: overflow no-title -->` | отключить правила линтера для слайда |

## Свои темы

Тема — это CSS-переменные на селекторе `[data-theme="имя"]`. Проще всего начать с шаблона:

```bash
md-slides theme new brand.css --from dark   # копия dark с подсказками к каждой переменной
md-slides theme check brand.css             # ✓ brand: все 17 переменных на месте
md-slides build talk.md --theme-file brand.css
```

```css
[data-theme="brand"] {
  --bg: #06263a;  --slide-bg: #f3f8fb;  --fg: #0d2b3e;  --accent: #0b7fa8;
  /* … остальные переменные … */
}
[data-theme="brand"] .slide h2 { border-bottom: 4px solid var(--accent); }
```

- Тема из файла становится темой по умолчанию, если в `--theme` или front matter не указана другая, и попадает в переключатель `T`.
- В одном файле можно объявить несколько тем.
- Переменные, которые тема не задала, берутся из `light`, так что неполная тема не ломает слайды.
- `serve` и `build --watch` следят и за файлом темы: правите CSS — презентация обновляется.
- Пример: [`examples/ocean.css`](examples/ocean.css) (`md-slides build examples/demo.md --theme-file examples/ocean.css --theme ocean`).

## Линтер

```text
$ md-slides lint talk.md
talk.md:8 [слайд 2] ⚠ директива «clas» неизвестна и будет показана как текст  (unknown-directive)
    → возможно, имелось в виду «class»
talk.md:14 [слайд 3] ⚠ содержимое ≈143% высоты слайда — текст будет уменьшен примерно до 70%  (overflow)
    → разбейте слайд или перенесите детали в заметки
talk.md:14 [слайд 3] ⚠ 15 пунктов списка (рекомендуется не больше 8)  (too-many-bullets)
    → разбейте на два слайда или включите <!-- fragments -->
talk.md:34 [слайд 4] ✗ картинка не найдена: chart.png  (missing-image)
talk.md:34 [слайд 4] ⚠ картинка chart.png без подписи: ![описание](chart.png)  (image-no-alt)

Слайдов: 4. Ошибок: 1, предупреждений: 4, заметок: 0
```

| Правило | Уровень | Что проверяет |
|---|---|---|
| `unknown-meta` | warning | неизвестный ключ во front matter, с подсказкой |
| `bad-meta-value` | error | неизвестная тема, соотношение сторон, `paginate`/`fit` не true/false |
| `theme-file` | error | файл темы не найден или в нём нет тем |
| `theme-incomplete` | warning | в своей теме заданы не все переменные |
| `unknown-directive` | warning | `<!-- clas: … -->` — опечатка, комментарий окажется на слайде текстом |
| `bad-directive-value` | error | недопустимые `class`, `background`, `color`, `id`, `fit` |
| `empty-slide` | warning | пустой слайд (только заметки или директивы) |
| `no-title` | info | слайд без заголовка |
| `duplicate-title` | info | одинаковые заголовки |
| `overflow` | warning / error | содержимое выше слайда; error — если подгонка выключена или нужен масштаб < 50 % |
| `too-many-bullets` | warning | больше 8 пунктов списка |
| `too-many-words` | warning | больше 90 слов |
| `long-code-line` | warning | строка кода шире слайда |
| `long-code-block` | warning | блок кода выше слайда — появится прокрутка |
| `missing-image` | error | локальная картинка не найдена |
| `image-no-alt` | warning | картинка без альтернативного текста |

Высоту линтер **оценивает** без браузера: рендерит слайд тем же парсером и складывает высоты блоков по размерам шрифтов из `style.css`. На тестовых слайдах оценка расходится с Chromium не больше чем на 10 %.

В CI:

```yaml
- run: pip install .
- run: md-slides lint slides/talk.md --format github --fail-on warning
```

## Горячие клавиши

| Клавиши | Действие |
|---|---|
| `→` `Пробел` `PgDn` `Enter` | дальше |
| `←` `PgUp` `Backspace` | назад |
| `Home` / `End` | первый / последний слайд |
| `G` | перейти по номеру или части заголовка |
| `O` | обзор всех слайдов |
| `P` | режим докладчика, `R` — сброс таймера |
| `S` | окно докладчика для второго экрана |
| `F` | полный экран |
| `T` | сменить тему |
| `B` | чёрный экран |
| `?` | подсказка |

## Пример вывода

```text
$ md-slides build examples/demo.md
✓ examples/demo.md → examples/demo.html (46 КБ)

$ md-slides lint examples/demo.md
✓ examples/demo.md: слайдов 11, замечаний нет

$ md-slides outline examples/demo.md
md-slides — презентации из Markdown — слайдов: 11
  1. md-slides  [заметки; class=center title]
  2. Зачем это нужно
  3. Пошаговое появление  [заметки; fragments=true]
  4. Код с подсветкой
  5. Таблицы
  6. Списки задач
  7. Два экрана  [заметки]
  8. Своя тема
  9. Автоподгонка  [lint-disable=overflow too-many-bullets too-many-words]
 10. Проверка перед показом
 11. Спасибо!  [class=center, background=#1d3b8a, color=#ffffff]
```

Готовое демо лежит в [`examples/demo.html`](examples/demo.html): скачайте файл и откройте в браузере.

## Тесты

```bash
pip install pytest
python -m pytest              # 164 теста: парсер, сборка, темы, линтер, CLI, сервер, браузер
```

Браузерные тесты (`tests/test_browser.py`, `tests/test_browser_v11.py`, 22 штуки) проверяют в настоящем Chromium навигацию, фрагменты, режим и окно докладчика (синхронизацию в обе стороны), автоподгонку, свои темы, обзор и печать. Без Playwright они пропускаются автоматически. Чтобы их включить:

```bash
pip install playwright
python -m playwright install chromium
```

## Структура проекта

```text
md-slides/
├── md_slides/
│   ├── __init__.py        # версия пакета
│   ├── __main__.py        # python -m md_slides
│   ├── cli.py             # команды build / serve / lint / theme / init / outline / themes
│   ├── deck.py            # front matter, деление на слайды, заметки, директивы
│   ├── markdown.py        # блочный парсер Markdown → HTML
│   ├── inline.py          # строчная разметка, экранирование, проверка ссылок
│   ├── highlight.py       # подсветка синтаксиса на регулярных выражениях
│   ├── render.py          # сборка автономной HTML-страницы
│   ├── themes.py          # встроенные и пользовательские темы, шаблон темы
│   ├── lint.py            # линтер: 16 правил и оценка высоты слайда
│   ├── server.py          # сервер предпросмотра с живой перезагрузкой
│   ├── watch.py           # отслеживание изменений исходника и файла темы
│   └── assets/
│       ├── template.html  # каркас страницы
│       ├── style.css      # темы, вёрстка слайдов, печать
│       ├── app.js         # навигация, фрагменты, докладчик, окно докладчика, автоподгонка
│       └── example.md     # шаблон для команды init
├── examples/              # демо-презентация (md и html) и тема ocean.css
├── docs/                  # скриншоты для README
├── tests/                 # pytest + Playwright
├── CHANGELOG.md
├── pyproject.toml
├── LICENSE
└── README.md
```

## Лицензия

[MIT](LICENSE) © 2026 Тимур Иванов
