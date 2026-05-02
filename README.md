# telegram-channel

Рабочее пространство для Telegram-канала [@flow_questions](https://t.me/flow_questions).

Цель — превратить заметки из Obsidian-vault в качественные посты канала, с аналитикой того, что в канале уже зашло.

## Кто этим управляет

Этот репо открывает **AI-агент** (Antigravity / Devin / Cursor / Claude Code) и работает по инструкциям из:

1. **[`AGENTS.md`](AGENTS.md)** — главная инструкция для агента (старт здесь).
2. **[`GUIDE_FOR_AGENT.md`](GUIDE_FOR_AGENT.md)** — расширенные воркфлоу со сценариями.
3. **[`PROBLEM_CATALOG.md`](PROBLEM_CATALOG.md)** — каталог типичных граблей (FloodWait, кодировки, и т.д.).
4. **[`CHANNEL_VOICE.md`](CHANNEL_VOICE.md)** — стиль канала: tone of voice, длина, форматирование.

## Структура

```
.
├── README.md                ← этот файл
├── AGENTS.md                ← главная инструкция для AI-агента
├── GUIDE_FOR_AGENT.md       ← расширенные воркфлоу
├── PROBLEM_CATALOG.md       ← симптом → причина → решение
├── CHANNEL_VOICE.md         ← стиль канала
├── config.yaml              ← конфиг (канал, частота, темы)
├── .env.example             ← пример переменных окружения
├── .gitignore
├── requirements.txt
├── prompts/                 ← шаблоны промптов для агента
│   ├── 01_analyze_channel.md
│   ├── 02_extract_vault_themes.md
│   ├── 03_generate_ideas.md
│   ├── 04_draft_post.md
│   ├── 05_refine_post.md
│   └── 06_hook_lab.md       ← 5 вариантов первой строки по формулам канала
├── scripts/                 ← Python-утилиты для сбора данных
│   ├── fetch_channel.py     ← Telethon: посты канала → data/posts.jsonl (нужен .env)
│   ├── fetch_public.py      ← Fallback: публичная веб-версия → data/posts.jsonl (без .env)
│   ├── parse_vault.py       ← Obsidian vault → data/vault.jsonl + post_idea_candidates.md
│   ├── stats_channel.py     ← числовая аналитика (без LLM) + tag_stats.md
│   └── publish.py           ← (опц.) публикация драфта
├── posts/                   ← финальные/согласованные посты (КОММИТИТСЯ)
│   ├── README.md            ← конвенция именования + workflow
│   ├── _series.md           ← реестр серий (ongoing/dormant/finished)
│   └── 2026-05-02_01_*.md   ← по одному файлу на пост, с YAML-frontmatter
└── data/                    ← рабочие артефакты (gitignored)
    ├── posts.jsonl
    ├── vault.jsonl
    ├── analytics.md
    ├── ideas.md
    ├── post_idea_candidates.md
    ├── stats.md
    ├── tag_stats.md
    └── drafts/              ← черновики на ревью (НЕ коммитятся)
        └── 2026-05-02_NN.md
```

## Быстрый старт (для пользователя)

```bash
# 1. Установить зависимости
pip install -r requirements.txt

# 2. Скопировать .env.example → .env и заполнить
cp .env.example .env
# Отредактировать: TG_API_ID, TG_API_HASH, TG_PHONE, OBSIDIAN_VAULT_PATH

# 3. (Опционально) Быстрый dry-run без Telethon-ключей:
python scripts/fetch_public.py        # тянет публичные посты канала
python scripts/stats_channel.py       # генерит data/stats.md

# 4. Дальше — открыть репо в Antigravity и попросить выполнить воркфлоу из GUIDE_FOR_AGENT.md
```

## Быстрый старт (для AI-агента)

Читай [`AGENTS.md`](AGENTS.md). Там всё.
