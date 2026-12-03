# Hooded Crow Skills

Независимые скиллы для AI-агентов и общая основа для разработки новых скиллов.
Каждый пакет в `skills/` устанавливается отдельно и содержит необходимые ресурсы.

| Скилл | Назначение |
|---|---|
| [Information Context](skills/information-context/SKILL.md) | Контекст задач и проектов: заметки, источники, решения, поиск и очистка агентских пометок |
| [Information Design](skills/information-design/SKILL.md) | Документы, презентации, диаграммы и иллюстрации: смысловая иерархия, визуальная семантика и доступность |
| [Agents Home](skills/agents-home/SKILL.md) | Выбор каталогов результатов, управляемое хранение артефактов и постоянных данных |

## Установка

Склонируйте репозиторий и скопируйте выбранный каталог из `skills/` в каталог
скиллов своего агента. Скиллы устанавливаются независимо; обязательных
зависимостей между ними нет. Инструкции и примеры написаны на русском языке.

Information Context: Python 3.10+ для локальных команд; зависимости устанавливаются
в среду скилла из `skills/information-context/requirements.txt`.
Obsidian необязателен. Information Design не содержит собственного рендерера:
для создания и экспорта документов используются доступные агенту инструменты.

Agents Home: Python 3.10+ и Git для выбора и подготовки каталогов.

## Разработка

[Карта рабочего контекста](common/README.md) даёт входы по областям и текущим вопросам.
[Общие правила](common/skills/README.md) описывают формат пакета, контракты команд,
реестр, артефакты, файловые блокировки и проверки. Они применимы и к новым скиллам.
[Материалы разработки](common/skills/development/README.md) хранятся вне пакетов.
Проработка общего контракта выбора каталогов — в
[roadmap Agents Home](common/skills/development/agents-home/roadmap.md).

Из корня репозитория:

```bash
python3 common/skills/check_skills.py --prepare --all
python3 common/skills/check_skills.py --all
```

[Примеры и варианты решений](common/skills/examples/README.md) отделены от рабочего контекста.
Синтетические примеры заметок: `common/skills/examples/information-context/`.
Генератор редактируемых SVG-примеров:

```bash
python3 common/skills/examples/information-design/build_visual_examples.py
```

Генератор обновляет SVG. Соответствующие PNG нужно отдельно отрендерить и проверить.
