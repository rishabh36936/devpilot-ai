"""Oversized chunks must never reach the embedder above its token limit."""

from backend.rag import embeddings


def test_cap_truncates_only_oversized_texts() -> None:
    big = "x" * (embeddings.MAX_EMBED_CHARS * 3)
    out = embeddings._cap(["short", big])
    assert out[0] == "short"
    assert len(out[1]) == embeddings.MAX_EMBED_CHARS


def test_cap_keeps_length_and_order() -> None:
    texts = [f"t{i}" * (i + 1) for i in range(5)]
    out = embeddings._cap(texts)
    assert len(out) == len(texts)
    assert all(a == b[: embeddings.MAX_EMBED_CHARS] for a, b in zip(out, texts, strict=True))
