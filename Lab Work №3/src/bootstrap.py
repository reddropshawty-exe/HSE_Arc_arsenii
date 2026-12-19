"""Сборка зависимостей; application не выбирает конкретные адаптеры."""
from pathlib import Path
from src.application.knowledge_service import KnowledgeService
from src.infrastructure.knowledge.json_codec import JsonKnowledgeCodec
from src.infrastructure.knowledge.similarity import TfidfSimilarity, SentenceTransformerSimilarity


def create_knowledge_service(path: Path | None = None, *, semantic=True) -> KnowledgeService:
    codec = JsonKnowledgeCodec()
    service = KnowledgeService(codec, TfidfSimilarity(), SentenceTransformerSimilarity() if semantic else None)
    if path is not None:
        if path.suffix.lower() == ".jsonl":
            service.import_jsonl(path.read_bytes())
        else:
            service.import_json(path.read_bytes())
    return service
