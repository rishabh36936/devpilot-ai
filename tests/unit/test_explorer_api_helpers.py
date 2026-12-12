from __future__ import annotations

from backend.api.explorer import _declared_deps


def test_pyproject_dependencies_are_names_only():
    text = '[project]\ndependencies = ["fastapi==0.1", "httpx>=0.2; python_version>\'3\'"]\n'
    assert _declared_deps("pyproject.toml", text) == ["fastapi", "httpx"]


def test_requirements_and_package_json():
    assert _declared_deps("requirements.txt", "# c\nrich[all]>=1\nclick\n") == ["click", "rich"]
    assert _declared_deps("package.json", '{"dependencies": {"react": "^18"}, "devDependencies": {"vite": "5"}}') == [
        "react",
        "vite",
    ]


def test_malformed_manifest_yields_empty_list():
    assert _declared_deps("package.json", "{not json") == []
    assert _declared_deps("pyproject.toml", "[[broken") == []
