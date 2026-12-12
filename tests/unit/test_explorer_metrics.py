from __future__ import annotations

from backend.services.explorer_metrics import hotspots, is_test_path, language_breakdown, security_hits


def test_language_breakdown_shares_sum_to_one():
    rows = [{'language': 'python', 'size': 300}, {'language': 'python', 'size': 100}, {'language': '', 'size': 100}]
    out = {r['language']: r for r in language_breakdown(rows)}
    assert out['python']['files'] == 2 and out['python']['bytes'] == 400
    assert out['other']['share'] == 0.2
    assert round(sum(r['share'] for r in out.values()), 4) == 1.0


def test_hotspots_counts_churn_and_owner():
    commits = [
        {'author': 'ann', 'files': [{'path': 'a.py', 'additions': 3, 'deletions': 1}]},
        {'author': 'ann', 'files': [{'path': 'a.py', 'additions': 2, 'deletions': 0}]},
        {'author': 'bob', 'files': [{'path': 'a.py', 'additions': 1, 'deletions': 1}]},
    ]
    top = hotspots(commits)[0]
    assert top == {
        'path': 'a.py',
        'commits': 3,
        'changed_lines': 8,
        'top_author': 'ann',
        'top_author_share': round(2 / 3, 4),
        'authors': 2,
    }


def test_security_and_test_path_classification():
    assert 'environment file (may hold secrets)' in security_hits('config/.env')
    assert security_hits('src/util/strings.py') == []
    assert is_test_path('tests/test_x.py') and is_test_path('web/src/a.test.ts')
    assert not is_test_path('app/service.py')
