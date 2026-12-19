"""Строгий JSON v2 и явная миграция прежнего формата статей JSONL."""
from __future__ import annotations

import hashlib
import json
from src.domain.entities import KnowledgeArticle
from src.domain.knowledge import Category, KnowledgeBase, Regulation, normalize_label


MAX_JSON_BYTES = 10 * 1024 * 1024


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повторяющийся ключ JSON: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"Недопустимая константа JSON: {value}")


class JsonKnowledgeCodec:
    @staticmethod
    def _text(payload: str | bytes) -> str:
        if not isinstance(payload, (str, bytes)):
            raise ValueError("Ожидается текст JSON или UTF-8 bytes")
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
        if len(raw) > MAX_JSON_BYTES:
            raise ValueError("Размер базы знаний превышает 10 MiB")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("База знаний должна быть в UTF-8") from exc

    def loads(self, payload: str | bytes) -> KnowledgeBase:
        try:
            data = json.loads(self._text(payload), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        except (json.JSONDecodeError, RecursionError) as exc:
            raise ValueError(f"Некорректный JSON базы знаний: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("Ожидается объект JSON со schema_version, title и categories")
        if not {"schema_version", "title", "categories"}.issubset(data):
            raise ValueError("Обязательные поля JSON: schema_version, title, categories")
        return KnowledgeBase.model_validate(data)

    def dumps(self, knowledge: KnowledgeBase) -> str:
        # Повторная проверка защищает экспорт от мутации списков после создания модели.
        validated = KnowledgeBase.model_validate(knowledge.model_dump())
        return json.dumps(validated.model_dump(mode="json"), ensure_ascii=False, indent=2, allow_nan=False)

    def loads_jsonl(self, payload: str | bytes) -> KnowledgeBase:
        articles = []
        for number, line in enumerate(self._text(payload).splitlines(), 1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
                article = KnowledgeArticle.model_validate(raw)
            except (ValueError, RecursionError) as exc:
                raise ValueError(f"Ошибка старого JSONL в строке {number}: {exc}") from exc
            articles.append(article)
        if not articles:
            raise ValueError("JSONL не содержит статей")
        if len({a.knowledge_id for a in articles}) != len(articles):
            raise ValueError("ID статей JSONL должны быть уникальными")
        groups: dict[str, list[KnowledgeArticle]] = {}
        for article in articles:
            category = (article.category or article.title).strip()
            groups.setdefault(normalize_label(category), []).append(article)
        categories = []
        for key, group in groups.items():
            name = (group[0].category or group[0].title).strip()
            if len(group) == 1:
                article = group[0]
                categories.append(self._category(article, name))
            else:
                parent_id = "legacy-group-" + hashlib.sha256(key.encode()).hexdigest()[:12]
                categories.append(Category(id=parent_id, name=name, description=f"Группа регламентов: {name}"))
                for article in group:
                    child = self._category(article, f"{name} / {article.title}")
                    child.parent_id = parent_id
                    categories.append(child)
        return KnowledgeBase(title="База знаний, преобразованная из JSONL", categories=categories)

    @staticmethod
    def _category(article: KnowledgeArticle, name: str) -> Category:
        content = article.content or ""
        regulation = Regulation(id=article.knowledge_id, title=article.title, content=content) if content.strip() else None
        return Category(id=article.knowledge_id, name=name, description=article.summary or article.title,
                        keywords=article.keywords, examples=article.examples, regulation=regulation)
