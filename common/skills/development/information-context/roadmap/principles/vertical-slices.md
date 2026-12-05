---
document-role: context
context-layer: domain
domains:
- skill-authoring
context-id: proposal-context-vertical-slice-rationale
context-type: proposal
context-status: accepted
context-summary: Предметные срезы связаны с Vertical Slice, чтобы локализовать чтение и изменения вокруг задачи.
context-applies-to:
- ../../../../../../skills/information-context/references/organization.md#предметные-срезы
context-provenance:
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: 'После объяснения пользы Vertical Slice: «тогда зафиксируй, что будет добавить».'
  role: user
  revision: null
- kind: document
  ref: ../../../../../../skills/information-context/references/organization.md
  locator: Предметные срезы; Карта доменов и общий слой
  revision: sha256:788E039D2EC100A06CFC1328C65C29668E60B2103F3DE82ED04E527771829F29
- kind: document
  ref: https://www.jimmybogard.com/vertical-slice-architecture/
  locator: Группировка по оси изменения, зависимости внутри и между срезами
  revision: Прочитано 2026-12-05; редакция страницы не указана
---
# Предметный срез вокруг задачи

Принятое направление реализовано в [рабочем правиле](../../../../../../skills/information-context/references/organization.md#предметные-срезы).
Здесь сохранены основания выбора и границы архитектурной аналогии.

## Основание и проверка

В [описании Jimmy Bogard](https://www.jimmybogard.com/vertical-slice-architecture/)
код группируется вокруг самостоятельных запросов и связанных изменений.
Для документов заимствуем этот способ выбора границ. Организация контекста
сама по себе оставляет архитектуру проектного кода на усмотрение проекта.

Синтетический случай: для хранения результата нужны правило срока, вопрос
о продлении и решение об исключениях. Они образуют один предметный срез
из нескольких файлов. Общее условие доступа имеет своё основное место
и подключается там, где требуется.
