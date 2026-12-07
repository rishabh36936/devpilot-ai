"""Index a real GitHub repo into the local dev stores (used for RAG quality tests & evals).

Usage: GITHUB_TOKEN=... python scripts/index_repo.py owner/name [branch]
State lives in ./.devpilot_dev (sqlite + local qdrant); never commit it.
"""

import asyncio
import os
import sys
from pathlib import Path

STATE = Path(os.environ.get("DEVPILOT_DEV_STATE", ".devpilot_dev")).resolve()
STATE.mkdir(exist_ok=True)
os.environ.setdefault("DEVPILOT_ENV", "development")
os.environ.setdefault("AUTH_MODE", "dev")
os.environ.setdefault("DEV_AUTH_SECRET", "dev-only-secret-0123456789-abcdefghijkl")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{STATE}/dev.db")
os.environ.setdefault("QDRANT_LOCAL_PATH", str(STATE / "qdrant"))


async def main(full_name: str, branch: str | None) -> None:
    from sqlalchemy import select

    from backend.core.config import get_settings
    from backend.database.session import create_all, session_scope
    from backend.models.tables import IndexRun, Repository, User
    from backend.services.container import Container
    from backend.services.indexing import run_index

    await create_all()
    c = Container(get_settings())
    meta = await c.github.get_repository(full_name)
    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.email == "indexer@local"))).scalar_one_or_none()
        if not user:
            user = User(issuer="local", subject="indexer", email="indexer@local", role="ADMIN")
            db.add(user)
            await db.flush()
        repo = (await db.execute(select(Repository).where(Repository.full_name == full_name))).scalar_one_or_none()
        if not repo:
            repo = Repository(
                full_name=meta["full_name"],
                default_branch=meta["default_branch"],
                description=meta["description"],
                language=meta["language"],
                private=meta["private"],
                html_url=meta["html_url"],
                connected_by=user.id,
            )
            db.add(repo)
            await db.flush()
        br = branch or repo.default_branch
        run = IndexRun(repo_id=repo.id, branch=br, mode="incremental", started_by=user.id)
        db.add(run)
        await db.flush()
        run_id = run.id
    r = await run_index(c, run_id)
    print(
        f"indexed {full_name}@{r.branch} commit={r.commit_sha[:8]} files={r.files_indexed} chunks={r.chunks_added} note={r.error!r}"
    )
    await c.github.aclose()
    await c.store.aclose()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
