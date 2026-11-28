from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend.core.config import Settings


def test_partial_startup_failure_closes_already_created_resources(tmp_path, monkeypatch):
    closed = []
    database = SimpleNamespace(open=Mock(), pool=SimpleNamespace(close=lambda: closed.append('database')))
    embeddings = SimpleNamespace(close=lambda: closed.append('embeddings'))
    vision = SimpleNamespace(close=lambda: closed.append('vision'))
    llm = SimpleNamespace(close=lambda: closed.append('llm'))
    monkeypatch.setattr(main, 'Database', lambda settings: database)
    monkeypatch.setattr(main, 'Embeddings', lambda settings: embeddings)
    monkeypatch.setattr(main, 'Vision', lambda settings: vision)
    monkeypatch.setattr(main, 'LLM', lambda settings: llm)
    monkeypatch.setattr(main, 'ChatCompletion', Mock(side_effect=RuntimeError('provider initialization failed')))
    app = main.create_app(Settings(_env_file=None, storage_dir=tmp_path, worker_enabled=False))
    with pytest.raises(RuntimeError, match='provider initialization failed'):
        with TestClient(app):
            pass
    assert closed == ['llm', 'vision', 'embeddings', 'database']
