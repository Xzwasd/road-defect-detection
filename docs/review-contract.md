# Контракт

Исходный results.json остаётся массивом записей ImageResult: image_name,
output_path, detections. Поля каждой рамки: class_id, class_name, bbox xyxy
в пикселях ориентированного снимка, числовой confidence от 0 до 1.

Отдельный результат проверки: объект `schema_version: 2` и массив `images`.
Запись содержит поля V1 плюс image_id, revision. Номер 0 означает отсутствие
сохранённой проверки. В каждой рамке дополнительно есть box_id,
prediction_id (null для ручного объекта), source (model, human, manual),
decision (pending, confirmed, edited, added). Отклонённые остаются в БД,
но не входят в активный JSON. Разметка может быть пустой.

```json
{"schema_version":2,"images":[{"image_id":"image-01","revision":2,
"image_name":"road.jpg","output_path":"outputs/run/reviewed/image-01/rev-2.jpg",
"detections":[{"box_id":"pred-01","prediction_id":"pred-01","source":"model",
"decision":"confirmed","class_id":4,"class_name":"Pothole","confidence":0.91,"bbox":[100,120,250,300]},
{"box_id":"manual-01","prediction_id":null,"source":"manual","decision":"added",
"class_id":0,"class_name":"longitudinal crack","confidence":null,"bbox":[340,112,390,320]}]}]}
```

Число снимков не равно числу рамок. Счётчик объектов учитывает активные
ручные и изменённые рамки, а средняя уверенность использует только
числовые оценки модели. При отсутствии оценок интерфейс показывает
«Нет оценок модели». Фото, где отклонены все объекты, не исчезает.
Двойной сценарий (три предложения, подтверждение + отклонение +
изменение + новая рамка) даёт три активных объекта, одну оценку.

Интеграция проверена для базовой аналитики и JSON. Автономные реализации
ZIP/PDF Dev 2 в снимке отсутствуют; при подключении они должны брать
тот же набор images и различать режимы и ревизии в ключах кэша.
