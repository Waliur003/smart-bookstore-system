"""One-time optional demo-catalog expansion: python scripts/expand_catalog.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Config
from app.repository import Repository
from app.seed import seed
from app.catalog_expansion import expand_catalog


def main():
    repo = Repository(Config.DATA_PATH)
    seed(repo)
    added = expand_catalog(repo)
    print(f'Added {added} demo books. Catalog now has {len(repo.read("books"))} books.')
    print(f'Data file: {repo.path}')


if __name__ == '__main__':
    main()
