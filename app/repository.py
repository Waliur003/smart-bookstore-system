import copy
import json
import os
import tempfile
from pathlib import Path
from filelock import FileLock

COLLECTIONS = ('accounts', 'sessions', 'books', 'orders', 'reviews', 'audit', 'taboo_words', 'policies', 'views')
BIOMETRIC_KINDS = ('face', 'voice')

def write_atomic(path, data):
    """Write bytes to path through a temporary sibling file and an atomic replace."""
    path = Path(path)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile('wb', dir=path.parent, prefix='.snapshot-',
                                         suffix='.tmp', delete=False) as f:
            temp_path = f.name
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)

class Repository:
    def __init__(self, filename):
        self.path = Path(filename)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(str(self.path) + '.lock', timeout=10)
        if not self.path.exists():
            self.commit(lambda db: None)

    def _load(self):
        if not self.path.exists():
            return {k: [] for k in COLLECTIONS}
        with self.path.open(encoding='utf-8') as f:
            data = json.load(f)
        for key in COLLECTIONS:
            data.setdefault(key, [])
        return data

    def read(self, collection=None):
        with self.lock:
            data = self._load()
            return copy.deepcopy(data if collection is None else data[collection])

    def commit(self, change):
        with self.lock:
            data = copy.deepcopy(self._load())
            result = change(data)
            self._validate(data)
            write_atomic(self.path, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))
            return result

    @staticmethod
    def _validate(db):
        for group in ('accounts', 'books', 'orders', 'reviews'):
            ids = [x['id'] for x in db[group]]
            if len(ids) != len(set(ids)):
                raise ValueError(f'Duplicate IDs in {group}')
        accounts = {a['id'] for a in db['accounts']}
        books = {b['id'] for b in db['books']}
        for a in db['accounts']:
            if a['role'] not in ('RC', 'VC', 'SU') or a['status'] not in ('active', 'suspended'):
                raise ValueError('Invalid account role/status')
            if not isinstance(a['balance_cents'], int):
                raise ValueError('Balance must be stored as integer cents')
            enrolled = a.get('enrolled')
            if (not isinstance(enrolled, dict) or set(enrolled) != set(BIOMETRIC_KINDS)
                    or not all(type(v) is bool for v in enrolled.values())):
                raise ValueError('Account enrolled flags must be {"face": bool, "voice": bool}')
        for b in db['books']:
            if b['stock'] < 0 or b['price_cents'] < 0:
                raise ValueError('Invalid book price/stock')
        for order in db['orders']:
            if order['account_id'] not in accounts:
                raise ValueError('Orphaned order')
            for line in order['lines']:
                if line['book_id'] not in books:
                    raise ValueError('Orphaned order line')
        for r in db['reviews']:
            if r['book_id'] not in books or (r['account_id'] is not None and r['account_id'] not in accounts):
                raise ValueError('Orphaned review')
        for v in db['views']:
            if v['book_id'] not in books or v['account_id'] not in accounts:
                raise ValueError('Orphaned browsing record')
