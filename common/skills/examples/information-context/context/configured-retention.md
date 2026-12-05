---
document-role: context
context-layer: domain
domains:
- demo/results
context-id: fact-retention-constant
context-type: fact
context-status: recorded
context-summary: Константа RetentionPolicy.RETENTION_DAYS равна 30.
context-applies-to:
- ../result-policy.md#хранение
context-provenance:
- kind: code
  ref: ../sources/RetentionPolicy.java
  locator: RetentionPolicy.RETENTION_DAYS
  revision: working-tree:sha256:4501374b055de532f8cc394c13e431a7735f806335561bbfcf9923c673c0566a
---
# Срок в демонстрационном коде

Все сведения синтетические. Проверено значение RetentionPolicy.RETENTION_DAYS
в исходном файле; исполнение очистки работающим сервисом не проверялось.

[Правило хранения](result-policy-context.md) задаёт требование к поведению.
