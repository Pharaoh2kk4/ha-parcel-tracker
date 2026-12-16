# ha-parcel-tracker — где моя посылка (Home Assistant)

Посылки из Китая в Узбекистан без 17TRACK, ключей API и подписок.
Весь Python-код работает **внутри Home Assistant**, отдельный сервер не нужен.

Статус: ранняя версия 0.1.0. Адреса перевозчиков неофициальные и могут
измениться; на настоящих трек-номерах интеграцию ещё нужно проверить.

## Установка из GitHub через HACS

Нужны Home Assistant 2026.1+ и [HACS](https://hacs.xyz).

1. HACS → ⋮ → **Пользовательские репозитории**.
2. Адрес репозитория, тип **Интеграция** → Добавить.
3. Найти «Трекер посылок» → **Скачать** → перезапустить Home Assistant.
4. Настройки → Устройства и службы → **Добавить интеграцию** → «Трекер посылок».
5. Обновите страницу в браузере (Ctrl+F5): на боковой панели появится
   пункт «Посылки».

Ту же карточку можно добавить на любую свою панель:
`type: custom:parcel-tracker-card`.

Без HACS: скопировать `custom_components/parcel_tracker` в
`config/custom_components/` и перезапустить HA.

## Настройка и использование

Действия: `parcel_tracker.add`, `remove`, `refresh`, `set_status`.

```yaml
action: parcel_tracker.add
data:
  number: LP00123456789012
  name: Запчасти для насоса
  alt_number: CC123456789UZ   # если на границе номер сменился
```

Уведомления: импортируйте blueprint
`blueprints/automation/parcel_tracker/notify.yaml`
(Настройки → Автоматизации → Шаблоны → Импортировать, ссылка на файл в GitHub).

## Капча

Если Cainiao показывает капчу, интеграция не пытается её решать или обходить:
она прекращает запросы к нему на 12 часов. Номера формата `…CN` и других стран
параллельно проверяются в Почте Узбекистана. Статус всегда можно посмотреть по
ссылке из карточки и задать вручную действием `parcel_tracker.set_status`.

## Что где лежит

| Путь | Что там |
|---|---|
| `custom_components/parcel_tracker/` | сама интеграция (эту структуру требует HACS) |
| `…/adapters/` | по файлу на перевозчика |
| `…/coordinator.py` | расписание, история, события |
| `…/detector.py`, `normalizer.py`, `timeline.py` | номер → перевозчик, статусы, склейка истории |
| `…/frontend/` | карточка на панели |
| `blueprints/` | шаблон автоматизации уведомлений |
| `tools/check.py` | проверка номера без Home Assistant |
| `tests/` | тесты |

## Что пока не сделано

- China Post / EMS и SF Express напрямую (номера отправляются в Cainiao).
- Карго-компании: нужен список. Новый адаптер — файл в `adapters/`,
  строка в `adapters/__init__.py` и шаблон номера в `detector.py`.
- Номера из писем (IMAP) и Telegram: делаются автоматизацией, которая вызывает
  `parcel_tracker.add`.
- Телефон сохраняется, но ни один из двух адаптеров его не использует.

## Для разработки (Windows)

```powershell
py -3.14 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

```powershell
.venv\Scripts\python -m pytest -q
```

Проверить настоящий номер без Home Assistant:

```powershell
.venv\Scripts\python tools\check.py ВАШ_НОМЕР
```

Перед выпуском: поднять `version` в `manifest.json`
и `CARD_VERSION` в `__init__.py`, создать релиз на GitHub.
