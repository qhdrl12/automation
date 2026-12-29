"""Small, read-only source excerpts from the reviewed Git tree. Never import target code."""

import ast
import io
import re
import tokenize
import warnings
from pathlib import PurePosixPath

MAX_BYTES = 18_000
MAX_LINES = 240
MAX_FILES = 10
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def parse(text):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None


def symbol(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def related_modules(tree, path, names, gaps):
    """Only direct, explicitly named imports; never search installed dependencies."""
    parents = PurePosixPath(path).parents
    attributes: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            # Both Client.scale and Client().scale refer to the imported binding.
            receiver = node.value.func if isinstance(node.value, ast.Call) else node.value
            if isinstance(receiver, ast.Name):
                attributes.setdefault(receiver.id, set()).add(node.attr)

    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        matched = [a for a in node.names if (a.asname or a.name) in names]
        if not matched:
            continue
        if node.level > len(parents):
            gaps.add("상대 import 경로 미확인")
            continue
        if node.module is None:
            # In "from . import helper", the imported name itself is the module.
            for alias in matched:
                members = attributes.get(alias.asname or alias.name, set())
                if not members:
                    gaps.add("상대 import 정의 미확인")
                    continue
                sibling = parents[node.level - 1] / (alias.name + ".py")
                yield (str(sibling),), members, members
            continue
        module = node.module.replace(".", "/") + ".py"
        # The call site uses the local alias; the definition has the original name.
        targets: set[str] = set()
        required: set[str] = set()
        for alias in matched:
            targets.add(alias.name)
            members = attributes.get(alias.asname or alias.name, set())
            if members:
                required.update(f"{alias.name}.{member}" for member in members)
            elif alias.asname:
                required.add(alias.name)
        targets.update(required)
        if node.level:
            yield (str(parents[node.level - 1] / module),), targets, required
        else:
            yield (module, "src/" + module), targets, required


def imported_definitions(tree):
    """Follow control flow within a scope, but never enter a function or nested class."""
    pending = [(tree, "")]
    while pending:
        block, prefix = pending.pop()
        for node in ast.iter_child_nodes(block):
            if isinstance(node, FUNCTIONS):
                yield prefix + node.name, node
            elif isinstance(node, ast.ClassDef):
                if not prefix:
                    pending.append((node, node.name + "."))
            elif isinstance(node, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                pending.append((node, prefix))


def referenced_lines(tree, changed):
    """Find an enclosing definition, direct callees and same-file callers."""
    defs = [n for n in ast.walk(tree) if isinstance(n, FUNCTIONS)]
    names, modified, calls = set(), set(), set()
    for node in ast.walk(tree):
        if getattr(node, "lineno", None) in changed:
            if name := symbol(node):
                names.add(name)
        if isinstance(node, ast.ImportFrom):
            # A changed import can redirect a call on an unchanged line.
            for alias in node.names:
                if node.lineno in changed or alias.lineno in changed:
                    names.add(alias.asname or alias.name)
    for fn in defs:
        if any(fn.lineno <= n <= fn.end_lineno for n in changed):
            modified.add(fn.name)
            for node in ast.walk(fn):
                if name := symbol(node):
                    names.add(name)
                if isinstance(node, ast.Call):
                    calls.add(symbol(node.func))
    related = []
    for fn in defs:
        use = next(
            (
                n.lineno
                for n in ast.walk(fn)
                if isinstance(n, ast.Call) and symbol(n.func) in modified
            ),
            None,
        )
        if fn.name in calls or use is not None:
            related.append((fn.lineno, fn.end_lineno, use or fn.lineno))
    return related, names


def nearby_ranges(changed, source, gaps):
    """Keep a short Python statement intact when a context window cuts through it."""
    windows: list[list[int]] = []
    for line in sorted(changed):
        if not windows or line - 18 > windows[-1][1]:
            windows.append([line - 18, line + 18])
        else:
            windows[-1][1] = line + 18
    if source is None:
        return windows
    # Logical lines include grouping parentheses and the colon after a condition.
    start = None
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
                continue
            if start is None:
                start = token.start[0]
            if token.type != tokenize.NEWLINE:
                continue
            end = token.start[0]
            if start < end:
                for window in windows:
                    left, right = window
                    if start < left <= end or start <= right < end:
                        if end - start >= 48:
                            gaps.add("긴 구문 일부 발췌")
                        else:
                            window[:] = [min(left, start), max(right, end)]
            start = None
    except (SyntaxError, tokenize.TokenError):
        gaps.add("구문 경계 미확인")
    return windows


def collect(files, read_source, *, complete_statements=True):
    snippets: list[dict] = []
    gaps: set[str] = set()
    budget, room = MAX_BYTES, MAX_LINES
    loaded: dict[str, str | bool | None] = {}
    seen: dict[str, set[int]] = {}
    module_requests: dict[tuple[str, ...], set[str]] = {}
    required_members: dict[tuple[str, ...], set[str]] = {}

    def read(path):
        if path not in loaded:
            if len(loaded) >= MAX_FILES:
                gaps.add("파일 수 한도")
                return None
            loaded[path] = read_source(path)
            if loaded[path] is False:
                gaps.add("참고 파일 안전 검사 또는 형식 제한")
        return loaded[path] or None

    def add(path, lines, start, end, reason, focus=None):
        nonlocal budget, room
        if focus is not None and end - start >= 48:
            gaps.add("긴 정의 일부 발췌")
            start = max(start, min(end - 47, focus - 18))
            end = start + 47
        used = seen.setdefault(path, set())
        packet = []
        for number in range(max(1, start), min(end, len(lines)) + 1):
            if number in used:
                continue
            line = f"{number} {lines[number - 1]}"
            length = len(line.encode("utf-8")) + 1
            if length > budget or room <= 0:
                gaps.add("참고 줄 또는 용량 한도")
                break
            used.add(number)
            room -= 1
            budget -= length
            packet.append(line)
        if packet:
            snippets.append(dict(id=len(snippets) + 1, path=path, kind=reason, lines=packet))

    for file in files:
        seen[file["path"]] = {
            int(m[1]) for line in file["lines"] if (m := re.match(r"^[ +](\d+) ", line))
        }
    nearby = []
    for file in files:
        path = file["path"]
        if not path.endswith(
            (".py", ".js", ".jsx", ".ts", ".tsx", ".rs", ".go", ".java", ".kt", ".rb", ".sh")
        ):
            continue
        changed = {int(x[1:]) for x in file["targets"] if x.startswith("R")}
        if not changed:
            if file["targets"]:
                gaps.add("삭제한 줄의 호출 문맥은 수동 확인")
            continue
        text = read(path)
        if not text:
            continue
        lines = text.removesuffix("\n").split("\n")
        tree = None
        if path.endswith(".py"):
            tree = parse(text)
            if tree is None:
                gaps.add("구문 분석 불가")
            else:
                spans, names = referenced_lines(tree, changed)
                for a, b, focus in spans:
                    add(path, lines, a, b, "호출 관계 후보", focus)
                for paths, targets, required in related_modules(tree, path, names, gaps):
                    module_requests.setdefault(paths, set()).update(targets)
                    if required:
                        required_members.setdefault(paths, set()).update(required)
        source = text if complete_statements and tree is not None else None
        for start, end in nearby_ranges(changed, source, gaps):
            nearby.append((path, lines, start, end))
    for paths, names in module_requests.items():
        if not room or not budget:
            gaps.add("참고 줄 또는 용량 한도")
            break
        required = required_members.get(paths, set())
        missing = required.copy()
        for path in paths:
            text = read(path)
            if not text:
                continue
            tree = parse(text)
            if tree is None:
                gaps.add("참고 파일 구문 분석 불가")
                continue
            lines = text.split("\n")
            for name, fn in imported_definitions(tree):
                if name not in names:
                    continue
                missing.discard(name)
                add(path, lines, fn.lineno, fn.end_lineno, "가져온 모듈의 정의 후보", fn.lineno)
        if missing:
            gaps.add("가져온 모듈 또는 정의 미확인")
    for path, lines, start, end in nearby:
        add(path, lines, start, end, "변경 주변")
    return {"snippets": snippets, "gaps": sorted(gaps)}
