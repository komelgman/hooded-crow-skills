---
document-role: context
context-layer: domain
domains:
- demo/results
context-id: decision-retention-30-days
context-type: decision
context-status: accepted
context-summary: Результат успешной задачи доступен 30 суток; повторное скачивание не продлевает срок.
context-applies-to:
- ../result-policy.md#хранение
context-provenance:
- kind: dialogue
  ref: ../sources/synthetic-dialogue.md#message-1
  locator: message-1
  role: user
  revision: synthetic-v1
---
# Срок хранения результата

#feature/result-retention

Все сведения синтетические.

## Решение: срок хранения

Результат успешной задачи доступен 30 суток; повторное скачивание не продлевает срок.
Основание — требование message-1. Принятие правила не подтверждает работу сервиса.

[Наблюдение исходного кода](configured-retention.md) проверяется отдельно.
