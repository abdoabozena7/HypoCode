from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    quoted: bool = False


_OPS = ("==", "!=", ">=", "<=", ">", "<")


def tokenize(expr: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    n = len(expr)
    while i < n:
        if expr[i].isspace():
            i += 1
            continue
        matched_op = next((op for op in _OPS if expr.startswith(op, i)), None)
        if matched_op is not None:
            tokens.append(Token("OP", matched_op, quoted=False))
            i += len(matched_op)
            continue
        if expr[i] in ('"', "'"):
            quote_char = expr[i]
            i += 1
            buf: list[str] = []
            while i < n and expr[i] != quote_char:
                buf.append(expr[i])
                i += 1
            if i >= n:
                raise ValueError("Unterminated string literal in query")
            i += 1
            tokens.append(Token("WORD", "".join(buf), quoted=True))
            continue
        start = i
        while i < n and not expr[i].isspace() and not any(expr.startswith(op, i) for op in _OPS):
            i += 1
        word = expr[start:i]
        if word.upper() == "AND":
            tokens.append(Token("AND", "AND", quoted=False))
        else:
            tokens.append(Token("WORD", word, quoted=False))
    return tokens
