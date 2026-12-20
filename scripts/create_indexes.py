"""Crée tous les index de l'étape 4 (idempotent). Usage : python -m scripts.create_indexes"""
from elearning.db import get_db
from elearning.schema import INDEXES, create_indexes


def main():
    db = get_db()
    names = create_indexes(db)
    for (coll, keys, _opts, feats), name in zip(INDEXES, names):
        print(f"{coll:13s} {name:28s} {dict(keys)}  -> {feats}")


if __name__ == "__main__":
    main()
