from threading import RLock

from rank_bm25 import BM25Okapi
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document
from sentence_transformers import CrossEncoder

from .parsing import chunks
from .retrieval import tokens, visible, reciprocal_rank_fusion
from ..config import settings

_embed = None
store = None
docs = []
bm25 = None  # retained for compatibility; lexical indices are built per visible corpus
reranker = None
_lock = RLock()
_rank_lock = RLock()


def init():
    global _embed, store, docs, bm25
    with _lock:
        _embed = HuggingFaceEmbeddings(model_name=settings.embedding_model)
        store = Chroma(collection_name='careerpilot', embedding_function=_embed,
                       persist_directory=settings.chroma_dir)
        data = store.get(include=['documents', 'metadatas'])
        docs = [Document(page_content=x, metadata=m or {})
                for x, m in zip(data.get('documents', []), data.get('metadatas', []))]
        bm25 = None


def add_text(text, metadata):
    parts = chunks(text)
    if not parts:
        raise ValueError('Cannot index empty text')
    new = [Document(page_content=part, metadata={**metadata, 'chunk': i + 1})
           for i, part in enumerate(parts)]
    with _lock:
        if store is None:
            raise RuntimeError('Retrieval store is not initialized')
        store.add_documents(new)
        docs.extend(new)
    return len(new)


def search(query, k=8, owner=None):
    global reranker
    if not query.strip() or k <= 0:
        return []
    k = min(k, 20)
    owner = str(owner) if owner is not None else None
    where = {'$or': [{'source': 'built-in career knowledge'}, {'owner': owner}]} if owner is not None else {'source': 'built-in career knowledge'}
    with _lock:
        allowed = [doc for doc in docs if visible(doc, owner)]
        if not allowed or store is None:
            return []
        candidate_count = min(len(allowed), max(k * 3, 12))
        try:
            semantic = [doc for doc in store.similarity_search(query, k=candidate_count, filter=where)
                        if visible(doc, owner)]
        except Exception:
            semantic = []
    # Compute BM25 IDF only on documents the requester may read.
    query_tokens = tokens(query)
    corpus = [tokens(doc.page_content) for doc in allowed]
    lexical = []
    if query_tokens and any(corpus):
        index = BM25Okapi(corpus)
        scores = index.get_scores(query_tokens)
        terms = set(query_tokens)
        indices = [i for i, words in enumerate(corpus) if terms.intersection(words)]
        indices.sort(key=lambda i: scores[i], reverse=True)
        lexical = [allowed[i] for i in indices[:candidate_count]]
    candidates = reciprocal_rank_fusion([semantic, lexical])[:max(k * 3, 12)]
    if not candidates:
        return []
    # Rank fusion remains the deterministic fallback if the model cannot load.
    try:
        with _rank_lock:
            if reranker is None:
                reranker = CrossEncoder(settings.rerank_model)
            values = reranker.predict([(query, d.page_content) for d in candidates])
        candidates = [d for _, d in sorted(zip(values, candidates), key=lambda item: item[0], reverse=True)]
    except Exception:
        pass
    return candidates[:k]
