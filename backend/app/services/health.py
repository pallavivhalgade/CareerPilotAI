"""Readiness is distinct from account/API liveness."""
import shutil
import requests


def capabilities(database_ok, retrieval_ok, base_url, model):
    model_ok = False
    try:
        response = requests.get(base_url.rstrip('/') + '/api/tags', timeout=2)
        response.raise_for_status()
        expected = model if ':' in model else model + ':latest'
        model_ok = any(item.get('name') == expected or item.get('model') == expected
                       for item in response.json().get('models', []))
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        pass
    return {
        'auth': bool(database_ok),
        'retrieval': bool(database_ok and retrieval_ok),
        'llm': model_ok,
        'ocr': bool(shutil.which('tesseract')),
        'ai': bool(database_ok and retrieval_ok and model_ok),
    }
