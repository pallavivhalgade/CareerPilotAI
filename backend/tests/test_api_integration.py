"""Exercise real HTTP routes, database, Chroma and BM25 with deterministic model doubles.

Not a live language-model or model-quality benchmark.
"""
from hashlib import sha256
import json

from fastapi.testclient import TestClient
from langchain_community.vectorstores import Chroma
from langchain_core.embeddings import Embeddings
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import Base, get_db
from app import main
from app.main import app
from app.services import agents, interview, rag
from app.routers import core
from app.services.retrieval import tokens


class DeterministicEmbeddings(Embeddings):
    """Hashed bag-of-words vectors solely for testing API integration."""
    def embed_query(self, text):
        vector = [0.0] * 128
        for word in tokens(text):
            vector[int.from_bytes(sha256(word.encode()).digest()[:2], 'big') % 128] += 1
        return vector

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


class TestRanker:
    def predict(self, pairs):
        return [len(set(tokens(query)) & set(tokens(document))) for query, document in pairs]


def test_full_api_workflow(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + str(tmp_path / 'test.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    monkeypatch.setattr(main, 'engine', engine)
    Session = sessionmaker(bind=engine)

    def test_db():
        with Session() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    monkeypatch.setattr(settings, 'secret_key', 'test-secret-only-not-for-production-12345')
    vector_store = Chroma(collection_name='integration-test', embedding_function=DeterministicEmbeddings(), persist_directory=str(tmp_path / 'chroma'))
    monkeypatch.setattr(rag, 'store', vector_store)
    monkeypatch.setattr(rag, 'docs', [])
    monkeypatch.setattr(rag, 'reranker', TestRanker())
    monkeypatch.setattr(rag, 'init', lambda: None)
    day = {'focus':'SQL','why':'Job requires SQL','tasks':['Review joins','Practice query'],'deliverable':'SQL query','interview_prompt':'Explain joins.'}
    monkeypatch.setattr(agents, 'ask', lambda *args, **kwargs: (json.dumps([day.copy() for _ in range(7)]), 1.0))
    monkeypatch.setattr(interview, 'ask', lambda system, *args, **kwargs: (
        json.dumps({'score':85,'correctness':85,'relevance':85,'completeness':85,'communication':85,'feedback':'Good explanation','follow_up':'Explain indexes'}) if 'Evaluate' in system else 'How would you design a SQL query?', 1.0))
    monkeypatch.setattr(core, 'ask', lambda *args, **kwargs: ('Use Python SQL project evidence [1].', 1.0))

    try:
        with TestClient(app) as client:
            def register(email):
                response = client.post('/auth/register', json={'email':email, 'password':'ExamplePassword123!'})
                assert response.status_code == 200, response.text
                return {'Authorization':'Bearer '+response.json()['token']}

            alice = register('alice@example.com')
            bob = register('bob@example.com')
            assert client.post('/auth/login', json={'email':'alice@example.com','password':'ExamplePassword123!'}).status_code == 200
            assert client.get('/dashboard').status_code == 401
            resume = 'Python FastAPI SQL developer building a customer API project.'
            job = 'We need Python, SQL, FastAPI and Docker skills for backend service development.'
            response = client.post('/resume/extract', headers=alice, files={'file':('resume.txt',resume,'text/plain')})
            assert response.status_code == 200 and response.json()['text'] == resume
            for head, text in [(alice,'Python SQL project evidence owner ALICEONLY'), (bob,'Python SQL private secret BOBONLY')]:
                response = client.post('/knowledge/add', headers=head, files={'file':('resume.txt',text,'text/plain')})
                assert response.status_code == 200 and response.json()['chunks'] > 0
            chat = client.post('/chat', headers=alice, json={'query':'Python SQL project','resume_text':resume,'job_text':job})
            assert chat.status_code == 200, chat.text
            assert any('ALICEONLY' in source['excerpt'] for source in chat.json()['sources'])
            assert all('BOBONLY' not in source['excerpt'] for source in chat.json()['sources'])
            analysis = client.post('/analysis', headers=alice, json={'resume_text':resume,'job_text':job})
            assert analysis.status_code == 200, analysis.text
            assert len(analysis.json()['plan']) == 7
            assert analysis.json()['plan_mode'] == 'llm'
            assert 'docker' in analysis.json()['ats']['missing_skills']
            start = client.post('/interview/start', headers=alice, json={'resume_text':resume,'job_text':job})
            assert start.status_code == 200, start.text
            answer = {'session_id':start.json()['session_id'],'question':start.json()['question'],'answer':'Use indexes and JOINs.','job_text':job}
            assert client.post('/interview/answer', headers=bob,json=answer).status_code == 404
            feedback = client.post('/interview/answer', headers=alice,json=answer)
            assert feedback.status_code == 200 and feedback.json()['evaluation']['score'] == 85, feedback.text
            assert client.get('/dashboard', headers=alice).json()['analyses'] == 1
            assert client.get('/dashboard', headers=bob).json()['analyses'] == 0
    finally:
        engine.dispose()
        vector_store._client.delete_collection(vector_store._collection.name)
