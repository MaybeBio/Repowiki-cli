"""Shared result types for wiki backends."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Reference:
    file_path: str
    range_start: int | None = None
    range_end: int | None = None


@dataclass
class SourceFile:
    repo: str
    path: str
    content: str


@dataclass
class ToolCall:
    """A tool invocation performed by an agentic backend (e.g. Devin ``omni``)."""

    tool_name: str
    tool_input: dict | None = None
    scanned_files: list[str] = field(default_factory=list)


@dataclass
class Answer:
    body: str
    summary: str | None = None
    reasoning: str | None = None
    references: list[Reference] = field(default_factory=list)
    sources: list[SourceFile] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    stats: dict[str, float] = field(default_factory=dict)
    query_id: str | None = None
