---
document-role: context
context-layer: domain
domains:
- skill-authoring
context-id: proposal-context-object-indexes
context-type: proposal
context-status: accepted
context-summary: Для фич согласованы каталог описаний, теги Obsidian в местах упоминаний и штатный поиск; отдельный индекс отложен.
context-applies-to:
- ../../../../../skills/information-context/references/features.md
context-provenance:
- kind: dialogue
  ref: Обсуждение организации контекста курсового проекта, 2026-12-05
  locator: Предложение пользователя о предметных указателях
  role: user
  revision: null
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: 'Пользователь: иметь файл с описанием всех фич, но без указатель, где эти фичи упоминаются; имя, идентификатор фичи, и скриптом ищешь; возможно даже какой-то индексатор'
  role: user
  revision: null
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: 'Пользователь: зафиксировать документации пока размышления на тему как можно сделать проще поиск по фичам но делать пока не будем подумаем'
  role: user
  revision: null
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: 'Пользователь: по фичам. Использую теги Obsidian, чтобы обозначить место в документе, где есть упоминание фичи и потом стандартными способами поиск. Пока так.'
  role: user
  revision: null
---
# Поиск по фичам

Согласован и внесён в [инструкцию](../../../../../skills/information-context/references/features.md)
минимальный вариант: каталог ID, названий и описаний фич, теги у содержательных
упоминаний и штатный поиск Obsidian. В каталоге нет списков упоминаний.
Пример новой схемы — `#feature/result-retention`; существующие теги сохраняются.
Тег не заменяет статус реализации и не является постоянным якорем раздела.

Отдельный поисковый скрипт и индексатор не создаются. Предыдущие варианты
разметки и генерации остаются идеями для возможного пересмотра, а не планом
немедленной разработки. [Вопрос о пользе и стоимости](questions/feature-search-value.md)
отложен до опыта применения.
