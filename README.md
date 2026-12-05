# CAD — этап 1

Редактор отдельной параметрической детали. Строит прямоугольные и круглые профили в плоскости XY, выдавливает их по +Z и вычитает профиль из тела. Размеры редактируются в дереве, сохранение использует JSON, геометрия экспортируется в STEP и STL.

## Запуск

Нужен Python 3.10+ с доступными модулями FreeCAD, Part, Mesh, MeshPart и PySide6. Геометрия работает через привязки FreeCAD к OCCT. Окно редактора отдельное. Нативный SDK Qt и OCCT для этого этапа не требуется. На Linux используй Python из окружения с установленными привязками, включая подходящий ABI Python и путь к библиотекам FreeCAD.

На Windows с FreeCAD 1.1 можно взять его Python. Запускай команды из корня репозитория.

```powershell
$cadPython = 'C:\Program Files\FreeCAD 1.1\bin\python.exe'
cmake -S . -B build "-DPython3_EXECUTABLE=$cadPython"
ctest --test-dir build -C Release --output-on-failure
& $cadPython -m cadstage plate build/plate.json
& $cadPython -m cadstage gui build/plate.json
```

На Linux, где `python3` уже видит указанные модули:

```sh
cmake -S . -B build -DPython3_EXECUTABLE="$(command -v python3)"
ctest --test-dir build -C Release --output-on-failure
python3 -m cadstage plate build/plate.json
python3 -m cadstage gui build/plate.json
```

В дереве выбери «Окружность отверстия», поставь диаметр 8 мм и нажми «Применить». В строке состояния объём изменится с 7141,095 до 7049,204 мм³. Ctrl+Z вернёт исходный размер. Ctrl+S сохраняет историю, а «Экспорт» сохраняет построенное тело. Из CLI доступны также `measure файл.json` и `export файл.json результат.step` или `результат.stl`.

## API

`python -m cadstage serve` принимает один JSON-объект на строку. Пример запроса:

```json
{"id":1,"method":"feature.update","params":{"id":"hole","parameters":{"diameter":8}}}
```

Сначала открой деталь через `document.open` с параметром `path`. `capabilities.list` возвращает типы и схемы операций. `transaction.apply` принимает массив `operations` из объектов с `method` и `params` и фиксирует пакет после успешного перестроения. Для записи через API можно передать `expectedRevision`. Протокол отдаёт новую ревизию и результат или структурированную ошибку. Тест в `tests/test_stage1.py` показывает создание всей пластины через API.

Новую операцию подключай через `TYPES` в `document.py`, а новый формат экспорта через `EXPORTERS` в `geometry.py`. Обёртка OCCT изолирована в `geometry.py`. С каждым изменением пока пересчитывается вся небольшая цепочка построений. Формулы, привязки к отдельным граням и эскизы с решателем относятся к дальнейшим этапам.
