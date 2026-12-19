"""Сценарии работы со знаниями для UI, CLI и будущего HTTP API."""
import hashlib
import math
import re
from src.domain.entities import Ticket
from src.domain.knowledge import KnowledgeBase
from src.domain.knowledge_search import KnowledgeCodec, TextSimilarity, CategoryMatch, IncidentEvidence, SearchResponse


def _normalized(text: str) -> str:
    return re.sub(r"\W+", " ", text.casefold()).strip()


def _ticket_text(ticket: Ticket) -> str:
    # Решение и метка не участвуют в определении категории нового обращения.
    return f"{ticket.subject}\n{ticket.description}".strip()


class KnowledgeService:
    def __init__(self, codec: KnowledgeCodec, lexical_scorer: TextSimilarity,
                 semantic_scorer: TextSimilarity | None = None, knowledge_base: KnowledgeBase | None = None):
        self.codec = codec
        self.lexical_scorer = lexical_scorer
        self.semantic_scorer = semantic_scorer
        self.knowledge_base = knowledge_base or KnowledgeBase(title="База знаний", categories=[])
        self._tickets: list[Ticket] = []

    def import_json(self, payload: str | bytes) -> KnowledgeBase:
        candidate = self.codec.loads(payload)
        # Сначала полная проверка. Ошибка импорта оставляет прежнюю БЗ.
        self.knowledge_base = candidate
        return candidate

    def export_json(self) -> str:
        return self.codec.dumps(self.knowledge_base)

    def import_jsonl(self, payload: str | bytes) -> KnowledgeBase:
        candidate = self.codec.loads_jsonl(payload)
        self.knowledge_base = candidate
        return candidate

    def set_tickets(self, tickets: list[Ticket]) -> None:
        # Корпус текущего источника заменяется целиком. Карта меток строится заново
        # в search; адаптеры кешируют только векторы точного набора текстов.
        self._tickets = list(tickets)

    def _corpus_revision(self) -> str:
        digest = hashlib.sha256(self.export_json().encode("utf-8"))
        records = sorted((t.ticket_id, t.subject, t.description, t.label,
                          t.verified, bool(t.metadata.get("auto_labeled"))) for t in self._tickets)
        digest.update(repr(records).encode("utf-8"))
        return digest.hexdigest()

    def _scores(self, engine, query, documents):
        values = engine.score(query, documents)
        if len(values) != len(documents) or any(not math.isfinite(float(v)) or not 0 <= v <= 1 for v in values):
            raise ValueError("Некорректный результат адаптера сходства")
        return values

    def search(self, query: str = "", ticket: Ticket | None = None, mode="hybrid", top_k=5) -> SearchResponse:
        if mode not in {"lexical", "semantic", "incidents", "hybrid"}:
            raise ValueError("Неизвестный способ поиска")
        if not 1 <= top_k <= 50:
            raise ValueError("Количество кандидатов должно быть от 1 до 50")
        query = _ticket_text(ticket) if ticket is not None else query.strip()
        response = SearchResponse(query=query)
        response.corpus.total_tickets = len(self._tickets)
        response.corpus.revision = self._corpus_revision()
        if not _normalized(query) or not self.knowledge_base.categories:
            response.abstained = True
            return response
        categories = self.knowledge_base.categories
        category_documents = []
        for category in categories:
            regulation = category.regulation
            guide = " ".join([regulation.title, regulation.content, *regulation.steps]) if regulation else ""
            category_documents.append("\n".join([category.name, category.description, " ".join(category.aliases),
                                                 " ".join(category.keywords), " ".join(category.examples), guide]))
        response.warnings.append("Выдача содержит кандидатов для проверки. Оценки не являются вероятностями; отказ для неизвестной категории не откалиброван.")
        examples = []
        grouped_texts = {}
        unreviewed = 0
        unmapped_labels = set()
        query_signature = _normalized(query)
        for example in self._tickets:
            category = self.knowledge_base.resolve_label(example.label) if example.has_valid_label else None
            if category is not None:
                response.corpus.mapped_tickets += 1
            elif example.has_valid_label:
                unmapped_labels.add(example.label)
            if example.metadata.get("auto_labeled") and not example.verified:
                unreviewed += 1
                continue
            text = _ticket_text(example)
            signature = _normalized(text)
            if not category or not signature or signature == query_signature or (ticket is not None and example.ticket_id == ticket.ticket_id):
                continue
            # Повторы одного шаблона не должны усиливать категорию.
            grouped_texts.setdefault(signature, []).append((category.id, example, text))
        conflicts = 0
        for candidates in grouped_texts.values():
            if len({item[0] for item in candidates}) > 1:
                conflicts += 1
                continue
            # Представитель дублей выбирается устойчиво, независимо от порядка выгрузки.
            examples.append(min(candidates, key=lambda item: item[1].ticket_id))
        if conflicts:
            response.warnings.append(f"Исключено текстов с противоречивыми метками: {conflicts}.")
        if unreviewed:
            response.warnings.append(f"Не использованы автоматически размеченные обращения без проверки: {unreviewed}.")
        response.corpus.unmapped_labels = sorted(unmapped_labels)
        response.corpus.independent_examples = len(examples)
        response.corpus.category_counts = {category.id: 0 for category in categories}
        for category_id, _, _ in examples:
            response.corpus.category_counts[category_id] += 1
        if unmapped_labels:
            shown = ", ".join(sorted(unmapped_labels)[:8])
            response.warnings.append(f"Метки выгрузки не связаны с текущим справочником: {shown}. Эти обращения не участвуют в сравнении по категориям; проверьте базу знаний и алиасы.")
        documents = category_documents + [text for _, _, text in examples]
        engines = []
        if mode in {"lexical", "hybrid", "incidents"}:
            engines.append(self.lexical_scorer)
        if mode in {"semantic", "hybrid"}:
            if self.semantic_scorer is not None:
                engines.append(self.semantic_scorer)
            else:
                response.warnings.append("Семантический адаптер не подключён.")
        score_sets = []
        for engine in engines:
            try:
                score_sets.append(self._scores(engine, query, documents))
                response.backends.append(engine.name)
            except Exception:
                response.warnings.append(f"Метод «{engine.name}» недоступен; его оценки не использованы.")
        if not score_sets:
            response.abstained = True
            return response
        combined = [sum(values) / len(values) for values in zip(*score_sets)]
        grouped = {category.id: [] for category in categories}
        for (category_id, example, _), score in zip(examples, combined[len(categories):]):
            grouped[category_id].append(IncidentEvidence(example.ticket_id, example.subject, round(score, 6)))
        if not examples and mode in {"incidents", "hybrid"}:
            response.warnings.append("Нет независимых размеченных примеров из выгрузки для сравнения.")
        for category, category_score in zip(categories, combined[:len(categories)]):
            evidence = sorted(grouped[category.id], key=lambda e: (-e.score, e.ticket_id))[:3]
            incident_count = response.corpus.category_counts[category.id]
            incident_score = sum(e.score for e in evidence) / len(evidence) if incident_count else None
            if mode == "incidents":
                score = incident_score or 0.0
            elif examples and mode == "hybrid":
                score = 0.7 * category_score + 0.3 * (incident_score or 0.0)
            else:
                score = category_score
            if score <= 0.01:
                continue
            response.results.append(CategoryMatch(category.id, category.name,
                [c.name for c in self.knowledge_base.path(category.id)], round(score, 6), round(category_score, 6),
                round(incident_score, 6) if incident_score is not None else None,
                evidence, category.regulation, incident_count=incident_count))
        response.results.sort(key=lambda item: (-item.score, item.category_id))
        response.results = response.results[:top_k]
        # Это правило показа кандидатов, а не оценённая вероятность корректности.
        response.abstained = not response.results
        return response
