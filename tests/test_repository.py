import os
from pathlib import Path

import pytest
from app import repository
from app.repository import write_atomic


def test_write_atomic_replaces_file(tmp_path):
    target = tmp_path / 'store.json'
    write_atomic(target, b'first')
    write_atomic(target, b'second')
    assert target.read_bytes() == b'second'
    assert [p.name for p in tmp_path.iterdir()] == ['store.json']


def test_failed_write_keeps_old_file_and_no_temp(tmp_path, monkeypatch):
    target = tmp_path / 'store.json'
    target.write_bytes(b'original')

    def crash(src, dst):
        raise OSError('disk full')

    monkeypatch.setattr(os, 'replace', crash)
    with pytest.raises(OSError):
        write_atomic(target, b'new')
    assert target.read_bytes() == b'original'
    assert [p.name for p in tmp_path.iterdir()] == ['store.json']


def test_failed_commit_leaves_store_unchanged(app, monkeypatch):
    repo = app.extensions['sbs_repo']
    before = Path(repo.path).read_bytes()
    monkeypatch.setattr(repository, 'write_atomic', lambda path, data: (_ for _ in ()).throw(OSError('disk full')))

    def change(db):
        db['accounts'][0]['balance_cents'] = 1

    with pytest.raises(OSError):
        repo.commit(change)
    assert Path(repo.path).read_bytes() == before


def break_store(kind):
    def change(db):
        account, book = db['accounts'][0], db['books'][0]
        if kind == 'duplicate id':
            db['books'].append(dict(book))
        elif kind == 'bad role':
            account['role'] = 'ADMIN'
        elif kind == 'bad status':
            account['status'] = 'banned'
        elif kind == 'float balance':
            account['balance_cents'] = 10.5
        elif kind == 'negative stock':
            book['stock'] = -1
        elif kind == 'orphaned order':
            db['orders'].append({'id': 'o1', 'account_id': 'ghost', 'lines': []})
        elif kind == 'orphaned order line':
            db['orders'].append({'id': 'o1', 'account_id': 'rc1', 'lines': [{'book_id': 'ghost'}]})
        elif kind == 'orphaned review':
            db['reviews'].append({'id': 'r1', 'account_id': 'ghost', 'book_id': 'b1'})
        elif kind == 'orphaned view':
            db['views'].append({'account_id': 'ghost', 'book_id': 'b1', 'count': 1})
    return change


@pytest.mark.parametrize('kind', ['duplicate id', 'bad role', 'bad status', 'float balance', 'negative stock',
                                  'orphaned order', 'orphaned order line', 'orphaned review', 'orphaned view'])
def test_invalid_changes_are_rejected_and_not_written(app, kind):
    repo = app.extensions['sbs_repo']
    before = Path(repo.path).read_bytes()
    with pytest.raises(ValueError):
        repo.commit(break_store(kind))
    assert Path(repo.path).read_bytes() == before
