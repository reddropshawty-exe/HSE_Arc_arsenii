# Лабораторная работа №3. Принципы проектирования на уровне методов и классов

## Титульный блок

| Поле | Значение |
|---|---|
| **Учащийся** | Оборин Арсений Алексеевич |
| **Группа** | РИС 23-2 |
| **Вариант** | Индивидуальный проект (ВКР) — «Интеллектуальная система анализа инцидентов» |
| **Ссылка на работу №1** | [LAB_1_REPORT.md](../../Lab%20Work%20%E2%84%961/docs/LAB_1_REPORT.md) |
| **Ссылка на работу №2** | [LAB_2_REPORT.md](../../Lab%20Work%20%E2%84%962/docs/LAB_2_REPORT.md) |
| **Хранилище** | [github.com/reddropshawty-exe/HSE_Arc_arsenii](https://github.com/reddropshawty-exe/HSE_Arc_arsenii) |
| **Выбранный вариант использования** | UC-09 [FR-09] Обогащение обращений через локальную LLM |

**Тема:** Использование принципов проектирования на уровне методов и классов.

**Цель:** Получить опыт проектирования и реализации модулей с использованием принципов KISS, YAGNI, DRY, SOLID и других.

---

## Краткое описание выбранного варианта использования

Сценарий **UC-09 [FR-09] «Обогащение обращений через локальную LLM»** отвечает за извлечение нового структурированного признака (`Boolean`, `Numeric` или `Text`) из неструктурированных текстов тикетов по пользовательской инструкции. Он выбран как наиболее насыщенный деловой логикой: включает проверку достаточности контекста (`Тема + (Описание или Диалог)`), строгую типизированную валидацию JSON-ответа без неявных приведений, изоляцию сбоев на уровне отдельного тикета (`NFR-05`) и асинхронную обработку. В реализации участвуют `Web UI`, `Core Backend API` (`AnalyticsController`, `JobPublisher`), `Task Broker (Redis 7)`, `Enrichment & Audit Worker` (`TaskConsumer`, `EnrichmentService`, `OllamaClient`, `ResultRepository`), `Domain Model` (`Ticket`, `CustomFieldSpec`, `validate_value`) и `PostgreSQL 16`.

---

## Оглавление

1. [Диаграмма контейнеров](#1-диаграмма-контейнеров)
2. [Диаграмма компонентов](#2-диаграмма-компонентов)
3. [Диаграмма последовательности](#3-диаграмма-последовательности)
4. [Модель базы данных](#4-модель-базы-данных)
5. [Применение основных принципов разработки](#5-применение-основных-принципов-разработки)
6. [Дополнительные принципы разработки](#6-дополнительные-принципы-разработки)

---

## 1. Диаграмма контейнеров

За основу взята диаграмма контейнеров из работы №2 ([02-containers.puml](docs/c4/02-containers.puml)). На обновлённой диаграмме ([01-containers-highlighted.puml](diagrams/01-containers-highlighted.puml)) цветом выделен детализируемый контейнер **`Enrichment & Audit Worker`**, выполняющий пакетное обогащение обращений через локальную LLM.

![Диаграмма контейнеров](./diagrams/01-containers-highlighted.png)

**Детализируемый контейнер:** `Enrichment & Audit Worker` (`Python 3.11 / Celery`) — асинхронно забирает задачи из очереди `Redis 7`, читает тикеты из `PostgreSQL 16`, обращается к `LLM Inference Server (Ollama)` и сохраняет извлечённые значения и статусы.

---

## 2. Диаграмма компонентов

Ниже представлена диаграмма компонентов контейнера **`Enrichment & Audit Worker`** ([02-components-highlighted.puml](diagrams/02-components-highlighted.puml)) с выделением компонентов, непосредственно реализующих сценарий `UC-09 [FR-09]`.

![Диаграмма компонентов](./diagrams/02-components-highlighted.png)

| № | Компонент | Роль | Функциональное требование | Файл с кодом |
|---|---|---|---|---|
| [1] | `TaskConsumer` | Worker / Consumer | FR-09 (оркестрация очереди) | `src/ui/app.py` (в целевой архитектуре — Celery Worker) |
| [2] | `EnrichmentService` | Application Service | FR-09, NFR-05 | `src/application/enrichment_service.py` |
| [3] | `Domain Model` (`Ticket`, `validate_value`) | Domain Model / Rules | FR-09, NFR-01 | `src/domain/entities.py`, `src/domain/results.py`, `src/domain/ports.py` |
| [4] | `OllamaClient` | Integration (`ILLMClient`) | FR-09, NFR-02 | `src/infrastructure/llm/ollama_client.py` |
| [5] | `ResultRepository` | Repository | FR-09, NFR-01 | `src/application/workspace_service.py` (в целевой архитектуре — SQLAlchemy) |

---

## 3. Диаграмма последовательности

На диаграмме ([03-sequence.puml](diagrams/03-sequence.puml)) показан полный сквозной цикл выполнения **`UC-09 [FR-09]`** с использованием действительных контейнеров и компонентов модели C4.

![Диаграмма последовательности](./diagrams/03-sequence.png)

**Пояснения к сценарию:**

Аналитик запускает обогащение в `Web UI`, после чего `AnalyticsController` через `JobPublisher` ставит задачу в `Redis 7` и сразу возвращает `202 Accepted` с `job_id`. Воркер (`TaskConsumer`) вычитывает задание, загружает тикеты из `PostgreSQL 16` через `ResultRepository` и вызывает `EnrichmentService.enrich_tickets()`. Внутри цикла для каждого тикета выполняется ветвление `alt`: если `ticket.has_sufficient_content()` возвращает `False`, модель не вызывается и фиксируется статус `INSUFFICIENT_CONTENT`; иначе `OllamaClient.extract_field()` отправляет запрос в `Ollama`. При успешном JSON-ответе `validate_value()` проверяет тип поля (`SUCCESS`), а при ошибке сети или неверном типе (`alt`) перехватывается исключение и сохраняется `ERROR` со значением `None`, не прерывая обработку остальных тикетов пакета (`NFR-05`).

---

## 4. Модель базы данных

В текущем MVP-прототипе рабочие данные хранятся в памяти сессии (`st.session_state`), а для целевой многоконтейнерной архитектуры спроектировано хранилище на базе `PostgreSQL 16 + pgvector` (см. ЛР №2). Это позволяет сохранять снимки выгрузок, результаты обогащения с историей статусов/ошибок и векторные эмбеддинги базы знаний между сеансами. Исходник диаграммы: [04-erd.puml](diagrams/04-erd.puml).

![База данных](./diagrams/04-erd.png)

```mermaid
erDiagram
    DATASET_SNAPSHOT ||--|{ TICKET : "содержит"
    DATASET_SNAPSHOT ||--o{ AUDIT_CLUSTER_RUN : "проверяется"
    TICKET ||--o{ EXTRACTION_RESULT : "обогащается"
    CUSTOM_FIELD_SPEC ||--o{ EXTRACTION_RESULT : "определяет"
    KNOWLEDGE_CATEGORY ||--o{ KNOWLEDGE_CATEGORY : "иерархия"

    DATASET_SNAPSHOT {
        uuid id PK
        varchar source_type "NOT NULL"
        varchar source_name "NOT NULL"
        int row_count "NOT NULL"
        timestamp created_at "NOT NULL"
    }
    TICKET {
        uuid id PK
        uuid snapshot_id FK "NOT NULL"
        varchar external_ticket_id "NOT NULL"
        text subject "NOT NULL"
        text description
        text dialogue
        varchar label
        boolean verified "NOT NULL"
    }
    CUSTOM_FIELD_SPEC {
        uuid id PK
        varchar name UK "NOT NULL"
        varchar field_type "NOT NULL"
        text prompt_instruction "NOT NULL"
    }
    EXTRACTION_RESULT {
        uuid id PK
        uuid ticket_id FK "NOT NULL"
        uuid field_spec_id FK "NOT NULL"
        jsonb value_json
        varchar status "NOT NULL"
        text error_message
        varchar model_name
        timestamp updated_at "NOT NULL"
    }
    KNOWLEDGE_CATEGORY {
        uuid id PK
        uuid parent_id FK
        varchar code UK "NOT NULL"
        varchar title "NOT NULL"
        text regulation_text
        vector embedding
    }
    AUDIT_CLUSTER_RUN {
        uuid id PK
        uuid snapshot_id FK "NOT NULL"
        varchar category_name "NOT NULL"
        varchar algorithm "NOT NULL"
        float silhouette_score
        timestamp created_at "NOT NULL"
    }
```

**Пояснения:**

Модель содержит 6 сущностей: `DATASET_SNAPSHOT` хранит метаданные загруженной выгрузки и связан с `TICKET` как `1..*` (один снимок содержит не менее одного тикета) и с `AUDIT_CLUSTER_RUN` как `0..*` (аудит запускается по желанию). Каждый `TICKET` и каждая спецификация `CUSTOM_FIELD_SPEC` связаны с `EXTRACTION_RESULT` как `0..*`, что позволяет извлекать несколько разных признаков для одного тикета с фиксацией статуса и ошибок. `KNOWLEDGE_CATEGORY` имеет рекурсивную связь `0..*` для представления дерева категорий и регламентов.

---

## 5. Применение основных принципов разработки

Сквозной срез `UC-09 [FR-09]` и смежные модули в `src/` проверены на практике автоматическими тестами: запуск `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python run_tests.py` успешно прошёл (`Ran 104 tests in 22.237s — OK`).

| Принцип | Где применён | Что даёт |
|---|---|---|
| **KISS** | `src/domain/results.py` (`validate_value`) | Простая и прозрачная проверка типов без неявных приведений и сложных фабрик |
| **YAGNI** | `src/config.py` + `config.toml` | Отказ от преждевременного RBAC, обратной записи в YouTrack и брокера в MVP |
| **DRY** | `src/domain/entities.py` (`Ticket.to_flat_dict`) | Единое формирование плоских колонок для UI, Pandas-аналитики и XLSX-экспорта |
| **SRP** | `src/application/enrichment_service.py` vs `ollama_client.py` | Отделение оркестрации пакета от протокола HTTP-вызова LLM |
| **OCP** | `src/infrastructure/audit/factory.py` | Добавление новых алгоритмов кластеризации/векторизации без правки сервиса аудита |
| **LSP** | `src/infrastructure/knowledge/similarity.py` | Взаимозаменяемые адаптеры `TfidfSimilarity` и `SentenceTransformerSimilarity` |
| **ISP** | `src/domain/ports.py` | Разделение портов на узкие интерфейсы `ILLMClient`, `IVectorStore`, `IClusterEngine` |
| **DIP** | `src/application/enrichment_service.py`, `src/bootstrap.py` | Сервисы зависят от абстракций (`ILLMClient`), адаптеры внедряются снаружи |

### 5.1 KISS — «делай проще»

**Где:** [`src/domain/results.py`](../src/domain/results.py#L25-L35).

```python
def validate_value(value: Any, field_type: str) -> Any:
    """Никаких неявных преобразований строк, bool и нечисловых значений."""
    if value is None:
        return None
    if field_type == "boolean" and type(value) is bool:
        return value
    if field_type == "numeric" and type(value) in (int, float) and math.isfinite(value):
        return float(value)
    if field_type == "text" and type(value) is str:
        return value.strip() or None
    raise ValueError(f"Значение не соответствует типу {field_type}")
```

**Что даёт:** вместо громоздкой иерархии классов-валидаторов используется одна плоская функция с ранними возвратами (`early return`), которую легко читать и тестировать.

### 5.2 YAGNI — «не понадобится — не делай»

**Где:** [`src/config.py`](../src/config.py#L1-L19) и предположения из ЛР №1 (`A-01`, `A-04`, `A-05`).

```python
@dataclass(frozen=True)
class FeatureFlags:
    allow_heuristic_demo: bool = False
```

**Что даёт:** в текущем коде сознательно не реализованы многопользовательская авторизация (RBAC), обратная запись меток в YouTrack и распределённый брокер очередей, так как для MVP на одном рабочем месте они не требуются и не замедляют разработку.

### 5.3 DRY — «не повторяйся»

**Где:** [`src/domain/entities.py`](../src/domain/entities.py#L59-L77).

```python
def to_flat_dict(self) -> dict[str, Any]:
    """Преобразует тикет в плоский словарь для отображения в Pandas DataFrame."""
    base = {
        "id": self.ticket_id,
        "subject": self.subject,
        "description": self.description,
        "dialogue": self.dialogue,
        "label": self.label,
        "can_enrich": self.has_sufficient_content(),
        "verified": self.verified,
    }
    for key, value in self.enriched_fields.items():
        base[f"enrich_{key}"] = value
        result = self.enrichment_results.get(key)
        if result:
            base[f"status_{key}"] = result.status.value
            base[f"error_{key}"] = result.error
            base[f"model_{key}"] = result.model
    return base
```

**Что даёт:** формат колонок `enrich_*`, `status_*`, `error_*`, `model_*` задан в одном месте и переиспользуется в таблице UI, в расчётах Pandas и при экспорте в Excel, исключая рассинхронизацию.

### 5.4 SRP — принцип единственной ответственности

**Где:** [`src/application/enrichment_service.py`](../src/application/enrichment_service.py#L8-L50) и [`src/infrastructure/llm/ollama_client.py`](../src/infrastructure/llm/ollama_client.py).

```python
class EnrichmentService:
    """Оркестратор батчевого извлечения кастомных признаков из тикетов."""

    def __init__(self, llm_client: ILLMClient):
        self.llm_client = llm_client
```

**Что даёт:** `EnrichmentService` отвечает только за сценарий пакетной обработки (проверка контекста, подсчёт статусов, изоляция ошибок), `Ticket` — за инварианты домена, а `OllamaClient` — исключительно за HTTP-взаимодействие с Ollama и разбор JSON.

### 5.5 OCP — принцип открытости/закрытости

**Где:** [`src/infrastructure/audit/factory.py`](../src/infrastructure/audit/factory.py#L8-L14).

```python
def create_category_audit_service() -> CategoryAuditService:
    return CategoryAuditService(
        vectorizers={"tfidf": TfidfAuditVectorizer(), "semantic": SemanticAuditVectorizer()},
        clusterers={"kmeans": KMeansAuditClusterer(), "agglomerative": AgglomerativeAuditClusterer(),
                    "dbscan": DBSCANAuditClusterer()},
        projector=SVDAuditProjector(),
    )
```

**Что даёт:** чтобы добавить новый алгоритм кластеризации (например, `HDBSCAN`) или новый векторизатор, достаточно реализовать адаптер и зарегистрировать его в словаре фабрики, не изменяя код самого `CategoryAuditService`.

### 5.6 LSP — принцип подстановки Барбары Лисков

**Где:** [`src/infrastructure/knowledge/similarity.py`](../src/infrastructure/knowledge/similarity.py#L6-L56).

```python
class TfidfSimilarity:
    def score(self, query, documents):
        if not documents:
            return []
        ...

class SentenceTransformerSimilarity:
    def score(self, query, documents):
        if not documents:
            return []
        ...
```

**Что даёт:** оба адаптера реализуют единый контракт `score(query, documents) -> list[float]` с одинаковым поведением на граничных случаях (возвращают `[]` на пустом списке и пробрасывают ошибку без тихой подмены), поэтому `KnowledgeService` может подставлять любой из них без дополнительных проверок типа.

### 5.7 ISP — принцип разделения интерфейсов

**Где:** [`src/domain/ports.py`](../src/domain/ports.py#L8-L66).

```python
class ILLMClient(ABC): ...
class IVectorStore(ABC): ...
class IClusterEngine(ABC): ...
```

**Что даёт:** вместо одного «толстого» интерфейса нейросетевого сервиса выделены три узких порта: `EnrichmentService` зависит только от `ILLMClient`, поиск базы знаний — только от `IVectorStore`, а кластеризация — от `IClusterEngine`.

### 5.8 DIP — принцип инверсии зависимостей

**Где:** [`src/application/enrichment_service.py`](../src/application/enrichment_service.py#L11-L12) и [`src/bootstrap.py`](../src/bootstrap.py#L8-L16).

```python
# src/application/enrichment_service.py
class EnrichmentService:
    def __init__(self, llm_client: ILLMClient):
        self.llm_client = llm_client
```

**Что даёт:** слой бизнес-сценариев (`src/application`) зависит от абстрактных портов (`ILLMClient`), а конкретные инфраструктурные адаптеры (`OllamaClient`, `SentenceTransformerSimilarity`) создаются и передаются снаружи через composition root (`src/bootstrap.py`), что позволяет легко подменять LLM в unit-тестах.

---

## 6. Дополнительные принципы разработки

### 6.1 BDUF — масштабное проектирование прежде всего

**Что это:** подход, при котором вся архитектура, схемы и контракты проектируются максимально детально до написания первой строчки кода.
**Применимость в проекте:** в дипломном проекте с локальными LLM заранее невозможно точно предсказать качество промптов, поведение конкретных моделей (Ollama) и структуру реальных выгрузок YouTrack до экспериментов на данных.
**Заключение:** **отклоняем**, потому что жёсткое проектирование всего наперёд привело бы к лишним переделкам при смене моделей и форматов данных; вместо этого используется итеративное развитие архитектуры (от прототипа к целевой C4-модели).

### 6.2 SoC — разделение ответственности

**Что это:** разделение системы на независимые слои и модули, каждый из которых решает отдельную задачу (UI, прикладная логика, домен, инфраструктура).
**Применимость в проекте:** структура проекта строго разделена на `src/domain/`, `src/application/`, `src/infrastructure/` и `src/ui/` (Clean / Hexagonal Architecture).
**Заключение:** **применяем**, потому что это позволяет тестировать доменную и прикладную логику (`104` автотеста) без запуска Streamlit и без реального сервера Ollama.

### 6.3 MVP — минимально жизнеспособный продукт

**Что это:** выпуск первой рабочей версии с минимальным набором функций, достаточным для решения ключевой задачи пользователя и проверки гипотез.
**Применимость в проекте:** текущая версия в репозитории уже реализует весь базовый цикл (импорт CSV/XLSX/YouTrack → обогащение LLM → статистика и аудит → экспорт XLSX) в виде локального приложения без сложного деплоя.
**Заключение:** **применяем**, потому что наличие рабочего MVP позволяет уже сейчас проверять сценарии на реальных тикетах (35 обращений из открытого датасета и фикстуры YouTrack) до перехода к многоконтейнерной эксплуатации.

### 6.4 PoC — доказательство концепции

**Что это:** быстрая экспериментальная проверка технической реализуемости рискованной идеи (например, способности локальной LLM выдавать строгий JSON или UMAP+кластеризации разделять темы).
**Применимость в проекте:** перед фиксацией строгих контрактов `ExtractionResult` и `NeuralClusterEngine` в проекте были собраны демонстрационные наборы (`demo_tickets`, `real_customer_support`) и проверена работоспособность локальных моделей (`Ollama`, `rubert-tiny2`).
**Заключение:** **применяем** на раннем этапе исследования гипотез, но строго отделяем PoC-эвристики от рабочего кода флагом `allow_heuristic_demo = false` в `config.toml`, чтобы не искажать аналитику.
