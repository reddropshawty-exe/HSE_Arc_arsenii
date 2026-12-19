"""Доменные сущности системы анализа инцидентов технической поддержки."""
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field
from src.domain.results import ExtractionResult


class FieldType(str, Enum):
    """Поддерживаемые типы динамически извлекаемых признаков."""
    BOOLEAN = "boolean"
    NUMERIC = "numeric"
    TEXT = "text"


class CustomFieldSpec(BaseModel):
    """Спецификация кастомного поля для обогащения через LLM."""
    name: str = Field(..., description="Уникальный идентификатор/название признака (например, is_bug)")
    field_type: FieldType = Field(..., description="Тип признака (boolean, numeric, text)")
    prompt_instruction: str = Field(..., description="Инструкция для LLM по извлечению значения")


class Ticket(BaseModel):
    """Каноническая модель инцидента (тикета)."""
    ticket_id: str = Field(..., description="Уникальный ID тикета")
    subject: str = Field(..., description="Тема инцидента")
    description: str = Field(..., description="Исходное описание проблемы")
    dialogue: str = Field(default="", description="Лог переписки / комментариев специалиста")
    label: str = Field(default="unclassified", description="Исходная категория или метка системы")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Служебные метаданные")
    enriched_fields: dict[str, Any] = Field(default_factory=dict, description="Динамически обогащенные признаки")
    enrichment_results: dict[str, ExtractionResult] = Field(default_factory=dict)
    verified: bool = Field(default=False, description="Флаг верификации аналитиком (Human-in-the-Loop)")

    def get_full_text(self) -> str:
        """Возвращает склеенный текст тикета для анализа и векторизации."""
        parts = [f"Тема: {self.subject}", f"Описание: {self.description}"]
        if self.dialogue:
            parts.append(f"Диалог / Решение: {self.dialogue}")
        return "\n".join(parts)

    def has_sufficient_content(self) -> bool:
        """
        Проверяет достаточность данных для смыслового анализа:
        обязательно наличие темы (subject) И хотя бы одного из блоков: description или dialogue.
        """
        has_subj = bool(self.subject and str(self.subject).strip() and str(self.subject).strip().lower() != "без темы")
        has_desc = bool(self.description and str(self.description).strip())
        has_diag = bool(self.dialogue and str(self.dialogue).strip())
        return has_subj and (has_desc or has_diag)

    @property
    def has_valid_label(self) -> bool:
        """Проверяет наличие содержательной метки категории."""
        if self.label is None:
            return False
        clean = str(self.label).strip().lower()
        return clean not in ("unclassified", "без метки", "none", "nan", "null", "")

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


class KnowledgeArticle(BaseModel):
    """Каноническая модель статьи базы знаний."""
    knowledge_id: str = Field(..., description="Уникальный ID регламента")
    title: str = Field(..., description="Название регламента/статьи")
    summary: str = Field(..., description="Краткое содержание регламента")
    category: Optional[str] = Field(default=None, description="Категория регламента")
    keywords: list[str] = Field(default_factory=list, description="Ключевые слова")
    content: Optional[str] = Field(default=None, description="Полный текст регламента")
    examples: list[str] = Field(default_factory=list, description="Примеры типичных инцидентов")

    def get_search_chunk(self) -> str:
        """Синтетический чанк для векторизации."""
        chunks = [self.title, self.summary]
        if self.keywords:
            chunks.append(", ".join(self.keywords))
        if self.examples:
            chunks.append("Примеры: " + " | ".join(self.examples))
        return " | ".join(chunks)
