# RAG design

**Storage split.** Qdrant = semantic retrieval only (dense + sparse BM25 vectors, chunk payload: repository, file_path,
class_name/method (`symbol`), language, branch, commit_sha, chunk_type). PostgreSQL = ownership (repositories, repo_access),
indexing status (index_runs, indexed_files with content hash + chunk count), commit versions, user mappings,
document metadata, conversations/messages, agent runs, approvals, long-term memory.

**Chunking.** One chunk per method with class context in the header; module/config/doc chunks otherwise. Python uses
stdlib `ast` (exact). **Java/JS/TS use a brace-aware lexical scanner, not Tree-sitter** (known deviation: robust on
typical Spring code and covered by tests, but can mis-split exotic syntax; swapping in `tree-sitter-java` behind
`backend/rag/parsing.py` is the planned upgrade). XML via defusedxml, YAML via safe_load; nothing is executed.
Excluded: binaries, generated/build output, vendored deps, secret-looking files; size limits apply.

**Incremental indexing.** Resolve branch head → compare with last `done` run → diff changed files → delete stale
chunks for changed/removed files → embed only changed files → record new commit SHA. `stale` = indexed ≠ head; answers
state the indexed SHA and warn when stale (deterministic footer, not model-written).

**Retrieval.** Query classification + rewriting (class names, annotations like `@Scheduled`, config, call sites) →
dense + BM25 + exact-symbol → RRF fusion → cross-encoder rerank → dedup → contextual compression → citations
(repo, path, symbol, lines, snippet, commit, score). Modes `vector|bm25|hybrid|hybrid_rerank` are switchable per request
for comparison (`eval/retrieval_eval.py`). Citations not in the retrieved set are stripped and flagged.

**Embeddings.** Local ONNX via fastembed (BGE-small, CPU, no GPU, ~100 MB) + MiniLM cross-encoder. Tradeoff: lower
recall than large hosted embedders, zero cost and no data leaves the host. `EMBEDDING_PROVIDER=openrouter` is available.
