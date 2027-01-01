# Hooded Crow Skills

Независимые скиллы для AI-агентов и общая основа для разработки новых скиллов.
Каждый пакет в `skills/` устанавливается отдельно и содержит необходимые ресурсы.

| Скилл | Назначение |
|---|---|
| [Information Context](skills/information-context/SKILL.md) | Заметки, решения, поиск изменений между диалогами, перенос врезок и чистые копии Markdown и Java |
| [Information Design](skills/information-design/SKILL.md) | Документы, презентации, диаграммы и иллюстрации: смысловая иерархия, визуальная семантика и доступность |
| [Agents Home](skills/agents-home/SKILL.md) | Выбор каталогов результатов, управляемое хранение артефактов и постоянных данных |
| [AI Evals](skills/ai-evals/SKILL.md) | Планирование и аудит оценок моделей, скиллов, агентов и генераторов медиа |

## Установка

Склонируйте репозиторий и скопируйте выбранный каталог из `skills/` в каталог
скиллов своего агента. Скиллы устанавливаются независимо; обязательных
зависимостей между ними нет. Инструкции и примеры написаны на русском языке.

Для Information Context нужны Python 3.10+ и установка зависимостей в среду скилла
из [requirements.txt](skills/information-context/requirements.txt). Для Java
дополнительно установите [requirements-java.txt](skills/information-context/requirements-java.txt).
Git требуется только для проверки истории и индекса.
Obsidian необязателен. Information Design не содержит собственного рендерера:
для создания и экспорта документов используются доступные агенту инструменты.

Agents Home: Python 3.10+ и Git для выбора и подготовки каталогов.

В AI Evals для локальной сверки плана нужен Python 3.10+ без внешних пакетов.
Методика доступна отдельно от команды.

## Примеры настройки

[Политика хранения в AGENTS.md](samples/agents/storage-policy.md) показывает,
как разделить знания проекта, рабочий контекст и временные результаты при
совместном использовании независимых Information Context и Agents Home.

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

GitHub Actions запускает тот же полный набор на Linux / Python 3.14 при push
в main, pull request и ручном запуске; отчёты сохраняются на 14 дней.
Локально поддерживаются нативные Windows, Linux и macOS:
используйте `python` или `python3` своего Python 3.10+ с этими же командами.
Настраивать PYTHONUTF8 для команд навыков не требуется: их вывод — UTF-8.
CI на одной ОС не подтверждает успешный прогон на остальных.

[Примеры и варианты решений](common/skills/examples/README.md) отделены от рабочего контекста.
Синтетические примеры заметок: `common/skills/examples/information-context/`.
Генератор редактируемых SVG-примеров:

```bash
python3 common/skills/examples/information-design/build_visual_examples.py
```

Генератор обновляет SVG. Соответствующие PNG нужно отдельно отрендерить и проверить.
