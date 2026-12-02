# Отчёт по ДЗ-2. Одна модель, два интерфейса: Docker и gRPC

## 1. Цель работы

Реализовать сервис генерации текстового описания изображений на основе модели SmolVLM-256M-Instruct, обеспечить доступ к модели через HTTP и gRPC из одного Docker-образа, проверить идентичность результатов и корректность хранения данных.

## 2. Реализация

В рамках работы были реализованы:

- Контракт Protobuf для передачи запросов и ответов.
- HTTP-маршруты GET /health и POST /predict.
- Метод Predict и регистрация обработчика gRPC.
- Обработка некорректных входных данных.
- Два дополнительных теста.
- Dockerfile для запуска обоих сервисов.

## 3. Подготовка и тестирование

Все команды выполняются из директории `homework/02-model-service/starter`.

Скачивание весов модели:

```bash
bash run_tools.sh python download_model.py
```

Генерация классов Protobuf:

```bash
bash run_tools.sh python -m grpc_tools.protoc -Iproto \
  --python_out=. --grpc_python_out=. proto/predict.proto
```

Запуск тестов:

```bash
bash run_tools.sh pytest -q
```

Полученный результат:

```text
Resolved 50 packages in 11ms
Audited 47 packages in 8ms
............................ [100%]
28 passed, 1 warning in 11.03s
```

Все 28 тестов успешно пройдены. Предупреждение StarletteDeprecationWarning связано с использованием библиотеки httpx.

### Собственные тесты

**test_pixel_limit_boundary**

Проверяет принятие PNG-изображения размером 1024 × 1024 пикселей, соответствующего максимально допустимому количеству пикселей — 1 048 576.

Тест обнаруживает ошибку граничного условия при использовании оператора `>=` вместо `>`.

**test_invalid_base64**

Проверяет отклонение Base64-строки корректного изображения, в которую добавлен недопустимый символ `%`.

Тест проверяет, что обработчик возвращает исключение HTTPException с кодом 422. Он обнаруживает нарушение строгой проверки Base64, в частности удаление параметра `validate=True`.

## 4. Контейнеризация

Для обоих сервисов используется один Docker-образ на основе `python:3.13.12-slim`. Зависимости устанавливаются из requirements.txt с использованием дополнительного репозитория CPU-версий PyTorch. Классы Protobuf генерируются при сборке.

Сборка образа:

```bash
docker build -t hw2:model .
```

Образ успешно собран за 70,4 секунды.

Создание общего тома:

```bash
docker volume create hw2-logs
```

Запуск HTTP-контейнера:

```bash
docker run -d --name hw2-http --network hw2-network -p 127.0.0.1:8000:8000 \
  --mount type=bind,source="$PWD/../assets",target=/models,readonly \
  --mount type=volume,source=hw2-logs,target=/logs \
  hw2:model http
```

Запуск gRPC-контейнера:

```bash
docker run -d --name hw2-grpc --network hw2-network -p 127.0.0.1:50051:50051 \
  --mount type=bind,source="$PWD/../assets",target=/models,readonly \
  --mount type=volume,source=hw2-logs,target=/logs \
  hw2:model grpc
```

Проверка HTTP:

```bash
curl http://127.0.0.1:8000/health
```

Результат:

```json
{"ready":true,"model_version":"smolvlm-256m-7e3e67edbbed-caption-v1"}
```

Проверка gRPC:

```bash
docker logs hw2-grpc
```

Результат:

```text
gRPC ready model_version=smolvlm-256m-7e3e67edbbed-caption-v1
```

Оба сервиса успешно запущены.

## 5. Интеграционное тестирование

### 5.1. Сравнение результатов модели

```bash
bash run_tools.sh python check.py \
  --http http://hw2-http:8000 \
  --grpc hw2-grpc:50051 \
  --report state/responses.json
```

Полученный результат:

```text
Resolved 50 packages in 10ms
Audited 47 packages in 9ms
cats-default: In this image we can see two cats on the couch.
bee-24: In this image there are flowers and plants.
candy-24: In this image we can see a hand with some objects on it.
cats-one-token: In
OK: 4 captions × Python/HTTP/gRPC; 6 shared invalid inputs + invalid HTTP base64
```

Подтверждено совпадение текстовых описаний, версий модели и хешей изображений при прямом вызове Python, через HTTP и gRPC. Проверена уникальность идентификаторов сетевых запросов и корректность обработки недопустимых входных данных.

### 5.2. Проверка защиты весов модели от записи

```bash
docker exec hw2-http python -c \
  'from pathlib import Path; Path("/models/write-probe").write_text("x")'
```

Полученная ошибка:

```text
OSError: [Errno 30] Read-only file system: '/models/write-probe'
```

Каталог модели подключён через bind mount в режиме readonly. Запись в каталог невозможна, что соответствует требованиям задания.

### 5.3. Проверка общего журнала

Из файла `state/responses.json` выбран gRPC-запрос с идентификатором:

```text
2eb22f83644949e281e1efbd09e0da39
```

Проверка доступности записи из HTTP-контейнера:

```bash
docker exec hw2-http cat /logs/requests.jsonl | grep "2eb22f83644949e281e1efbd09e0da39"
```

Запись до удаления контейнеров:

```json
{"time": 1796203729.6001701, "protocol": "grpc", "max_new_tokens": 24, "caption": "In this image we can see two cats on the couch.", "model_version": "smolvlm-256m-7e3e67edbbed-caption-v1", "request_id": "2eb22f83644949e281e1efbd09e0da39", "image_sha256": "03e3947df1ec190bbcc1f3cf47e56a5b60f9415be1ba072d1837d49380538b5c"}
```

Наличие записи gRPC в HTTP-контейнере подтверждает использование общего журнала.

### 5.4. Проверка сохранности журнала

Удаление обоих контейнеров:

```bash
docker rm -f hw2-http hw2-grpc
```

Повторное создание HTTP-контейнера:

```bash
docker run -d --name hw2-http --network hw2-network -p 127.0.0.1:8000:8000 \
  --mount type=bind,source="$PWD/../assets",target=/models,readonly \
  --mount type=volume,source=hw2-logs,target=/logs \
  hw2:model http
```

Повторная проверка:

```bash
docker exec hw2-http cat /logs/requests.jsonl | grep "2eb22f83644949e281e1efbd09e0da39"
```

Запись после пересоздания контейнера:

```json
{"time": 1796203729.6001701, "protocol": "grpc", "max_new_tokens": 24, "caption": "In this image we can see two cats on the couch.", "model_version": "smolvlm-256m-7e3e67edbbed-caption-v1", "request_id": "2eb22f83644949e281e1efbd09e0da39", "image_sha256": "03e3947df1ec190bbcc1f3cf47e56a5b60f9415be1ba072d1837d49380538b5c"}
```

Записи полностью совпадают. Docker volume обеспечивает сохранность журнала независимо от жизненного цикла контейнеров.

Удаление повторно созданного контейнера:

```bash
docker rm -f hw2-http
```

### 5.5. Проверка запуска без весов

```bash
empty_dir=$(mktemp -d)
docker run --rm --mount type=bind,source="$empty_dir",target=/models,readonly hw2:model http
```

Полученная ошибка:

```text
FileNotFoundError: Model files missing in /models

ERROR: Application startup failed. Exiting.
```

При отсутствии весов сервис завершает работу с ошибкой. Автоматическое скачивание модели не предусмотрено.

## 6. Заключение

В результате выполнения задания реализован сервис генерации описаний изображений с двумя интерфейсами доступа к модели.

Все 28 тестов успешно пройдены. Интеграционная проверка подтвердила совпадение результатов Python, HTTP и gRPC. Веса модели защищены от записи, журнал сохраняется после удаления контейнеров, а отсутствие файлов модели корректно обрабатывается при запуске.

Все технические требования задания выполнены.