from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Symbol:
    name: str  # qualified, e.g. UserService.findById
    kind: str  # class|interface|enum|method|function|heading|table|job|...
    start_line: int
    end_line: int
    signature: str = ""


@dataclass
class Chunk:
    text: str
    path: str
    language: str
    chunk_type: str  # class|method|function|module|doc_section|config|sql_statement|text
    symbol: str
    start_line: int
    end_line: int


@dataclass
class ParsedFile:
    path: str
    language: str
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    chunks: list[Chunk] = field(default_factory=list)
