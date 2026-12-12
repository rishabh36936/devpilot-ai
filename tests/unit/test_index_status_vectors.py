"""index_info must not call a repo 'indexed' when its vector store has no chunks for that repo+branch."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.services import repos as repos_svc


class _Result:
    def __init__(self, row):
        self._row = row

    def scalars(self):
        return self

    def first(self):
        return self._row


class _DB:
    def __init__(self, run):
        self._run = run

    async def execute(self, _q):
        return _Result(self._run)


class _Store:
    def __init__(self, count=None, error=None):
        self._count, self._error = count, error

    async def count(self, flt=None):
        if self._error:
            raise self._error
        return self._count


class _Github:
    async def resolve_ref(self, _full_name, _branch):
        return "abc123"


def _container(store):
    return SimpleNamespace(store=store, github=_Github())


REPO = SimpleNamespace(id="r1", full_name="pallets/markupsafe")
RUN = SimpleNamespace(commit_sha="abc123")


@pytest.mark.asyncio
async def test_empty_vector_store_reports_not_indexed(monkeypatch):
    monkeypatch.setattr(repos_svc, "get_container", lambda: _container(_Store(count=0)))
    info = await repos_svc.index_info(_DB(RUN), REPO, "main")
    assert info["indexed_commit"] == ""
    assert info["stale"] is False


@pytest.mark.asyncio
async def test_populated_vector_store_reports_indexed(monkeypatch):
    monkeypatch.setattr(repos_svc, "get_container", lambda: _container(_Store(count=171)))
    info = await repos_svc.index_info(_DB(RUN), REPO, "main")
    assert info["indexed_commit"] == "abc123"


@pytest.mark.asyncio
async def test_unreachable_store_keeps_status_best_effort(monkeypatch):
    monkeypatch.setattr(repos_svc, "get_container", lambda: _container(_Store(error=RuntimeError("qdrant down"))))
    info = await repos_svc.index_info(_DB(RUN), REPO, "main")
    assert info["indexed_commit"] == "abc123"


@pytest.mark.asyncio
async def test_no_finished_run_stays_not_indexed(monkeypatch):
    monkeypatch.setattr(repos_svc, "get_container", lambda: _container(_Store(count=171)))
    info = await repos_svc.index_info(_DB(None), REPO, "main")
    assert info["indexed_commit"] == ""
