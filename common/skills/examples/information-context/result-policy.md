---
document-role: result
context-layer: domain
domains:
  - demo/results
---
> [!agent-navigation]- О документе
> Отсчёт срока после завершения задачи, повторное скачивание и доступ после истечения срока.
> [Записи и источники](<context/result-policy-context.md>)

# Хранение результатов задач

Синтетический пример документа.

## Хранение

Результат успешной задачи доступен 30 суток после её завершения.
После истечения этого срока скачивание недоступно.

## Повторное скачивание

В течение срока хранения результат можно скачивать повторно.

> [!note] Для читателя
> Повторное скачивание не продлевает срок хранения.

> [!agent-question] В какой временной зоне считать начало срока?
> <!-- task-context {"id":"question-retention-timezone","status":"open","applies_to":["#хранение"],"provenance":[{"kind":"dialogue","ref":"sources/synthetic-dialogue.md#message-3","locator":"message-3","role":"user","revision":"synthetic-v2"}]} -->
> Локальное уточнение к правилу отсчёта.
