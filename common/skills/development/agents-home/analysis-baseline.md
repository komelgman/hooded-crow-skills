---
document-role: context
context-layer: domain
domains: ["artifact-storage"]
---
> [!agent-navigation]- О документе
> Проверенное поведение селектора, управляемого хранилища и границы известной совместимости.
> [Записи и источники](<analysis-baseline.md>)

# Agents Home: исходное состояние

Дата фиксации: 2026-12-04. Основание — запрос пользователя опубликовать
самостоятельный Agents Home и сохранить тему общего контракта выбора каталогов.

## Проверенные исходники

Текущая публикация: `skills/agents-home/SKILL.md`,
`scripts/select_output_dir.py`, `scripts/artifact_paths.py`, `scripts/file_lock.py`
и `tests/test_select_output_dir.py` внутри пакета. Общая реализация доступна
в `common/skills/artifact_paths.py`. Runtime-код перенесён без изменения поведения.
Из справочника хранения исключены примеры отдельных интеграций; общие правила сохранены.
Хеши импортированных исполняемых исходников:

- `skills/agents-home/scripts/artifact_paths.py`: `893c4f4e052c759d8b67987d904d5f8b5179a63ec5086cf49b7f3ec7c91b00c7`
- `skills/agents-home/scripts/file_lock.py`: `a4f513636db6e4c5392642c981b29d899ae563697cd1bcf7bc90841f45ff5f59`
- `skills/agents-home/scripts/select_output_dir.py`: `6a5420774c520eb535f2df7cecefe9a58c71798bc145474f8235f4e1cc7e67d9`

## Подтверждённое поведение

```task-context
{
  "schema_version": 1,
  "id": "fact-agents-home-directory-selection",
  "type": "fact",
  "status": "recorded",
  "summary": "Селектор отдаёт явный или проектный путь; для назначения по умолчанию использует собственное управляемое хранилище.",
  "applies_to": [
    "../../../../skills/agents-home/SKILL.md",
    "../../artifact-storage.md"
  ],
  "provenance": [
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/skills/agents-home/scripts/select_output_dir.py",
      "locator": "main",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    },
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/skills/agents-home/scripts/artifact_paths.py",
      "locator": "resolve_artifact_dir, resolve_persistent_dir",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

- Селектор сначала возвращает явный абсолютный `--output-dir`, затем
  `--project-output-dir`; наличие и подготовка этих путей самим селектором
  не подтверждаются. Возвращаются `output_dir` и `source`.
- Для назначения по умолчанию требуются `--skill`, `--scope` и абсолютный
  `--project-root`. Используются `resolve_artifact_dir` или `resolve_persistent_dir`.
- Управляемое хранилище читает `AGENTS_HOME` либо выбирает `.agents-home` проекта.
  Завершение и очистка используют маркер `.agents-run.json` со схемой `agents-home/1`.
- Пакет автономен: его исполняемый код импортирует только собственные модули
  и стандартную библиотеку Python; обязательной зависимости от другого скилла нет.
- Общий формат результата селектора ещё не отделяет выбор назначения от
  подготовки и жизненного цикла хранилища. Совместимость с другим провайдером
  и полный состав потребителей пока не исследованы.

## Открытая тема

Текущие изменения срока хранения и бюджета runs описаны в
[реализации](implementation.md); исходные наблюдения выше относятся к указанной
исторической ревизии.

```task-context
{
  "schema_version": 1,
  "id": "fact-current-artifact-storage-provider",
  "type": "fact",
  "status": "recorded",
  "summary": "Текущая реализация использует AGENTS_HOME, .agents-home и маркер agents-home/1 для управляемого хранения.",
  "applies_to": [
    "../../artifact-storage.md",
    "roadmap.md"
  ],
  "provenance": [
    {
      "kind": "code",
      "ref": "https://github.com/komelgman/hooded-crow-skills/blob/b82eed616e55c279c1236a092f6ec22d3c097b45/common/skills/artifact_paths.py",
      "locator": "resolve_work_base, _write_marker, cleanup_runs, finish_artifact_dir",
      "revision": "b82eed616e55c279c1236a092f6ec22d3c097b45"
    }
  ]
}
```

[Roadmap общего контракта](roadmap.md) фиксирует вопросы и сценарии будущей
проработки. Это не принятое архитектурное решение и не изменение поведения.
