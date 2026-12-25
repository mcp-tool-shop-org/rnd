"""A small YAML-subset frontmatter reader (stdlib only).

Handles what entries and SKILL.md files actually use: scalars, inline lists,
block lists, one or more levels of nested maps, and | / > block scalars.
Anything fancier raises FrontmatterError rather than guessing.
"""

import re


class FrontmatterError(ValueError):
    pass


KEY_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*:(?:\s+(.*)|\s*)$")


def split(text):
    """Return (meta_text, body). meta_text is None when there is no frontmatter."""
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "".join(lines[1:i]), "".join(lines[i + 1:])
    raise FrontmatterError("frontmatter opened with --- but never closed")


def parse(meta_text):
    lines = [line.rstrip("\r\n") for line in meta_text.splitlines()]
    result, i = _parse_map(lines, 0, 0)
    j = _next_content(lines, i)
    if j < len(lines):
        raise FrontmatterError(f"line {j + 1}: could not parse {lines[j].strip()!r}")
    return result


def read(text):
    """Return (meta_dict, body). meta_dict is {} when there is no frontmatter."""
    meta_text, body = split(text)
    if meta_text is None:
        return {}, body
    return parse(meta_text), body


def _indent(line, line_no=None):
    stripped = line.lstrip(" ")
    if stripped.startswith("\t"):
        prefix = f"line {line_no}: " if line_no is not None else ""
        raise FrontmatterError(f"{prefix}tab indentation is not allowed")
    return len(line) - len(stripped)


def _is_blank(line):
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def _next_content(lines, i):
    while i < len(lines) and _is_blank(lines[i]):
        i += 1
    return i


def _parse_map(lines, i, indent):
    out = {}
    while True:
        i = _next_content(lines, i)
        if i >= len(lines):
            return out, i
        line = lines[i]
        ind = _indent(line, i + 1)
        if ind < indent:
            return out, i
        if ind > indent:
            raise FrontmatterError(f"line {i + 1}: unexpected indent")
        if line.lstrip().startswith("-"):
            return out, i
        m = KEY_RE.match(line)
        if not m:
            raise FrontmatterError(f"line {i + 1}: expected 'key: value', got {line.strip()!r}")
        key, rest = m.group(1), (m.group(2) or "").strip()
        if rest.startswith("#"):
            rest = ""
        header_line = i + 1
        i += 1
        if rest[:1] in ("|", ">"):
            header = rest.split(" #", 1)[0].rstrip() if " #" in rest else rest
            if header not in ("|", "|-", "|+", ">", ">-", ">+"):
                raise FrontmatterError(f"line {header_line}: invalid block scalar indicator {rest!r}")
            out[key], i = _block_scalar(
                lines, i, indent, folded=header.startswith(">"), chomp=header[1:]
            )
        elif rest == "":
            j = _next_content(lines, i)
            if j < len(lines) and lines[j].lstrip().startswith("-") and _indent(lines[j], j + 1) >= indent:
                out[key], i = _parse_list(lines, j, _indent(lines[j], j + 1))
            elif j < len(lines) and _indent(lines[j], j + 1) > indent:
                out[key], i = _parse_map(lines, j, _indent(lines[j], j + 1))
            else:
                out[key] = None
        else:
            # A scalar may wrap onto more-indented continuation lines: plain
            # scalars always, quoted strings and inline lists until they close.
            while i < len(lines) and lines[i].strip() and _indent(lines[i], i + 1) > indent \
                    and _continues(rest):
                rest += " " + lines[i].strip()
                i += 1
            out[key] = _scalar(rest, line_no=header_line)


def _find_closing_quote(text, start=0):
    quote = text[start]
    idx = start + 1
    while idx < len(text):
        ch = text[idx]
        if quote == '"' and ch == "\\":
            idx += 2
            continue
        if ch == quote:
            if quote == "'" and idx + 1 < len(text) and text[idx + 1] == "'":
                idx += 2
                continue
            return idx
        idx += 1
    return -1


def _find_closing_bracket(text, start=0):
    depth = 0
    idx = start
    at_item_start = False
    while idx < len(text):
        ch = text[idx]
        if at_item_start and ch in ("'", '"'):
            end_q = _find_closing_quote(text, idx)
            if end_q == -1:
                return -1
            idx = end_q + 1
            at_item_start = False
            continue
        if ch == "[":
            depth += 1
            at_item_start = True
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return idx
            at_item_start = False
        elif ch == ",":
            at_item_start = True
        elif not ch.isspace():
            at_item_start = False
        idx += 1
    return -1


def _continues(rest):
    first = rest[:1]
    if first in ("'", '"'):
        return _find_closing_quote(rest, 0) == -1
    if first == "[":
        return _find_closing_bracket(rest, 0) == -1
    return True


def _parse_list(lines, i, indent):
    out = []
    while True:
        i = _next_content(lines, i)
        if i >= len(lines):
            return out, i
        line = lines[i]
        if _indent(line, i + 1) != indent or not line.lstrip().startswith("-"):
            return out, i
        after_dash = line.lstrip()[1:]
        content = after_dash.strip()
        if after_dash[:1].isspace() and content.startswith("#"):
            content = ""
        if KEY_RE.match(content):
            # "- key: value" starts a map whose keys align after the dash.
            lines[i] = " " * (indent + 2) + content
            item, i = _parse_map(lines, i, indent + 2)
            out.append(item)
            continue
        out.append(_scalar(content, line_no=i + 1))
        i += 1


def _block_scalar(lines, i, parent_indent, folded, chomp=""):
    collected = []
    block_indent = None
    while i < len(lines):
        line = lines[i]
        if line.strip() == "":
            collected.append("")
            i += 1
            continue
        spaces = len(line) - len(line.lstrip(" "))
        if line[spaces:].startswith("\t") and (block_indent is None or spaces < block_indent):
            raise FrontmatterError(f"line {i + 1}: tab indentation is not allowed")
        if spaces <= parent_indent:
            break
        if block_indent is None:
            block_indent = spaces
        collected.append(line[min(spaces, block_indent):])
        i += 1
    trailing_blanks = 0
    while collected and collected[-1] == "":
        collected.pop()
        trailing_blanks += 1
    if not folded:
        body = "\n".join(collected)
        if chomp == "+":
            return (body + "\n" * (1 + trailing_blanks)) if collected else ("\n" * trailing_blanks), i
        return body, i
    paragraphs, current = [], []
    for part in collected:
        if part == "":
            if current:
                paragraphs.append(" ".join(current))
                current = []
        else:
            current.append(part.strip())
    if current:
        paragraphs.append(" ".join(current))
    body = "\n".join(paragraphs)
    if chomp == "+":
        return (body + "\n" * (1 + trailing_blanks)) if paragraphs else ("\n" * trailing_blanks), i
    return body, i


def _unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        inner = value[1:-1]
        if value[0] == "'":
            return inner.replace("''", "'")
        out = []
        idx = 0
        while idx < len(inner):
            if inner[idx] == "\\" and idx + 1 < len(inner) and inner[idx + 1] in ('"', "\\"):
                out.append(inner[idx + 1])
                idx += 2
            else:
                out.append(inner[idx])
                idx += 1
        return "".join(out)
    return value


def _line_prefix(line_no):
    return f"line {line_no}: " if line_no is not None else ""


def _check_trailing_comment(trailing, line_no=None):
    if trailing.strip() and not (trailing[:1].isspace() and trailing.lstrip().startswith("#")):
        raise FrontmatterError(f"{_line_prefix(line_no)}unexpected trailing tokens: {trailing.strip()!r}")


def _scalar(value, line_no=None):
    value = value.strip()
    if not value:
        return ""
    first = value[0]
    if first in ("'", '"'):
        end = _find_closing_quote(value, 0)
        if end == -1:
            raise FrontmatterError(f"{_line_prefix(line_no)}unclosed quoted scalar: {value!r}")
        _check_trailing_comment(value[end + 1:], line_no=line_no)
        return _unquote(value[:end + 1])
    if first == "[":
        end = _find_closing_bracket(value, 0)
        if end == -1:
            raise FrontmatterError(f"{_line_prefix(line_no)}unclosed inline list: {value!r}")
        _check_trailing_comment(value[end + 1:], line_no=line_no)
        inner = value[1:end].strip()
        if not inner:
            return []
        items = []
        for raw_part in _split_commas(inner, line_no=line_no):
            part = raw_part.strip()
            if part[:1] in ("'", '"'):
                q_end = _find_closing_quote(part, 0)
                _check_trailing_comment(part[q_end + 1:], line_no=line_no)
                items.append(_unquote(part[:q_end + 1]))
            else:
                items.append(part)
        return items
    if " #" in value:
        value = value.split(" #", 1)[0].rstrip()
    return value


def _split_commas(text, line_no=None):
    parts = []
    start = 0
    idx = 0
    at_item_start = True
    while idx < len(text):
        ch = text[idx]
        if at_item_start and ch in ("'", '"'):
            end_q = _find_closing_quote(text, idx)
            if end_q == -1:
                raise FrontmatterError(f"{_line_prefix(line_no)}unclosed quote in inline list: {text!r}")
            idx = end_q + 1
            at_item_start = False
            continue
        if ch == ",":
            part = text[start:idx]
            if part.strip():
                parts.append(part)
            start = idx + 1
            at_item_start = True
        elif not ch.isspace():
            at_item_start = False
        idx += 1
    tail = text[start:]
    if tail.strip():
        parts.append(tail)
    return parts
