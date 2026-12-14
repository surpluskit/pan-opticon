from __future__ import annotations

import os

import requests

from ..config import Source
from ..http import make_session
from ..storage import RawStore, Snapshot


class MissingCredential(RuntimeError):
    pass


class Collector:
    """Pulls one source into the raw store. Subclasses implement run()."""

    def __init__(self, source: Source, store: RawStore, session: requests.Session | None = None):
        self.source = source
        self.store = store
        self.session = session or make_session()

    def env_key(self) -> str:
        name = self.source.get("env_key")
        value = os.environ.get(name, "") if name else ""
        if not value:
            raise MissingCredential(f"{self.source.id}: set {name} in the environment")
        return value

    def run(self, max_pages: int | None = None) -> list[Snapshot]:
        raise NotImplementedError
