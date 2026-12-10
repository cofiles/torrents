# TorrentBox

Приложение в стиле DBI для скачивания .torrent файлов из папки `torrents/` этого репозитория.

## Структура
- `torrents/` торрент-файлы. Подпапки (`torrents/Games`, `torrents/Soft`) становятся категориями.
- `src/main.py` код приложения (Python + Flet).
- `.github/workflows/build.yml` сборка .apk и .exe.

## Сборка
1. Залей проект на GitHub.
2. Actions → Build TorrentBox → Run workflow. Через ~15 минут файлы будут в Artifacts.
3. Или создай тег: `git tag v1.0 && git push origin v1.0`. Тогда .apk и .exe появятся в Releases.

## Управление (ПК)
| Клавиша | Действие |
|---|---|
| ↑ ↓ / PgUp PgDn | Навигация |
| Enter | Скачать (выделенный или отмеченные) |
| Insert / Ctrl+M | Отметить |
| Ctrl+F | Поиск |
| Esc | Сбросить поиск |
| F2 | Сортировка |
| F3 | Категория |
| F5 | Обновить |
| F1 | Настройки |

На телефоне: тап выбирает, повторный тап скачивает. Кнопки внизу дублируют клавиши.
