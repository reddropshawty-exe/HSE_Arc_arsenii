"""Порты (интерфейсы) внешних сервисов согласно чистой архитектуре."""
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional
from src.domain.entities import CustomFieldSpec, KnowledgeArticle, Ticket
from src.domain.results import ExtractionResult


class ILLMClient(ABC):
    """Порт для взаимодействия с большими языковыми моделями."""

    @abstractmethod
    def extract_field(
        self,
        ticket: Ticket,
        spec: CustomFieldSpec,
        model_name: Optional[str] = None,
    ) -> ExtractionResult:
        """Извлекает значение одного кастомного признака из тикета."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Проверяет доступность сервера инференса LLM."""
        pass

    @abstractmethod
    def get_available_models(self) -> list[str]:
        """Возвращает список доступных локальных моделей."""
        pass

    @abstractmethod
    def generate_summary(self, context_summary: dict[str, Any], model_name: Optional[str] = None) -> str:
        """Генерирует аналитический вывод по агрегированным метрикам."""
        pass


class IVectorStore(ABC):
    """Порт для семантического поиска и индексации статей базы знаний."""

    @abstractmethod
    def index_articles(self, articles: list[KnowledgeArticle]) -> None:
        """Индексирует статьи в векторном хранилище."""
        pass

    @abstractmethod
    def search(self, query: str, top_k: int = 3) -> list[tuple[KnowledgeArticle, float]]:
        """Ищет релевантные статьи с оценкой схожести."""
        pass


class IClusterEngine(ABC):
    """Порт для снижения размерности и кластеризации эмбеддингов инцидентов."""

    @abstractmethod
    def fit_transform(
        self,
        tickets: list[Ticket],
        n_clusters: Optional[int] = None,
    ) -> tuple[list[tuple[float, float]], list[int], dict[str, Any]]:
        """
        Возвращает:
        - 2D-координаты для визуализации
        - метки назначенных кластеров
        - метрики качества (например, silhouette score)
        """
        pass
