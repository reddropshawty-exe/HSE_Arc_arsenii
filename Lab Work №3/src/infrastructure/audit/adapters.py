"""Научные библиотеки изолированы от интерфейса и правил бизнес-категорий."""
from __future__ import annotations

from typing import Sequence
import numpy as np
from scipy import sparse

from src.domain.audit import AuditConfig, ClusterAssignment


class TfidfAuditVectorizer:
    name = "TF-IDF: слова + символьные n-граммы"

    def encode(self, texts: Sequence[str]):
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.preprocessing import normalize

        parts = []
        for parameters in ({"analyzer": "word", "ngram_range": (1, 2), "max_features": 4000},
                           {"analyzer": "char_wb", "ngram_range": (3, 5), "max_features": 6000}):
            vectorizer = TfidfVectorizer(lowercase=True, sublinear_tf=True, dtype=np.float32, **parameters)
            try:
                parts.append(vectorizer.fit_transform(texts))
            except ValueError as exc:
                if "empty vocabulary" not in str(exc):
                    raise
        if not parts:
            raise ValueError("В обращениях нет терминов для векторизации")
        return normalize(sparse.hstack(parts, format="csr"), norm="l2", copy=False)


class SemanticAuditVectorizer:
    def __init__(self, model_name: str = "cointegrated/rubert-tiny2"):
        self.model_name = model_name
        self.name = f"SentenceTransformer: {model_name} (локальная модель)"
        self._model = None
        self.warnings: list[str] = []

    def encode(self, texts: Sequence[str]):
        from sentence_transformers import SentenceTransformer
        if self._model is None:
            self._model = SentenceTransformer(self.model_name, device="cpu", local_files_only=True)
        self.warnings = [f"Семантическая модель принимает до {self._model.max_seq_length} токенов одного текста; "
                         "у более длинных описаний и обсуждений хвост обрезается. Разбиение на фрагменты пока не применяется."]
        return self._model.encode(list(texts), convert_to_numpy=True, normalize_embeddings=True,
                                  show_progress_bar=False)


def _unique_count(vectors) -> int:
    if sparse.issparse(vectors):
        return len({(tuple(row.indices), tuple(row.data.round(7))) for row in vectors})
    return len(np.unique(np.asarray(vectors).round(7), axis=0))


class KMeansAuditClusterer:
    name = "KMeans на нормированных векторах"

    def cluster(self, vectors, config: AuditConfig) -> ClusterAssignment:
        from sklearn.cluster import KMeans
        unique_count = _unique_count(vectors)
        actual_k = min(config.n_clusters, vectors.shape[0], unique_count)
        warnings = []
        if actual_k != config.n_clusters:
            warnings.append(f"KMeans: число подгрупп ограничено до {actual_k} числом различных векторов.")
        if actual_k < 2:
            return ClusterAssignment([0] * vectors.shape[0], warnings)
        labels = KMeans(n_clusters=actual_k, random_state=42, n_init=10).fit_predict(vectors)
        return ClusterAssignment(labels.astype(int).tolist(), warnings)


class AgglomerativeAuditClusterer:
    name = "Агломеративная: average linkage, cosine distance"

    def cluster(self, vectors, config: AuditConfig) -> ClusterAssignment:
        from sklearn.cluster import AgglomerativeClustering
        if vectors.shape[0] < 2:
            return ClusterAssignment([0] * vectors.shape[0])
        # Не приводим высокоразмерный sparse TF-IDF к огромной плотной матрице признаков.
        similarities = vectors @ vectors.T
        similarities = similarities.toarray() if sparse.issparse(similarities) else np.asarray(similarities)
        distances = np.clip(1 - similarities, 0, 2)
        np.fill_diagonal(distances, 0)
        labels = AgglomerativeClustering(n_clusters=None, metric="precomputed", linkage="average",
                                        distance_threshold=config.distance_threshold).fit_predict(distances)
        return ClusterAssignment(labels.astype(int).tolist())


class DBSCANAuditClusterer:
    name = "DBSCAN: cosine distance"

    def cluster(self, vectors, config: AuditConfig) -> ClusterAssignment:
        from sklearn.cluster import DBSCAN
        labels = DBSCAN(eps=config.eps, min_samples=config.min_samples, metric="cosine", n_jobs=1).fit_predict(vectors)
        return ClusterAssignment(labels.astype(int).tolist())


class SVDAuditProjector:
    name = "SVD 2D (только визуализация)"

    def project(self, vectors) -> list[tuple[float, float]]:
        from sklearn.decomposition import TruncatedSVD
        if vectors.shape[0] == 1:
            return [(0.0, 0.0)]
        if vectors.shape[1] == 1:
            values = vectors.toarray() if sparse.issparse(vectors) else np.asarray(vectors)
            return [(float(row[0]), 0.0) for row in values]
        with np.errstate(invalid="ignore", divide="ignore"):
            coords = TruncatedSVD(n_components=2, random_state=42).fit_transform(vectors)
        return [(float(row[0]), float(row[1]) if len(row) > 1 else 0.0) for row in coords]
