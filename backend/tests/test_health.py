from unittest.mock import Mock, patch

import requests

from app.services.health import capabilities


def test_account_available_but_model_unavailable():
    with patch('app.services.health.requests.get', side_effect=requests.ConnectionError):
        status = capabilities(True, True, 'http://localhost:11434', 'llama3.2:3b')
    assert status['auth'] is True
    assert status['retrieval'] is True
    assert status['ai'] is False


def test_required_model_and_retrieval_are_checked():
    response = Mock()
    response.json.return_value = {'models': [{'name': 'llama3.2:3b'}]}
    with patch('app.services.health.requests.get', return_value=response):
        assert capabilities(True, True, 'http://localhost:11434', 'llama3.2:3b')['ai'] is True
        assert capabilities(True, False, 'http://localhost:11434', 'llama3.2:3b')['ai'] is False
        assert capabilities(False, True, 'http://localhost:11434', 'llama3.2:3b')['auth'] is False
        assert capabilities(True, True, 'http://localhost:11434', 'different-model')['ai'] is False
