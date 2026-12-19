"""Контракты аудита: бизнес-категория и вычисленная подгруппа — разные сущности."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any, Literal, Protocol, Sequence


# Точный попарный расчёт имеет квадратичную память; подвыборка не применяется.
MAX_AUDIT_TICKETS = 10_000
MAX_AUDIT_GROUP_SIZE = 2_500
MAX_AUDIT_CATEGORIES = 200


@dataclass(frozen=True)
class AuditConfig:
    vectorizer: Literal["tfidf", "semantic"] = "tfidf"
    algorithm: Literal["kmeans", "agglomerative", "dbscan"] = "agglomerative"
    scope: Literal["category", "global"] = "category"
    text_scope: Literal["description", "discussion"] = "description"
    n_clusters: int = 2
    distance_threshold: float = 0.65
    eps: float = 0.45
    min_samples: int = 3
    neighbor_count: int = 3
    connectivity_threshold: float = 0.45
    outlier_similarity: float = 0.2

    def __post_init__(self):
        for name, options in (("vectorizer", {"tfidf", "semantic"}),
                              ("algorithm", {"kmeans", "agglomerative", "dbscan"}),
                              ("scope", {"category", "global"}),
                              ("text_scope", {"description", "discussion"})):
            if getattr(self, name) not in options:
                raise ValueError(f"Неизвестное значение {name}")
        for name, maximum in (("n_clusters", 50), ("min_samples", 100), ("neighbor_count", 50)):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name}: ожидается целое число от 1 до {maximum}")
        for name, minimum, maximum in (("distance_threshold", 0, 2), ("eps", 0, 2),
                                       ("connectivity_threshold", -1, 1), ("outlier_similarity", -1, 1)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name}: ожидается конечное число")
            if not minimum <= value <= maximum or (name in {"distance_threshold", "eps"} and value == 0):
                raise ValueError(f"{name}: значение вне допустимого диапазона")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ClusterAssignment:
    labels: list[int]
    warnings: list[str] = field(default_factory=list)


class AuditVectorizer(Protocol):
    name: str
    def encode(self, texts: Sequence[str]) -> Any: ...


class AuditClusterer(Protocol):
    name: str
    def cluster(self, vectors: Any, config: AuditConfig) -> ClusterAssignment: ...


class AuditProjector(Protocol):
    name: str
    def project(self, vectors: Any) -> list[tuple[float, float]]: ...


@dataclass
class SubgroupSummary:
    subgroup: int
    count: int
    representative_ids: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)


@dataclass
class AuditPoint:
    ticket_id: str
    label: str
    subject: str
    audit_group: str
    subgroup: int | None
    x: float | None
    y: float | None
    centroid_similarity: float | None
    neighbor_similarity: float | None
    is_outlier: bool


@dataclass
class CategoryAudit:
    label: str
    total_count: int
    usable_count: int
    status: str
    warnings: list[str] = field(default_factory=list)
    cohesion_mean: float | None = None
    cohesion_p10: float | None = None
    centroid_similarity_mean: float | None = None
    neighbor_similarity_mean: float | None = None
    density: float | None = None
    silhouette: float | None = None
    subgroups: list[SubgroupSummary] = field(default_factory=list)
    subgroup_labels: list[int] = field(default_factory=list)
    subgroup_similarity: list[list[float | None]] = field(default_factory=list)
    outlier_ids: list[str] = field(default_factory=list)
    representative_ids: list[str] = field(default_factory=list)
    duplicate_count: int = 0
    noise_count: int = 0


@dataclass
class AuditResult:
    fingerprint: str
    config: AuditConfig
    backend: str
    cluster_backend: str
    projection_backend: str
    total_count: int
    unlabeled_count: int = 0
    empty_text_count: int = 0
    status: str = "ok"
    warnings: list[str] = field(default_factory=list)
    categories: list[CategoryAudit] = field(default_factory=list)
    points: list[AuditPoint] = field(default_factory=list)
    category_labels: list[str] = field(default_factory=list)
    category_similarity: list[list[float | None]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
