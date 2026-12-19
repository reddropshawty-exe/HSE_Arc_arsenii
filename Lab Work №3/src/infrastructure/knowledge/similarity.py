"""Статистический и нейросетевой адаптеры одного порта сходства."""
from functools import lru_cache
import numpy as np


class TfidfSimilarity:
    name = "TF-IDF: слова и символьные n-граммы"

    def score(self, query, documents):
        if not documents:
            return []
        matrix, vectorizers = _tfidf_index(tuple(documents))
        scores = []
        for index, vectorizer in zip(matrix, vectorizers):
            scores.append((index @ vectorizer.transform([query]).T).toarray().ravel())
        return np.mean(scores, axis=0).tolist()


@lru_cache(maxsize=4)
def _tfidf_index(documents):
    from sklearn.feature_extraction.text import TfidfVectorizer
    matrices, vectorizers = [], []
    for options in ({"analyzer": "char_wb", "ngram_range": (3, 5)}, {"analyzer": "word", "ngram_range": (1, 2)}):
        vectorizer = TfidfVectorizer(lowercase=True, sublinear_tf=True, **options)
        try:
            matrix = vectorizer.fit_transform(documents)
        except ValueError:
            continue
        matrices.append(matrix)
        vectorizers.append(vectorizer)
    if not matrices:
        raise ValueError("В документах нет текста для индексации")
    return matrices, vectorizers


class SentenceTransformerSimilarity:
    """Ошибка модели передаётся вызывающему сервису; скрытой подмены нет."""
    def __init__(self, model_name="cointegrated/rubert-tiny2"):
        self.model_name = model_name
        self.name = f"SentenceTransformer: {model_name}"
        self._model = None
        self._documents = None
        self._embeddings = None

    def score(self, query, documents):
        if not documents:
            return []
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name, device="cpu", local_files_only=True)
        if self._documents != tuple(documents):
            embeddings = self._model.encode(documents, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
            self._documents = tuple(documents)
            self._embeddings = embeddings
        query_embedding = self._model.encode([query], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)[0]
        return np.clip(self._embeddings @ query_embedding, 0, 1).tolist()
