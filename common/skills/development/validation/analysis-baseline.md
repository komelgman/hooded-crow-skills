---
document-role: context
context-layer: domain
domains: ["validation"]
---
> [!agent-navigation]- О документе
> Фактические потребители общего кода и отличие действующего JSON-контракта от неподключённой проверки.
> [Записи и источники](<analysis-baseline.md>)

# Основания проверок и текущие потребители

Область `validation`: сбор тестов, изоляция, таймауты, реестр, CLI-контракты
и автономные копии. Правила написания инструкций относятся к `skill-authoring`.

## Единый вход проверки

```task-context
{
  "schema_version": 1,
  "id": "fact-current-validation-entrypoint",
  "type": "fact",
  "status": "recorded",
  "summary": "check_skills.py исполняет общий слой и наборы зарегистрированных скиллов, проверяя также их автономные копии.",
  "applies_to": [
    "../../check_skills.py",
    "../../README.md#проверки"
  ],
  "provenance": [
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/check_skills.py",
      "locator": "main: execute_suite и check_installed_copy",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    },
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/validation.py",
      "locator": "execute_suite, check_installed_copy",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

Потребители общего кода в действующем сценарии:

| Решение | Текущий потребитель |
|---|---|
| [check_skills.py](../../check_skills.py) | Обязательная команда из AGENTS.md |
| [validation.py](../../validation.py), [test_worker.py](../../test_worker.py) | Сбор, исполнение и машинный итог тестовых наборов |
| [test_environments.py](../../test_environments.py) | Подготовка и выбор окружений раннером |
| [processes.py](../../processes.py) | Запуск и очистка дочерних процессов validation |
| [validate_contract.py](../../validate_contract.py), [describe.schema.json](../../describe.schema.json) | Проверки реального `--describe` автономных команд |
| [documentation.py](../../documentation.py) | Проверка оглавлений установочных инструкций в общем наборе |
| [artifact_paths.py](../../artifact_paths.py), [file_lock.py](../../file_lock.py) | Каталоги и завершение отчётов раннера, сериализация файловых операций |

Тестовая инфраструктура эксплуатируется командой проверки, даже когда
не входит в runtime устанавливаемого скилла. Реестр является источником
состава пакетов и команд; карта не дублирует этот список.

## Реальные форматы JSON

```task-context
{
  "schema_version": 1,
  "id": "fact-current-json-contracts",
  "type": "fact",
  "status": "recorded",
  "summary": "validate_describe используется проверкой установки; конверт результата версии 1.0 формируется командами Information Context.",
  "applies_to": [
    "../../describe.schema.json",
    "../../execution-result.schema.json",
    "../../../../skills/information-context/scripts/context_support.py"
  ],
  "provenance": [
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/validation.py",
      "locator": "check_installed_copy: validate_describe",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    },
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/skills/information-context/scripts/context_support.py",
      "locator": "result_envelope",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

Схема результата описывает существующий конверт, поэтому остаётся в `common`.
Проверяющая функция `validate_execution_result` не вызывается текущим раннером
или скиллами; она сохранена как [отдельный пример](../../examples/execution-result/README.md).
Она не является автоматически включённой проверкой и не заменяет полный
JSON Schema-валидатор. Генератор SVG также находится с
[примерами оформления](../../examples/information-design/README.md).

## Границы подтверждения

Карта потребителей установлена чтением импортов, вызовов и команды проверки
на указанной ревизии. Она не доказывает успешный будущий прогон или работу
на всех ОС. При изменении entrypoints, импортов или реестра пересмотрите
эту карту; сведения о конкретном прогоне храните в его отчёте.
