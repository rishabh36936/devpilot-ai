"""Decide which repo files are worth indexing. Excludes binaries, generated/build output, dependencies, secrets."""

from __future__ import annotations

import posixpath

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    "target",
    "build",
    "dist",
    "out",
    "bin",
    "obj",
    ".gradle",
    ".idea",
    ".vscode",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "vendor",
    "bower_components",
    "coverage",
    ".next",
    ".nuxt",
    ".cache",
    ".terraform",
    "site-packages",
    "generated",
    "gen",
    "__generated__",
    ".mvn",
    "htmlcov",
    ".dart_tool",
    "Pods",
}
BINARY_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".ico",
    ".svg",
    ".webp",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".tgz",
    ".7z",
    ".rar",
    ".jar",
    ".war",
    ".ear",
    ".class",
    ".so",
    ".dll",
    ".dylib",
    ".exe",
    ".bin",
    ".o",
    ".a",
    ".pyc",
    ".pyo",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".otf",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".wav",
    ".ogg",
    ".psd",
    ".sqlite",
    ".db",
    ".parquet",
    ".onnx",
    ".pt",
    ".pkl",
    ".npy",
    ".lock",
    ".map",
    ".DS_Store",
}
SECRET_FILES = {
    ".env",
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_dsa",
    "id_ed25519",
    "credentials",
    "credentials.json",
    "secrets.json",
    "secrets.yml",
    "secrets.yaml",
    "service-account.json",
    ".netrc",
    ".htpasswd",
    "terraform.tfstate",
}
SECRET_EXT = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".tfstate"}
GENERATED_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "composer.lock",
    "Gemfile.lock",
    "go.sum",
    "gradle.lockfile",
    "uv.lock",
    "Cargo.lock",
}

LANG_BY_EXT = {
    ".py": "python",
    ".java": "java",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".xml": "xml",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".json": "json",
    ".sql": "sql",
    ".md": "markdown",
    ".markdown": "markdown",
    ".rst": "text",
    ".txt": "text",
    ".gradle": "gradle",
    ".properties": "properties",
    ".toml": "toml",
    ".sh": "shell",
    ".kt": "kotlin",
    ".go": "go",
    ".html": "html",
    ".css": "css",
    ".cfg": "ini",
    ".ini": "ini",
    ".dockerfile": "dockerfile",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".rs": "rust",
    ".php": "php",
    ".swift": "swift",
    ".scala": "scala",
    ".groovy": "groovy",
    ".dart": "dart",
    ".lua": "lua",
    ".ex": "elixir",
    ".exs": "elixir",
    ".r": "r",
    ".pl": "perl",
    ".vue": "vue",
    ".svelte": "svelte",
    ".proto": "protobuf",
    ".graphql": "graphql",
    ".tf": "terraform",
    ".hcl": "terraform",
    ".bat": "shell",
    ".ps1": "shell",
    ".csv": "text",
}
# Extensionless build/config files that are worth indexing as source.
LANG_BY_NAME = {"Makefile": "make", "Rakefile": "ruby", "Gemfile": "ruby", "Jenkinsfile": "groovy"}


def is_secret_path(path: str) -> bool:
    base = posixpath.basename(path)
    ext = posixpath.splitext(base)[1].lower()
    return base in SECRET_FILES or ext in SECRET_EXT or (base.startswith(".env") and base != ".env.example")


def detect_language(path: str) -> str:
    base = posixpath.basename(path)
    if base == "Dockerfile":
        return "dockerfile"
    if base in LANG_BY_NAME:
        return LANG_BY_NAME[base]
    return LANG_BY_EXT.get(posixpath.splitext(base)[1].lower(), "")


def should_index(path: str, size: int, max_bytes: int) -> tuple[bool, str]:
    parts = path.split("/")
    base = parts[-1]
    if any(p in EXCLUDED_DIRS for p in parts[:-1]):
        return False, "excluded directory"
    if is_secret_path(path):
        return False, "secret file"
    if base in GENERATED_NAMES or base.endswith(
        (".min.js", ".min.css", ".bundle.js", ".pb.go", "_pb2.py", ".generated.ts")
    ):
        return False, "generated"
    if posixpath.splitext(base)[1].lower() in BINARY_EXT:
        return False, "binary"
    if not detect_language(path):
        return False, "unsupported type"
    if size > max_bytes:
        return False, "too large"
    if size == 0:
        return False, "empty"
    return True, ""
