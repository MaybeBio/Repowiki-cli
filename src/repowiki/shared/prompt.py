"""Bounded conversation-history prompting for stateless backends."""

from __future__ import annotations

DEFAULT_HISTORY_TURNS = 4
DEFAULT_HISTORY_CHARS = 8000

_HISTORY_HEADER = "[Conversation history]"
_SEPARATOR = "\n\n---\n\n"
_TRUNCATED = "\n…[truncated]"


def build_history_prompt(
    question: str,
    history: list[tuple[str, str]],
    *,
    max_turns: int = DEFAULT_HISTORY_TURNS,
    max_chars: int = DEFAULT_HISTORY_CHARS,
) -> str:
    """Prefix ``question`` with recent turns within the turn/char budget.

    Used by stateless backends (DeepWiki MCP backend, CodeWiki) whose REPL has
    no server-side thread; the server-side threaded backends (DeepWiki reverse,
    Zread) carry their own conversation state instead.
    """
    if not history or max_turns <= 0 or max_chars <= 0:
        return question

    blocks: list[str] = []
    used = len(_HISTORY_HEADER) + len(_SEPARATOR)
    for prev_q, prev_a in reversed(history[-max_turns:]):
        block = (
            f"[Previous question]\n{prev_q.strip()}\n\n"
            f"[Previous answer]\n{prev_a.strip()}"
        )
        budget = max_chars - used
        if budget <= 0:
            break
        if len(block) > budget:
            if blocks:
                break
            block = block[: max(0, budget - len(_TRUNCATED))] + _TRUNCATED
        blocks.append(block)
        used += len(block) + len(_SEPARATOR)
    if not blocks:
        return question
    blocks.reverse()
    return (
        f"{_HISTORY_HEADER}\n\n{_SEPARATOR.join(blocks)}"
        f"\n\n[Question]\n{question}"
    )
