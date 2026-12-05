---
document-role: context
context-layer: domain
domains:
- skill-authoring
context-id: proposal-context-shared-knowledge-rationale
context-type: proposal
context-status: accepted
context-summary: Общее знание имеет одно основное место; краткие пояснения у потребителей сохраняют смысл и условия применения.
context-applies-to:
- ../../../../../../skills/information-context/references/organization.md#локальные-карты
- ../../../../../../skills/information-context/references/notes.md#основания-и-пересмотр
context-provenance:
- kind: dialogue
  ref: Обсуждение доработки Information Context, 2026-12-05
  locator: «короткая, но очень важная информация, которая нужна в контексте нескольких вещей» может быть вынесена в отдельный файл; отдельный файл может иметь другой тип документа.
  role: user
  revision: null
- kind: document
  ref: ../../../../../../skills/information-context/references/organization.md
  locator: Общий слой; Локальные карты
  revision: sha256:788E039D2EC100A06CFC1328C65C29668E60B2103F3DE82ED04E527771829F29
- kind: document
  ref: https://pragprog.com/tips/
  locator: 'Tips 11 и 15: применение DRY к документам и единственное авторитетное представление знания'
  revision: Прочитано 2026-12-05; редакция страницы не указана
---
# Одно основное место для общего знания

Принятое направление реализовано в [рабочем правиле](../../../../../../skills/information-context/references/organization.md#локальные-карты).
Здесь сохранены основания выбора и границы архитектурной аналогии.

## Основание и проверка

[The Pragmatic Programmer, советы 11 и 15](https://pragprog.com/tips/)
распространяют DRY на документацию и единицы знания. В нашей адаптации главное —
согласованное сопровождение знания и его области действия.

Синтетический случай: две фичи используют общее условие доступа. Его изменение
обновляет основной файл; у обеих фич остаются понятные ссылки. Похожие по тексту
правила разных областей сохраняют собственные основания и границы применимости.
