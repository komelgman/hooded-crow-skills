---
document-role: context
context-layer: domain
domains:
- skill-authoring
context-id: proposal-context-progressive-disclosure
context-type: proposal
context-status: accepted
context-summary: Навигация раскрывает контекст по потребности, сохраняя видимыми существенные условия применения.
context-applies-to:
- ../../../../../../skills/information-context/references/discovery.md#уровни-раскрытия
- ../../../../../../skills/information-context/references/organization.md#локальные-карты
context-provenance:
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: «Если это длинное ... краткое summary и ссылка на полное содержимое»; «получаем последовательное раскрытие контекста».
  role: user
  revision: null
- kind: document
  ref: ../../../../../../skills/information-context/references/discovery.md
  locator: Уровни раскрытия
  revision: sha256:8601CBFC254F814238EE18CF862492BB889BD7A3CD037E54E8D27A6E6AD2D6DB
- kind: document
  ref: https://www.nngroup.com/articles/progressive-disclosure/
  locator: Hypertext; Usability Criteria for Progressive Disclosure
  revision: Прочитано 2026-12-05; редакция страницы не указана
---
# Раскрытие контекста по потребности

Принятое направление реализовано в [рабочем правиле](../../../../../../skills/information-context/references/discovery.md#уровни-раскрытия).
Здесь сохранены основания выбора и границы архитектурной аналогии.

## Основание и проверка

[Jakob Nielsen](https://www.nngroup.com/articles/progressive-disclosure/)
описывает переход от первичного представления к нужным подробностям, в том числе
в гипертексте. Для нас полезны ясный выбор следующего материала и сокращение
лишнего чтения. Достаточность сведений оценивается по текущей задаче.

Синтетический случай: краткое правило срока содержит существенное исключение,
а ссылка ведёт к его основаниям. Для общей ориентации хватает краткого содержания;
для проверки решения читатель открывает полный материал.
