---
document-role: context
context-layer: integration
domains:
  - demo/results
  - demo/notifications
---
# Полный контекст: хранение результатов

Все источники и сведения синтетические.

## Решение: срок хранения

```task-context
{
  "schema_version": 1,
  "id": "decision-retention-30-days",
  "type": "decision",
  "status": "accepted",
  "summary": "Результат успешной задачи доступен 30 суток; повторное скачивание не продлевает срок.",
  "applies_to": [
    "../result-policy.md#хранение"
  ],
  "provenance": [
    {
      "kind": "dialogue",
      "ref": "../sources/synthetic-dialogue.md#message-1",
      "locator": "message-1",
      "role": "user",
      "revision": "synthetic-v1"
    }
  ]
}
```

Основание выбора — прямое требование в демонстрационном сообщении message-1.
Срок внесён в основной документ. Принятие требования само по себе не доказывает
его выполнение работающим сервисом.

## Факт: значение в коде

```task-context
{
  "schema_version": 1,
  "id": "fact-retention-constant",
  "type": "fact",
  "status": "recorded",
  "summary": "Константа RetentionPolicy.RETENTION_DAYS равна 30.",
  "applies_to": [
    "../result-policy.md#хранение"
  ],
  "provenance": [
    {
      "kind": "code",
      "ref": "../sources/RetentionPolicy.java",
      "locator": "RetentionPolicy.RETENTION_DAYS",
      "revision": "working-tree:sha256:4501374b055de532f8cc394c13e431a7735f806335561bbfcf9923c673c0566a"
    }
  ]
}
```

Проверен исходный файл демонстрационного класса. Это факт статического кода;
выполнение очистки файлов и соблюдение срока в работающем сервисе не проверялись.

## Открытый вопрос: напоминание

```task-context
{
  "schema_version": 1,
  "id": "question-retention-reminder",
  "type": "question",
  "status": "open",
  "summary": "Нужно ли уведомлять за сутки до окончания срока хранения?",
  "applies_to": [
    "../result-policy.md#хранение"
  ],
  "provenance": [
    {
      "kind": "dialogue",
      "ref": "../sources/synthetic-dialogue.md#message-2",
      "locator": "message-2",
      "role": "user",
      "revision": "synthetic-v1"
    }
  ]
}
```

Ответ не зафиксирован. Вопрос относится к возможному расширению;
действующий срок хранения и повторного скачивания уже определены.
