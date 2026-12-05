# Оформление в Obsidian

- [Типы и состояния](#типы-и-состояния)
- [Домены и представления](#домены-и-представления)
- [Фиксированная палитра](#фиксированная-палитра)
- [Подключение](#подключение)

Роли документов и синтаксис удаляемых блоков заданы в [правилах разметки](cleanup.md).
Для обычного Markdown этот справочник не нужен.

Для отметок фич в конкретных местах текста используй
[каталог и поиск по тегам](features.md).

## Типы и состояния

Самостоятельный документ использует [свойства записи](notes.md#формат-полной-заметки).
Для `context-id`, `context-type`, `context-status`, `context-summary` и
`context-supersedes` выбирай Text, для `context-applies-to` — List.
Вложенный `context-provenance` редактируй в Source mode: Properties
не поддерживает вложенные поля. Тип свойства одинаков во всём vault.

Штатный поиск самостоятельных вопросов и решений:

```text
[context-type:question] [context-status:open OR deferred OR answered]
[context-type:question] [context-status:closed]
[context-type:decision] [context-status:accepted]
```

При необходимости добавь `path:` для области проекта. Эти запросы и Bases
работают со свойствами файлов. Для единой выдачи самостоятельных и встроенных
записей используй `find_context.py`; текстовый поиск `[!agent-question]`
помогает также найти notices, ещё не снабжённые метаданными.

## Домены и представления

Смысл `domains`, `context-layer` и `domain-id` задаёт
[карта доменов](organization.md#карта-доменов-и-общий-слой).
В Properties используй List для `domains`, Text для `context-layer`;
тип каждого свойства должен быть одинаковым во всём vault. Например:

```yaml
---
document-role: context
context-layer: domain
domain-id: results
domains: [results]
aliases: [Результаты задач]
---
```

Это карточка домена; `aliases` необязательны. Описание, границы и ссылки храни
в теле. Тип карточки и тип отдельной записи назначаются по её содержанию.
Строковые ID понятны вне vault и не оставляют ссылок на исключённые карточки.

Используй нативные средства по потребности: Properties для классификации,
Bases для состава материалов, Templates для каркаса, aliases/Backlinks для связей,
Bookmarks/Search для точек входа, Outline/Page preview для навигации.

Готовые представления: [состав домена](../assets/obsidian/domain-members.base)
и [общий обзор](../assets/obsidian/context-overview.base).
Скопируй их, например, в `context-views/` проекта:
- в карточке с `domain-id`: `![[context-views/domain-members.base]]`;
- в общей карте в корне проекта: `![[context-views/context-overview.base]]`.

Bases использует `this` текущей карточки/карты; отдельно открытая .base имеет другой
контекст. Для карты не в корне скорректируй область фильтра. Доменное представление
ищет по vault: при нескольких проектах различай ID (например, `demo/results`)
или добавь фильтр проекта. Общий обзор ограничен каталогом карты и потомками.

Списки выводятся из свойств; вне Obsidian используй описания и прямые ссылки.
Текст .base не содержит результатов выборки. `find_context.py` не выполняет Bases
и не фильтрует по domains/context-layer. Bases показывает файлы, не отдельные
записи: состояние файла описывает только его собственную единицу контекста.
Backlinks не подтверждает членство в домене; file.mtime — не дата проверки фактов.
Проверку и версию фиксируй в provenance. Properties не проверяет локальные
допустимые ID/статусы: сверяй их с картой и правилами записей.

Для навигации длинного документа используй `prepare_document.py --link-style obsidian`:
якорь содержит текст заголовка вместо GitHub-slug. Неоднозначные заголовки
и номера строк описаны в [навигации](discovery.md).

## Фиксированная палитра

[CSS snippet](../assets/obsidian/task-context.css) задаёт цвет/иконку
по `data-callout`, не по заголовку:

| Тип | Назначение | Цвет | Иконка |
|---|---|---|---|
| `agent-question` | Вопрос | Янтарный | Вопрос |
| `agent-note` | Замечание или уточнение | Бирюзовый | Сообщение |
| `agent-fact` | Факт или наблюдение | Синий | Информация |
| `agent-decision` | Решение | Зелёный | Подтверждение |
| `agent-proposal` | Предложение | Фиолетовый | Идея |
| `agent-risk` | Риск или противоречие | Красный | Предупреждение |
| `agent-history` | История | Серый | История |
| `agent-context` | Связи с полным контекстом | Бирюзовый | Ссылка |
| `agent-navigation` | Карта документа | Индиго | Структура |
| `agent-action` | Действие | Оранжевый | Список действий |

Оттенки адаптированы к светлой/тёмной теме; тип, заголовок и иконка передают смысл
без цвета. Цвет обозначает тип, не доказанность, важность или актуальность:
например, `fact` со статусом `disputed` сохраняет цвет, статус показывай текстом.

## Подключение

Ресурсы рассчитаны на Obsidian 1.13+; Bases — необязательный core plugin.
Скопируй `assets/obsidian/task-context.css` в `.obsidian/snippets/` vault
и включи **Настройки → Оформление → CSS snippets → task-context**.
Без snippet пользовательские callout выглядят как note, очистка от CSS не зависит.
Настройки и плагины меняет пользователь либо агент по поручению настроить vault;
создание документа само по себе такого поручения не даёт.

Механика: [Properties](https://help.obsidian.md/properties),
[Callouts](https://help.obsidian.md/callouts),
[CSS snippets](https://help.obsidian.md/snippets),
[Bases](https://help.obsidian.md/bases),
[синтаксис Bases](https://help.obsidian.md/bases/syntax),
[Properties view](https://help.obsidian.md/plugins/properties),
[Templates](https://help.obsidian.md/plugins/templates),
[Backlinks](https://help.obsidian.md/plugins/backlinks).
Синтаксис поиска: [Search](https://help.obsidian.md/plugins/search).
`document-role` и `agent-*` — соглашения этого скилла.
