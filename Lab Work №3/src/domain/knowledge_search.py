"""Контракты поиска, не зависящие от UI, HTTP и конкретных моделей."""
from dataclasses import dataclass, field
from typing import Protocol
from src.domain.knowledge import KnowledgeBase, Regulation


class KnowledgeCodec(Protocol):
    def loads(self, payload: str | bytes) -> KnowledgeBase: ...
    def dumps(self, knowledge_base: KnowledgeBase) -> str: ...
    def loads_jsonl(self, payload: str | bytes) -> KnowledgeBase: ...


class TextSimilarity(Protocol):
    name: str
    def score(self, query: str, documents: list[str]) -> list[float]: ...


@dataclass
class IncidentEvidence:
    ticket_id: str
    subject: str
    score: float


@dataclass
class CategoryMatch:
    category_id: str
    category_name: str
    path: list[str]
    score: float
    category_score: float
    incident_score: float | None
    examples: list[IncidentEvidence] = field(default_factory=list)
    regulation: Regulation | None = None
    probability: float | None = None
    incident_count: int = 0


@dataclass
class IncidentCorpusStatus:
    """Покрытие текущей выгрузки; отсутствие примеров не равно нулевому сходству."""
    total_tickets: int = 0
    mapped_tickets: int = 0
    independent_examples: int = 0
    unmapped_labels: list[str] = field(default_factory=list)
    category_counts: dict[str, int] = field(default_factory=dict)
    revision: str = ""


@dataclass
class SearchResponse:
    query: str
    results: list[CategoryMatch] = field(default_factory=list)
    abstained: bool = False
    warnings: list[str] = field(default_factory=list)
    probability_calibrated: bool = False
    backends: list[str] = field(default_factory=list)
    decision: str = "candidates_only"
    corpus: IncidentCorpusStatus = field(default_factory=IncidentCorpusStatus)
