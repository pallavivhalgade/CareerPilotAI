"""Model-independent fusion and corpus isolation helpers."""
import re
from collections import defaultdict


def tokens(text):
    return re.findall(r'[a-z0-9]+(?:[+#]+)?', text.lower())


def visible(doc, owner):
    meta = doc.metadata
    if owner is not None and str(meta.get('owner')) == str(owner):
        return True
    return meta.get('source') == 'built-in career knowledge' and meta.get('owner') is None


def reciprocal_rank_fusion(rankings, constant=60):
    """Fuse rankings without comparing incompatible BM25 and vector scores."""
    scores = defaultdict(float)
    documents = {}
    for ranking in rankings:
        seen = set()
        for rank, document in enumerate(ranking, 1):
            key = document.page_content
            if key in seen:
                continue
            seen.add(key)
            documents.setdefault(key, document)
            scores[key] += 1 / (constant + rank)
    return [documents[key] for key in sorted(scores, key=lambda k: -scores[k])]
