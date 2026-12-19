"""Composition root аудита для интерфейса, CLI и будущего API."""
from src.application.category_audit_service import CategoryAuditService
from src.infrastructure.audit.adapters import (AgglomerativeAuditClusterer, DBSCANAuditClusterer,
                                               KMeansAuditClusterer, SVDAuditProjector,
                                               SemanticAuditVectorizer, TfidfAuditVectorizer)


def create_category_audit_service() -> CategoryAuditService:
    return CategoryAuditService(
        vectorizers={"tfidf": TfidfAuditVectorizer(), "semantic": SemanticAuditVectorizer()},
        clusterers={"kmeans": KMeansAuditClusterer(), "agglomerative": AgglomerativeAuditClusterer(),
                    "dbscan": DBSCANAuditClusterer()},
        projector=SVDAuditProjector(),
    )
