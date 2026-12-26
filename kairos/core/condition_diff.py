"""Condition lexing for diffs: comments and operators depend on the language."""
from __future__ import annotations

import io
import re
import tokenize


def condition_code(source: str, suffix: str) -> list[str]:
    """Mask data while preserving rows and columns, including in diff fragments."""
    lines = source.split('\n')
    if suffix in ('py', 'pyi'):
        # A hunk may start with the end of a docstring opened outside the diff.
        for i, line in enumerate(lines):
            for quote in ('"""', "'''"):
                prefix, found, tail = line.partition(quote)
                if (found and not tail.strip() and prefix.strip()
                        and not re.search(r'[=(:]|\b(?:return|yield)\s*$', prefix)):
                    lines[i] = ' ' * len(line)
        text = '\n'.join(lines)
        spans = []
        try:
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                if token.type in (tokenize.STRING, tokenize.COMMENT):
                    spans.append((token.start, token.end))
        except tokenize.TokenError as error:
            if 'multi-line string' in error.args[0]:
                spans.append((error.args[1], (len(lines), len(lines[-1]))))
        except (IndentationError, SyntaxError):
            pass  # The fragment may omit the block header.
        for (start, col), (end, endcol) in spans:
            for row in range(start - 1, min(end, len(lines))):
                left = col if row == start - 1 else 0
                right = endcol if row == end - 1 else len(lines[row])
                lines[row] = lines[row][:left] + ' ' * (right - left) + lines[row][right:]
        return lines
    # In C-like languages // starts a comment; # in JavaScript private fields is code.
    pattern = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|/\*[\s\S]*?(?:\*/|\Z)|//[^\n]*'
    if suffix in ('rb', 'sh', 'php'):
        pattern += r'|\#[^\n]*'
    return re.sub(pattern, lambda m: re.sub(r'[^\n]', ' ', m[0]), source).split('\n')


def has_condition(code: str, suffix: str) -> bool:
    """Require syntactic structure rather than a word that could be prose or an import."""
    if re.match(r'^\s*(?:from|import)\b', code):
        return False
    # Remove angle syntax that denotes types, arrows, shifts or shell redirections.
    if suffix not in ('py', 'pyi'):
        if re.match(r'^\s*#\s*include\b', code):
            return False
        code = re.sub(r'\b[\w.]+(?:::\w+)*<(?![^>]*&&)[A-Za-z_][\w\s.,:?<>\[\]*&|]*>(?!\w)', '', code)
    code = re.sub(r'->|=>|<<|>>' + (r'|<-(?=[A-Za-z_])' if suffix == 'go' else ''), '  ', code)
    if suffix == 'sh' and not re.search(r'\[.+\]|\btest\s', code):
        code = re.sub(r'[<>]', ' ', code)
    if suffix in ('py', 'pyi'):
        if re.search(r'\bif\b.+\belse\b', code):
            return True
        if re.match(r'^\s*(?:async\s+)?for\b', code):
            return bool(re.search(r'\bif\b', code))
        if re.match(r'^\s*(?:if|elif|while|match|case)\b', code):
            return bool(':' in code or re.search(r'\bif\b.+\belse\b', code))
        return bool(re.search(r'\b(?:and|or|in|is)\b|==|!=|<=|>=|[<>]|\bfilter\s*\(', code))
    return bool(re.search(r'(?<![.\w])(?:if|elif|while|unless|when|case|switch|match|where)\b'
                          r'|\bfilter\s*\(|\b(?:and|or)\b|&&|\|\||==|!=|<=|>=|[<>]|\?[^:]*:', code))
