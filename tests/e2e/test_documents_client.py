"""Streamlit ApiClient document methods against a REAL backend: upload, library, grounded ask, delete, role checks."""

from __future__ import annotations

import pytest

from frontend.services.api_client import ApiClient, ApiError

MARKER = "The zebra protocol rotates signing keys every ninety days."


@pytest.fixture
def client_for(frontend_env):
    tokens: dict[str, str] = {}

    def make(role: str) -> ApiClient:
        # dev_login issues a bearer token for the given role; the client forwards it.
        raw = ApiClient(frontend_env, lambda: None)
        tok = raw.dev_login(f"{role.lower()}-docs@example.com", role)["access_token"]
        tokens[role] = tok
        return ApiClient(frontend_env, lambda: tok)

    return make


def test_developer_uploads_asks_and_deletes(client_for):
    dev = client_for("DEVELOPER")
    out = dev.kb_upload("zebra-policy.txt", MARKER.encode())
    assert out["file"] == "zebra-policy.txt"
    assert out["chunks"] >= 1

    names = [d["file"] for d in dev.kb_documents()]
    assert "zebra-policy.txt" in names
    assert dev.kb_stats()["documents"] >= 1

    events = list(dev.kb_ask("How often are signing keys rotated?"))
    kinds = [e.event for e in events]
    assert "retrieval" in kinds
    retrieval = next(e.data for e in events if e.event == "retrieval")
    assert any(h["file"] == "zebra-policy.txt" for h in retrieval["hits"])
    assert kinds[-1] == "final"
    assert events[-1].data["status"] in {"answered", "not_found", "error"}

    dev.kb_delete("zebra-policy.txt")
    assert "zebra-policy.txt" not in [d["file"] for d in dev.kb_documents()]
    with pytest.raises(ApiError) as missing:
        dev.kb_delete("zebra-policy.txt")
    assert missing.value.status == 404


def test_viewer_cannot_upload_or_delete(client_for):
    viewer = client_for("VIEWER")
    with pytest.raises(ApiError) as up:
        viewer.kb_upload("x.txt", b"hello")
    assert up.value.status == 403
    with pytest.raises(ApiError) as rm:
        viewer.kb_delete("x.txt")
    assert rm.value.status == 403
