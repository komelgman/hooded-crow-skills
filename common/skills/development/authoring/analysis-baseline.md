---
document-role: context
context-layer: domain
domains: ["skill-authoring"]
---
> [!agent-navigation]- О документе
> Версии источников требований к метаданным и размещению истории разработки.
> [Записи и источники](<analysis-baseline.md>)

# Основания правил разработки скиллов

Область `skill-authoring`: формат пакета, оформление инструкций, зависимости,
история решений и синтетические данные. Исполнение тестов принадлежит
`validation`, физическое хранение результатов — `artifact-storage`.

## Метаданные пакетов

```task-context
{
  "schema_version": 1,
  "id": "fact-skill-authoring-metadata",
  "type": "fact",
  "status": "recorded",
  "summary": "В проекте имя пакета совпадает с name, а description ограничен 200 символами.",
  "applies_to": [
    "../../README.md#оформление-скиллов",
    "../README.md"
  ],
  "provenance": [
    {
      "kind": "document",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/README.md",
      "locator": "Оформление скиллов",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    },
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/validation.py",
      "locator": "skill_metadata",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

Основной текст требований остаётся в [инструкции разработчика](../../README.md#оформление-скиллов).
Запись указывает основание и проверяющую реализацию, не копирует весь контракт.
При смене формата метаданных или способа установки нужно сверить инструкцию,
`skill_metadata` и проверки автономной копии.

## Размещение истории и планов

```task-context
{
  "schema_version": 1,
  "id": "fact-skill-development-materials",
  "type": "fact",
  "status": "recorded",
  "summary": "Основания, история и будущие работы хранятся вне устанавливаемых пакетов в материалах разработки.",
  "applies_to": [
    "../README.md",
    "../../README.md#разработка-и-история-решений"
  ],
  "provenance": [
    {
      "kind": "document",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/development/README.md",
      "locator": "Назначение analysis-baseline.md, roadmap.md и implementation.md",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    },
    {
      "kind": "document",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/AGENTS.md",
      "locator": "Планы, история разработки и внутренние проверки остаются вне пакетов",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

Внутренние заметки получают `document-role: context`; инструкции для читателя —
`result`. Классификация не превращает пример или будущую возможность в правило.
Общий выбор структуры и границы примеров зафиксированы в
[соглашениях проекта](../project-context.md).

## Целевые платформы по умолчанию

2026-12-04 пользователь потребовал закрепить Windows, Linux и macOS как
целевые платформы по умолчанию. Прежнее «по возможности» в инструкции разработки
заменено требованием; исключения обосновываются назначением. Это принятое правило
разработки, а не утверждение, что текущие пакеты прошли проверки на всех ОС.
