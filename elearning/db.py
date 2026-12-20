"""Connexion à MongoDB à partir des variables d'environnement (.env)."""
import os
from functools import lru_cache

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

load_dotenv()


def get_client(uri: str | None = None) -> MongoClient:
    return _client(uri or os.environ.get("MONGODB_URI"))


@lru_cache(maxsize=None)
def _client(uri: str | None) -> MongoClient:
    if not uri:
        raise RuntimeError("MONGODB_URI manquant : copier .env.example en .env")
    # tz_aware : les dates sont renvoyées en UTC avec fuseau
    return MongoClient(uri, tz_aware=True, appname="elearning-groupe-d")


def get_db(name: str | None = None, uri: str | None = None):
    return get_client(uri)[name or os.environ.get("MONGODB_DB", "elearning")]


# Options des transactions multi-documents (F7, F10)
TXN_OPTS = dict(read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"))
