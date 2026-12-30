from rank_bm25 import BM25Okapi
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document
from sentence_transformers import CrossEncoder
from sentence_transformers import CrossEncoder

from .parsing import chunks
from ..config import settings

_embed = None
store = None
docs = []
bm25 = None
reranker = None


def init():
    global _embed, store, docs, bm25
    _embed = HuggingFaceEmbeddings(model_name=settings.embedding_model)
    store = Chroma(
        collection_name="careerpilot",
        embedding_function=_embed,
        persist_directory=settings.chroma_dir,
    )
    try:
        data = store.get(include=["documents", "metadatas"])
        docs = [
            Document(page_content=value, metadata=metadata or {})
            for value, metadata in zip(data.get("documents", []), data.get("metadatas", []))
        ]
    except Exception:
        docs = []
    bm25 = BM25Okapi([doc.page_content.lower().split() for doc in docs]) if docs else None


def add_text(text, metadata):
    global docs, bm25
    parts = chunks(text)
    if not parts:
        return 0
    new_docs = [
        Document(page_content=part, metadata={**metadata, "chunk_index": index})
        for index, part in enumerate(parts)
    ]
    store.add_documents(new_docs)
    docs.extend(new_docs)
    bm25 = BM25Okapi([doc.page_content.lower().split() for doc in docs])
    return len(new_docs)


def _rrf(semantic, lexical, constant=60):
    """Reciprocal-rank fusion combines independent semantic and keyword rankings."""
    fused = {}
    for method, ranked in (("semantic", semantic), ("bm25", lexical)):
        for rank, doc in enumerate(ranked, start=1):
            key = (doc.metadata.get("owner"), doc.metadata.get("source"), doc.page_content)
            if key not in fused:
                fused[key] = {"doc": doc, "score": 0.0, "methods": set()}
            fused[key]["score"] += 1.0 / (constant + rank)
            fused[key]["methods"].add(method)
    return sorted(fused.values(), key=lambda item: item["score"], reverse=True)


def search(query, k=8, owner=None):
    global reranker
    if store is None or not query.strip():
        return []

    owner = str(owner) if owner is not None else None

    def visible(doc):
        return (
            doc.metadata.get("source") == "built-in career knowledge"
            or (owner is not None and doc.metadata.get("owner") == owner)
        )

    where = (
        {"$or": [{"source": "built-in career knowledge"}, {"owner": owner}]}
        if owner is not None
        else {"source": "built-in career knowledge"}
    )
    semantic = store.similarity_search(query, k=k, filter=where)
    lexical = []
    if bm25 and docs:
        scores = bm25.get_scores(query.lower().split())
        allowed = [index for index, doc in enumerate(docs) if visible(doc)]
        indices = sorted(allowed, key=lambda index: scores[index], reverse=True)[:k]
        lexical = [docs[index] for index in indices]

    fused = _rrf(semantic, lexical)
    candidates = [item["doc"] for item in fused]
    if not candidates:
        return []

    try:
        if reranker is None:
            reranker = CrossEncoder(settings.rerank_model)
        scores = reranker.predict([(query, doc.page_content) for doc in candidates])
        candidates = [doc for _, doc in sorted(zip(scores, candidates), key=lambda pair: pair[0], reverse=True)]
    except Exception:
        pass

    output = []
    for rank, doc in enumerate(candidates[:k], start=1):
        metadata = dict(doc.metadata)
        metadata["retrieval_rank"] = rank
        metadata["citation"] = metadata.get("source", "Knowledge base")
        output.append(Document(page_content=doc.page_content, metadata=metadata))
    return output
