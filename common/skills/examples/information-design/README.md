# Генератор примеров Information Design

Скрипт воспроизводит редактируемые SVG из `skills/information-design/assets/`.
Данные синтетические; это способ построить учебные образцы, не обязательный
рендерер для будущих скиллов и не часть runtime пакета.

Из корня репозитория, Python 3.10+:

```bash
python3 common/skills/examples/information-design/build_visual_examples.py --output-dir /absolute/example/svg
```

Без `--output-dir` обновляет SVG в `skills/information-design/assets/`.
PNG этот скрипт не создаёт: их нужно отдельно отрендерить и проверить.
Файлы SVG в устанавливаемом пакете сохранены; их расположение не изменилось.
Другой инструмент или подход можно выбрать по требованиям новой задачи.
