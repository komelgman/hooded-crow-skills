---
document-role: context
context-layer: domain
domains:
- skill-authoring
context-id: proposal-context-explicit-dependencies
context-type: proposal
context-status: accepted
context-summary: Ссылки именуют зависимости и поясняют их смысл; DI остаётся ограниченной аналогией в обосновании.
context-applies-to:
- ../../../../../../skills/information-context/references/organization.md#предметные-срезы
- ../../../../../../skills/information-context/references/notes.md#основания-и-пересмотр
context-provenance:
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: «краткое summary и ссылка на полное содержимое»; «инъекцию зависимости»; «последовательное раскрытие контекста».
  role: user
  revision: null
- kind: document
  ref: ../../../../../../skills/information-context/references/notes.md
  locator: Основания и пересмотр
  revision: sha256:CBB6680CD396AB15BEDEA997F269B1E04330FBB005AE969704F3577DFC1FDE6A
- kind: document
  ref: https://martinfowler.com/articles/injection.html
  locator: 'Dependency Injection: передача зависимостей и отделение сборки компонентов от использования'
  revision: Прочитано 2026-12-05; редакция страницы не указана
---
# Явные зависимости между документами

Принятое направление реализовано в [рабочем правиле](../../../../../../skills/information-context/references/notes.md#основания-и-пересмотр).
Здесь сохранены основания выбора и границы архитектурной аналогии.

## Основание и проверка

Пользователь назвал это инъекцией зависимости. У
[Martin Fowler](https://martinfowler.com/articles/injection.html) DI описывает
передачу программных зависимостей компоненту с отделением их сборки от использования.
Здесь подтверждён более простой механизм: явная связь документов с указанием
смысла зависимости. Этого достаточно для рабочего правила; название DI остаётся
в истории аналогии. DI также следует различать с DIP из SOLID:
[границы переноса](solid-review.md).

Синтетический случай: сценарий продления ссылается на правило срока хранения
с пояснением, от какого события отсчитывается срок. Читатель видит нужную связь
и может открыть полное правило.
