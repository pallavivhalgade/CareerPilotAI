"""Evaluate ranked retrieval against labeled relevance (no LLM judge)."""


def ranking_metrics(ranked_ids, relevant_ids, k=5):
    relevant = set(relevant_ids)
    if k <= 0 or not relevant:
        raise ValueError('k must be positive and at least one relevant ID is required')
    retrieved = list(dict.fromkeys(ranked_ids))[:k]
    first = next((i for i, item in enumerate(retrieved, 1) if item in relevant), None)
    return {
        'recall_at_k': len(set(retrieved) & relevant) / len(relevant),
        'reciprocal_rank': 1 / first if first else 0.0,
    }
