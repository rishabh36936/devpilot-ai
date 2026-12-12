'''Pure metrics for the repository explorer, derived from indexed paths, symbols, manifests and commit details.

No network and no LLM here, so every function is unit-testable. Anything that cannot be derived is returned as None
with a reason, never as a guessed value.
'''

from __future__ import annotations

from collections import Counter
from typing import Any

SECURITY_RULES: list[tuple[str, str]] = [
    ('.env', 'environment file (may hold secrets)'),
    ('.github/workflows/', 'CI workflow (runs with repository secrets)'),
    ('dockerfile', 'container build definition'),
    ('docker-compose', 'container orchestration definition'),
    ('migration', 'database schema or migration'),
    ('.sql', 'database schema or query file'),
    ('auth', 'authentication code'),
    ('login', 'authentication code'),
    ('session', 'session handling'),
    ('oauth', 'OAuth or OIDC flow'),
    ('oidc', 'OAuth or OIDC flow'),
    ('jwt', 'token signing or verification'),
    ('token', 'token handling'),
    ('password', 'password handling'),
    ('crypt', 'cryptography'),
    ('secret', 'secret handling'),
    ('permission', 'authorization logic'),
    ('rbac', 'authorization logic'),
    ('policy', 'authorization policy'),
]
ENTRY_NAMES = {
    'main.py', 'app.py', '__main__.py', 'manage.py', 'wsgi.py', 'asgi.py', 'server.py', 'cli.py', 'index.ts', 'index.js',
    'server.ts', 'server.js', 'main.ts', 'main.tsx', 'app.tsx', 'Main.java', 'Application.java',
}  # fmt: skip
TEST_MARKERS = ('/test/', '/tests/', '/__tests__/', '/spec/', '.test.', '.spec.', '_test.')


def is_test_path(path: str) -> bool:
    low = '/' + path.lower()
    base = low.rsplit('/', 1)[-1]
    return any(m in low for m in TEST_MARKERS) or base.startswith('test_')


def security_hits(path: str) -> list[str]:
    '''Reasons a path looks security-sensitive. Empty list when nothing matches.'''
    low = path.lower()
    out: list[str] = []
    for needle, reason in SECURITY_RULES:
        if needle in low and reason not in out:
            out.append(reason)
    return out


def language_breakdown(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    '''Files and bytes per language from indexed rows (each row has language and size).'''
    files: Counter[str] = Counter()
    size: Counter[str] = Counter()
    for r in rows:
        lang = r.get('language') or 'other'
        files[lang] += 1
        size[lang] += int(r.get('size') or 0)
    total = sum(size.values()) or 1
    return [
        {'language': k, 'files': files[k], 'bytes': size[k], 'share': round(size[k] / total, 4)}
        for k, _ in files.most_common()
    ]


def hotspots(commits: list[dict[str, Any]], top: int = 15) -> list[dict[str, Any]]:
    '''Churn and ownership from per-commit file lists: each item is {sha, author, files: [{path, additions, deletions}]}.

    Only the commits passed in are counted, so callers must say how many commits were sampled.'''
    churn: Counter[str] = Counter()
    lines: Counter[str] = Counter()
    owners: dict[str, Counter[str]] = {}
    for c in commits:
        author = c.get('author') or 'unknown'
        for f in c.get('files') or []:
            p = f['path']
            churn[p] += 1
            lines[p] += int(f.get('additions') or 0) + int(f.get('deletions') or 0)
            owners.setdefault(p, Counter())[author] += 1
    out: list[dict[str, Any]] = []
    for p, n in churn.most_common(top):
        own = owners[p]
        top_owner, top_n = own.most_common(1)[0]
        out.append(
            {
                'path': p,
                'commits': n,
                'changed_lines': lines[p],
                'top_author': top_owner,
                'top_author_share': round(top_n / n, 4),
                'authors': len(own),
            }
        )
    return out
