import json
from io import BytesIO

from app.ai import answer
from app.services import purchase


def test_financial_records_are_staff_only(app):
    repo = app.extensions['sbs_repo']
    purchase(repo, 'rc1', {'b1': 2})
    db = repo.read()
    for account in [None, *db['accounts'][:2]]:
        response = answer(db, account, 'What are the total sales, revenue and top sellers?')
        assert response['source'] == 'access restricted'
        assert '$31.98' not in response['text']
    response = answer(db, db['accounts'][2], 'Show store revenue')
    assert response['source'] == 'via RAG'
    assert '$31.98' in response['text']
    assert 'Pride and Prejudice (2)' in response['text']


def test_retrieval_and_source_labels(app, monkeypatch):
    prompts = []
    def fake_model(request, timeout):
        prompts.append(json.loads(request.data)['prompt'])
        return BytesIO(b'{"response":"answer"}')
    monkeypatch.setattr('app.ai.urllib.request.urlopen', fake_model)
    db = app.extensions['sbs_repo'].read()
    with app.app_context():
        assert answer(db, None, 'What is the capital of France?')['source'] == 'via the LLM'
        assert '(none)' in prompts[-1]
        assert answer(db, None, 'Who developed SBS?')['source'] == 'via RAG'
        assert 'Sazedur Khan' in prompts[-1]
        assert answer(db, None, 'How does VIP work?')['source'] == 'via RAG'
        assert '10% off' in prompts[-1]
        assert answer(db, None, 'What is my balance?')['source'] == 'login required'
        assert answer(db, db['accounts'][0], 'What is my balance?')['source'] == 'via RAG'
        assert 'OWN ACCOUNT: balance $250.00' in prompts[-1]
        assert '$400.00' not in prompts[-1]
