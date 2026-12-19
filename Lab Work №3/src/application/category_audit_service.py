"""Воспроизводимый аудит внутри исходных категорий без выводов о переносе меток.

Сервис не знает Streamlit, файлы, HTTP или конкретные ML-модели. Числовые
метрики вычисляются в исходном пространстве нормированных признаков.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
import math
import re
from typing import Mapping

import numpy as np
from scipy import sparse

from src.domain.audit import (AuditClusterer, AuditConfig, AuditPoint, AuditProjector,
                              AuditResult, AuditVectorizer, CategoryAudit, SubgroupSummary,
                              MAX_AUDIT_TICKETS, MAX_AUDIT_GROUP_SIZE, MAX_AUDIT_CATEGORIES)
from src.domain.entities import Ticket


def ticket_audit_text(ticket: Ticket, text_scope: str) -> str:
    parts = [ticket.subject.strip(), ticket.description.strip()]
    if text_scope == "discussion":
        parts.append(ticket.dialogue.strip())
    return "\n".join(part for part in parts if part)


def analysis_fingerprint(tickets: list[Ticket], config: AuditConfig) -> str:
    """Содержание, метки и параметры определяют индекс; перестановка строк — нет."""
    rows = sorted((ticket.ticket_id, ticket.label, ticket.subject, ticket.description,
                   ticket.dialogue if config.text_scope == "discussion" else "") for ticket in tickets)
    payload = json.dumps({"version": 1, "config": config.to_dict(), "tickets": rows},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalized_vectors(raw, count: int):
    vectors = raw.tocsr().astype(float) if sparse.issparse(raw) else np.asarray(raw, dtype=float)
    if len(vectors.shape) != 2 or vectors.shape[0] != count or vectors.shape[1] == 0:
        raise ValueError("Адаптер вернул матрицу неподходящего размера")
    values = vectors.data if sparse.issparse(vectors) else vectors
    if not np.isfinite(values).all():
        raise ValueError("Вектора содержат нечисловые или бесконечные значения")
    with np.errstate(over="ignore", invalid="ignore"):
        norms = (np.sqrt(np.asarray(vectors.multiply(vectors).sum(axis=1)).ravel())
                 if sparse.issparse(vectors) else np.linalg.norm(vectors, axis=1))
    if not np.isfinite(norms).all():
        raise ValueError("Переполнение при вычислении длины векторов")
    nonzero = norms > 1e-12
    divisor = np.where(nonzero, norms, 1)
    normalized = vectors.multiply(1 / divisor[:, None]).tocsr() if sparse.issparse(vectors) else vectors / divisor[:, None]
    return normalized, nonzero


def _similarity(vectors) -> np.ndarray:
    matrix = vectors @ vectors.T
    matrix = matrix.toarray() if sparse.issparse(matrix) else np.asarray(matrix)
    matrix = np.clip(matrix, -1, 1)
    np.fill_diagonal(matrix, 1)
    return matrix


def _center(vectors) -> np.ndarray | None:
    center = np.asarray(vectors.mean(axis=0)).ravel()
    norm = np.linalg.norm(center)
    return center / norm if norm > 1e-12 else None


def _silhouette(similarity: np.ndarray, labels: list[int | None]) -> float | None:
    selected = [index for index, label in enumerate(labels) if label is not None and label >= 0]
    local_labels = np.array([labels[index] for index in selected])
    groups = set(local_labels.tolist())
    if not 2 <= len(groups) < len(selected):
        return None
    distances = np.clip(1 - similarity[np.ix_(selected, selected)], 0, 2)
    np.fill_diagonal(distances, 0)
    values = []
    for index, label in enumerate(local_labels):
        own = np.flatnonzero(local_labels == label)
        if len(own) == 1:
            values.append(0.0)
            continue
        a = float(distances[index, own].sum() / (len(own) - 1))
        b = min(float(distances[index, local_labels == other].mean()) for other in groups if other != label)
        values.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)
    return float(np.mean(values))


_STOP_WORDS = set("это при для что как или без был была были после перед через между также который которая были есть нет уже только чтобы очень пока снова когда если клиент оператор обращение инцидент тикет проблема сообщение описание проверка пользователь случай просьба просит прошу добрый день здравствуйте спасибо пожалуйста результат требуется необходимо указан указанного данные данной данного время времени выполнить выполняется отображается сообщает сообщил говорит работает работа система запрос новый номер далее затем можно нельзя например".split())


def _terms(text: str) -> Counter[str]:
    # Внешние ID и служебные маркеры фикстур не описывают содержание подгруппы.
    markers = {"test", "etl", "dipetl", "synthetic"}
    words = re.findall(r"(?<!\w)[a-zа-яё]+(?:-[a-zа-яё]+)*(?!\w)", text.casefold())
    return Counter(word for word in words if len(word) >= 3 and word not in _STOP_WORDS
                   and word not in markers and not word.startswith(("test-", "etl-", "dipetl-")))


def _keywords(texts: list[str], corpus_df: Counter[str], corpus_size: int) -> list[str]:
    """Контрастные слова: распространённость в подгруппе, IDF и отличие от остальных.

    Общий шаблон (>=80% документов категории) исключается по document frequency,
    поэтому его длина и число повторений не перевешивают реальные симптомы.
    """
    if not texts or corpus_size <= 1:
        return []
    group_df = Counter(word for text in texts for word in _terms(text))
    title_df = Counter(word for text in texts for word in _terms(text.split("\n", 1)[0]))
    rest_size = corpus_size - len(texts)
    scores = {}
    for word, frequency in group_df.items():
        total_frequency = corpus_df[word]
        if total_frequency / corpus_size >= .8:
            continue
        group_prevalence = frequency / len(texts)
        rest_prevalence = (total_frequency - frequency) / rest_size if rest_size > 0 else 0
        contrast = max(0.0, group_prevalence - rest_prevalence)
        # Короткая тема описывает симптом точнее объёмных служебных секций.
        title_weight = 1 + title_df[word] / len(texts)
        score = group_prevalence * math.log((1 + corpus_size) / (1 + total_frequency)) * contrast * title_weight
        if score > 0:
            scores[word] = score
    return sorted(scores, key=lambda word: (-scores[word], word))[:5]


class CategoryAuditService:
    def __init__(self, vectorizers: Mapping[str, AuditVectorizer],
                 clusterers: Mapping[str, AuditClusterer], projector: AuditProjector):
        self._vectorizers = dict(vectorizers)
        self._clusterers = dict(clusterers)
        self._projector = projector
        self._cached: AuditResult | None = None

    def analyze(self, tickets: list[Ticket], config: AuditConfig | None = None, *, force: bool = False) -> AuditResult:
        config = config or AuditConfig()
        self._validate_limits(tickets, config)
        if len({ticket.ticket_id for ticket in tickets}) != len(tickets):
            raise ValueError("Для аудита нужны уникальные ID обращений")
        fingerprint = analysis_fingerprint(tickets, config)
        if force:
            self._cached = None
        if self._cached is not None and self._cached.fingerprint == fingerprint:
            return deepcopy(self._cached)
        vectorizer = self._vectorizers.get(config.vectorizer)
        clusterer = self._clusterers.get(config.algorithm)
        if vectorizer is None or clusterer is None:
            raise ValueError("Выбранный адаптер аудита не подключён")
        result = AuditResult(fingerprint, config, vectorizer.name, clusterer.name, self._projector.name, len(tickets))
        result.warnings = [
            "Подгруппы описывают сходство текстов, а не правильность меток или необходимость разделить знание.",
            "Пороги сходства — настройки исследования; их смысл зависит от модели и данных.",
            "Координаты 2D-проекции служат только для отображения; метрики и группы рассчитаны в исходном пространстве.",
        ]
        if config.scope == "category":
            result.warnings.append("Для каждой категории строится отдельная карта; координаты разных карт несопоставимы.")
        ordered = sorted(tickets, key=lambda ticket: ticket.ticket_id)
        result.unlabeled_count = sum(not ticket.has_valid_label for ticket in ordered)
        grouped_all: dict[str, list[Ticket]] = defaultdict(list)
        usable = []
        for ticket in ordered:
            if config.scope == "category" and not ticket.has_valid_label:
                continue
            group = ticket.label.strip() if config.scope == "category" else "Вся выборка"
            grouped_all[group].append(ticket)
            text = ticket_audit_text(ticket, config.text_scope)
            if not re.search(r"\w", text):
                result.empty_text_count += 1
            else:
                usable.append((ticket, group, text))
        if result.unlabeled_count and config.scope == "category":
            result.warnings.append(f"Без содержательной метки: {result.unlabeled_count}; они не входят во внутрикaтегорийный аудит.")
        if not usable:
            result.status = "empty"
            result.categories = [CategoryAudit(label, len(group), 0, "insufficient", ["Нет текстов для анализа."])
                                 for label, group in sorted(grouped_all.items())]
            return self._remember(result)
        try:
            vectors, nonzero = _normalized_vectors(vectorizer.encode([text for _, _, text in usable]), len(usable))
            result.warnings.extend(getattr(vectorizer, "warnings", []))
        except Exception as exc:
            result.status = "unavailable"
            result.warnings.append(f"Векторизация недоступна ({type(exc).__name__}). Другой метод не подставлялся.")
            result.categories = [CategoryAudit(label, len(group), 0, "unavailable", ["Векторизация не выполнена."])
                                 for label, group in sorted(grouped_all.items())]
            # Недоступную модель можно восстановить и повторить без изменения данных.
            return result
        if not nonzero.all():
            result.empty_text_count += int((~nonzero).sum())
            result.warnings.append(f"Нулевые векторы исключены из метрик: {int((~nonzero).sum())}.")
            usable = [row for row, keep in zip(usable, nonzero) if keep]
            vectors = vectors[nonzero]
        if not usable:
            result.status = "empty"
        grouped_indices: dict[str, list[int]] = defaultdict(list)
        label_indices: dict[str, list[int]] = defaultdict(list)
        for index, (ticket, group, _) in enumerate(usable):
            grouped_indices[group].append(index)
            if ticket.has_valid_label:
                label_indices[ticket.label.strip()].append(index)
        result.category_labels = sorted(label_indices)
        centers = {label: _center(vectors[indices]) for label, indices in label_indices.items()}
        result.category_similarity = [
            [float(np.clip(centers[left] @ centers[right], -1, 1))
             if centers[left] is not None and centers[right] is not None else None for right in result.category_labels]
            for left in result.category_labels]
        for group, all_tickets in sorted(grouped_all.items()):
            indices = grouped_indices[group]
            report = CategoryAudit(group, len(all_tickets), len(indices), "ok" if len(indices) >= 3 else "insufficient")
            result.categories.append(report)
            if len(indices) != len(all_tickets):
                report.warnings.append(f"Не участвуют в метриках из-за пустого текста или вектора: {len(all_tickets) - len(indices)}.")
            if not indices:
                continue
            selected = [usable[index][0] for index in indices]
            texts = [usable[index][2] for index in indices]
            group_vectors = vectors[indices]
            self._analyze_group(result, report, selected, texts, group_vectors, clusterer, config)
        result.empty_text_count = max(result.empty_text_count, 0)
        if any(report.status == "partial" for report in result.categories):
            result.status = "partial"
        return self._remember(result)

    @staticmethod
    def _validate_limits(tickets: list[Ticket], config: AuditConfig) -> None:
        if len(tickets) > MAX_AUDIT_TICKETS:
            raise ValueError(f"Точный аудит поддерживает до {MAX_AUDIT_TICKETS} обращений за запуск; сузьте срез. Подвыборка автоматически не применяется.")
        labels = {ticket.label.strip() for ticket in tickets if ticket.has_valid_label}
        if len(labels) > MAX_AUDIT_CATEGORIES:
            raise ValueError(f"Для матрицы сходства поддерживается до {MAX_AUDIT_CATEGORIES} категорий; сузьте срез.")
        groups = Counter((ticket.label.strip() if config.scope == "category" else "Вся выборка")
                         for ticket in tickets if (config.scope == "global" or ticket.has_valid_label)
                         and re.search(r"\w", ticket_audit_text(ticket, config.text_scope)))
        if groups and max(groups.values()) > MAX_AUDIT_GROUP_SIZE:
            raise ValueError(f"Попарный анализ ограничен {MAX_AUDIT_GROUP_SIZE} текстами в одной группе; сузьте срез или используйте режим по категориям. Подвыборка автоматически не применяется.")

    def _remember(self, result: AuditResult) -> AuditResult:
        # Временный сбой адаптера не должен закрепляться до смены данных.
        self._cached = None if result.status == "partial" else deepcopy(result)
        return result

    def _analyze_group(self, result, report, tickets, texts, vectors, clusterer, config):
        count = len(tickets)
        similarities = _similarity(vectors)
        if count >= 2:
            pairs = similarities[np.triu_indices(count, 1)]
            report.cohesion_mean = float(pairs.mean())
            report.cohesion_p10 = float(np.quantile(pairs, .1))
            report.density = float((pairs >= config.connectivity_threshold).mean())
            neighbors = [float(np.sort(np.delete(row, index))[-min(config.neighbor_count, count - 1):].mean())
                         for index, row in enumerate(similarities)]
            report.neighbor_similarity_mean = float(np.mean(neighbors))
        else:
            neighbors = [None]
            report.warnings.append("Одного обращения недостаточно для оценки связности или выделения подгрупп.")
        center = _center(vectors)
        centroid_scores = np.asarray(vectors @ center).ravel().tolist() if center is not None else [None] * count
        if center is None:
            report.warnings.append("Средний вектор равен нулю; сходство с центром не определено.")
        else:
            centroid_scores = [float(np.clip(score, -1, 1)) for score in centroid_scores]
            report.centroid_similarity_mean = float(np.mean(centroid_scores))
        signatures = [re.sub(r"\W+", " ", text.casefold()).strip() for text in texts]
        report.duplicate_count = count - len(set(signatures))
        if report.duplicate_count:
            report.warnings.append(f"Точных текстовых повторов сверх первого: {report.duplicate_count}; они влияют на доли и связность.")
        labels: list[int | None] = [None] * count
        try:
            assignment = clusterer.cluster(vectors, config)
            if len(assignment.labels) != count or any(type(label) is not int or label < -1 for label in assignment.labels):
                raise ValueError("Некорректные метки от адаптера кластеризации")
            labels = assignment.labels
            report.warnings.extend(assignment.warnings)
            # Номера подгрупп не зависят от произвольной нумерации ML-библиотеки.
            named = sorted(set(labels) - {-1}, key=lambda label: min(t.ticket_id for t, value in zip(tickets, labels) if value == label))
            remapping = {old: new for new, old in enumerate(named)}
            labels = [-1 if value == -1 else remapping[value] for value in labels]
        except Exception as exc:
            report.status = "partial"
            report.warnings.append(f"Кластеризация недоступна ({type(exc).__name__}); подгруппы не назначены.")
        coords = [(None, None)] * count
        try:
            candidate = self._projector.project(vectors)
            if len(candidate) != count or any(len(point) != 2 or not all(math.isfinite(v) for v in point) for point in candidate):
                raise ValueError("Некорректные координаты от адаптера проекции")
            coords = candidate
        except Exception as exc:
            report.status = "partial"
            report.warnings.append(f"Проекция недоступна ({type(exc).__name__}); метрики в исходном пространстве сохранены.")
        ranked = sorted(range(count), key=lambda index: (-(centroid_scores[index] if centroid_scores[index] is not None else -1), tickets[index].ticket_id))
        report.representative_ids = [tickets[index].ticket_id for index in ranked[:3]]
        report.silhouette = _silhouette(similarities, labels)
        report.noise_count = labels.count(-1)
        if report.noise_count:
            report.warnings.append("Метка −1 — шум DBSCAN, а не неверная бизнес-категория; силуэт исключает эти точки.")
        background = Counter(word for text in texts for word in _terms(text))
        report.subgroup_labels = sorted({value for value in labels if value is not None and value >= 0})
        subgroup_centers = {value: _center(vectors[[index for index, label in enumerate(labels) if label == value]])
                            for value in report.subgroup_labels}
        report.subgroup_similarity = [
            [float(np.clip(subgroup_centers[left] @ subgroup_centers[right], -1, 1))
             if subgroup_centers[left] is not None and subgroup_centers[right] is not None else None
             for right in report.subgroup_labels] for left in report.subgroup_labels]
        for subgroup in sorted({value for value in labels if value is not None}):
            member_indices = [index for index, value in enumerate(labels) if value == subgroup]
            representatives = [tickets[index].ticket_id for index in ranked if index in member_indices][:3]
            report.subgroups.append(SubgroupSummary(subgroup, len(member_indices), representatives,
                                                   _keywords([texts[index] for index in member_indices], background, count)))
        for index, ticket in enumerate(tickets):
            is_outlier = count >= 3 and neighbors[index] is not None and neighbors[index] < config.outlier_similarity
            if is_outlier:
                report.outlier_ids.append(ticket.ticket_id)
            result.points.append(AuditPoint(ticket.ticket_id, ticket.label.strip(), ticket.subject, report.label,
                                            labels[index], coords[index][0], coords[index][1], centroid_scores[index],
                                            neighbors[index], is_outlier))
