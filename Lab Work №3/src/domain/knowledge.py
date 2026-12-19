"""Категории, необязательные регламенты и проверяемая иерархия знаний.

Модели не зависят от интерфейса, файловой системы и поисковых адаптеров.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


NonEmpty = Annotated[str, Field(min_length=1)]
MAX_TREE_DEPTH = 16


def normalize_label(value: str) -> str:
    """Одинаковое сопоставление меток для импорта и поиска."""
    return re.sub(r"\s+", " ", value.strip()).casefold()


class KnowledgeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Regulation(KnowledgeModel):
    id: NonEmpty
    title: NonEmpty
    version: NonEmpty = "1"
    content: str = ""
    steps: list[NonEmpty] = Field(default_factory=list)


class Category(KnowledgeModel):
    id: NonEmpty
    name: NonEmpty
    description: NonEmpty
    parent_id: NonEmpty | None = None
    aliases: list[NonEmpty] = Field(default_factory=list)
    keywords: list[NonEmpty] = Field(default_factory=list)
    examples: list[NonEmpty] = Field(default_factory=list)
    regulation: Regulation | None = None


class KnowledgeBase(KnowledgeModel):
    schema_version: Literal[2] = 2
    title: NonEmpty
    categories: list[Category] = Field(default_factory=list, max_length=5000)

    @field_validator("schema_version", mode="before")
    @classmethod
    def strict_schema_version(cls, value):
        if type(value) is not int or value != 2:
            raise ValueError("schema_version должен быть целым числом 2")
        return value

    @model_validator(mode="after")
    def validate_tree(self):
        index = {category.id: category for category in self.categories}
        if len(index) != len(self.categories):
            raise ValueError("ID категорий должны быть уникальными")
        labels: dict[str, str] = {}
        regulation_ids: set[str] = set()
        for category in self.categories:
            if category.parent_id is not None and category.parent_id not in index:
                raise ValueError(f"Неизвестный родитель категории {category.id}: {category.parent_id}")
            for label in [category.id, category.name, *category.aliases]:
                key = normalize_label(label)
                owner = labels.setdefault(key, category.id)
                if owner != category.id:
                    raise ValueError(f"Неоднозначный ID, название или алиас «{label}»: {owner}, {category.id}")
            if category.regulation:
                if category.regulation.id in regulation_ids:
                    raise ValueError(f"ID регламентов должны быть уникальными: {category.regulation.id}")
                regulation_ids.add(category.regulation.id)
            seen: set[str] = set()
            node = category
            while node is not None:
                if node.id in seen:
                    raise ValueError(f"Цикл в иерархии категорий: {category.id}")
                seen.add(node.id)
                if len(seen) > MAX_TREE_DEPTH:
                    raise ValueError(f"Глубина дерева превышает {MAX_TREE_DEPTH}")
                node = index.get(node.parent_id)
        return self

    def get_category(self, category_id: str) -> Category | None:
        return next((category for category in self.categories if category.id == category_id), None)

    def resolve_label(self, label: str) -> Category | None:
        """Точное совпадение ID, нормализованного имени или явного алиаса."""
        key = normalize_label(label)
        return next((category for category in self.categories
                     if key in {normalize_label(v) for v in [category.id, category.name, *category.aliases]}), None)

    def path(self, category_id: str) -> list[Category]:
        """Путь от корня до категории; неизвестный ID возвращает пустой путь."""
        index = {category.id: category for category in self.categories}
        path: list[Category] = []
        current = index.get(category_id)
        seen: set[str] = set()
        while current is not None:
            if current.id in seen or len(path) >= MAX_TREE_DEPTH:
                raise ValueError("Иерархия была некорректно изменена после валидации")
            seen.add(current.id)
            path.append(current)
            current = index.get(current.parent_id)
        return list(reversed(path))
