---
document-role: context
context-layer: common
domains: []
---
> [!agent-navigation]- О документе
> Согласование областей рабочего контекста и границы, отделяющей примеры общей разработки от действующих решений.
> [Записи и источники](<project-context.md>)
>
> **Навигация:**
> - [Соглашения общего слоя](#соглашения-общего-слоя) — строка 17
> - [Организация рабочего контекста](#организация-рабочего-контекста) — строка 22
> - [Примеры отдельно от эксплуатации](#примеры-отдельно-от-эксплуатации) — строка 61
> - [Автономные пакеты](#автономные-пакеты) — строка 109
> - [Границы источников](#границы-источников) — строка 143

# Соглашения общего слоя

Полные записи действующих договорённостей. Предметные правила и код остаются
у своих владельцев; карта [common](../../README.md) даёт входы по областям.

## Организация рабочего контекста

```task-context
{
  "schema_version": 1,
  "id": "decision-common-context-organization",
  "type": "decision",
  "status": "accepted",
  "summary": "Рабочий common организуется по областям разработки, проверки и хранения, с навигацией, источниками и структурированными записями.",
  "applies_to": [
    "../../README.md",
    "../README.md",
    "README.md"
  ],
  "provenance": [
    {
      "kind": "dialogue",
      "ref": "Codex: организация common в hooded-crow-skills, 2026-12-04",
      "locator": "ок реорганизуй",
      "role": "user",
      "revision": null
    },
    {
      "kind": "dialogue",
      "ref": "Codex: организация common в hooded-crow-skills, 2026-12-04",
      "locator": "Рекомендую начать с карты и темы выбора каталогов, проверить поиск и навигацию, затем распространить подход на остальные материалы.",
      "role": "assistant",
      "revision": null
    }
  ]
}
```

Пользователь согласовал реорганизацию после оценки по Information Context.
Технические ID `skill-authoring`, `validation`, `artifact-storage` выбраны
при реализации согласованных областей. Это классификация, а не новые API.
Существующие правила сохраняются в предметных документах; код и работающие
команды не перемещаются ради совпадения дерева и классификации.

## Примеры отдельно от эксплуатации

```task-context
{
  "schema_version": 1,
  "id": "decision-examples-outside-live-context",
  "type": "decision",
  "status": "accepted",
  "summary": "Примеры общей разработки в common/skills/examples отделены от действующих решений и не задают обязательный подход.",
  "applies_to": [
    "../examples/README.md",
    "../README.md",
    "../../README.md"
  ],
  "provenance": [
    {
      "kind": "dialogue",
      "ref": "Codex: организация common в hooded-crow-skills, 2026-12-04",
      "locator": "и на текущий момент не сипользуемые скрипты из коммон в примеры - чтобы если понадобится можно было посмотеть на такие решения или выбрать новые подходящие",
      "role": "user",
      "revision": null
    },
    {
      "kind": "dialogue",
      "ref": "Codex: организация common в hooded-crow-skills, 2026-12-04",
      "locator": "то есть чтобы они явно были отделены от полезного контекста кторый эксплауатирется",
      "role": "user",
      "revision": null
    },
    {
      "kind": "dialogue",
      "ref": "Codex: организация common в hooded-crow-skills, 2026-12-04",
      "locator": "Как у тебя есть там Development, рядом Examples. Не на высоком уровне Examples.",
      "role": "user",
      "revision": null
    }
  ]
}
```

`common/skills/examples/` — область примеров общей разработки, рядом с
`development/`. Для текущих записей поиск ограничивается `common/skills/development`. Потребитель означает реальный
вызов, действующий контракт или необходимую проверку текущего сценария;
само наличие теста рядом с заготовкой не делает её эксплуатируемой.
Пример можно изучить, адаптировать или заменить. При появлении потребителя
нужны проверка подхода и обновление карты; импортировать примеры из рабочего
кода ради формального использования не следует.

## Автономные пакеты

```task-context
{
  "schema_version": 1,
  "id": "fact-standalone-skill-packages",
  "type": "fact",
  "status": "recorded",
  "summary": "Устанавливаемые скиллы содержат собственные runtime-ресурсы и не импортируют common.",
  "applies_to": [
    "../../../skills",
    "../tests/test_standalone_skill_contracts.py"
  ],
  "provenance": [
    {
      "kind": "document",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/AGENTS.md",
      "locator": "Пакеты не импортируют common и не требуют исходный checkout",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    },
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/tests/test_standalone_skill_contracts.py",
      "locator": "StandaloneSkillContractTest.test_skill_scripts_do_not_reference_common_directory",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

Это действующее соглашение репозитория и проверяемое ограничение, а не
заявление о любой сторонней установке. Пересмотр потребуется при изменении
модели поставки; один перенос примеров это соглашение не меняет.

## Границы источников

Версии кодовых и документальных источников привязаны к проверенному коммиту.
Для сообщений приведены точные фрагменты текущего диалога, роли авторов и
`revision: null`: доступного ID сообщения и версионируемого экспорта диалога нет.
Принятое решение не подменяет подтверждение выполненной проверки или публикации.
