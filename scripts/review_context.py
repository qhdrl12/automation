"""Small, read-only source excerpts from the reviewed Git tree. Never import target code."""

import ast
import re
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


def related_modules(tree, path, names):
    """Only direct, explicitly named imports; never search installed dependencies."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if not any((a.asname or a.name) in names for a in node.names):
            continue
        module = (node.module or "").replace(".", "/")
        if not module:
            continue
        if node.level:
            parents = PurePosixPath(path).parents
            if node.level <= len(parents):
                yield str(parents[node.level - 1] / (module + ".py"))
        else:
            yield module + ".py"
            yield "src/" + module + ".py"


def referenced_lines(tree, changed):
    """Find an enclosing definition, direct callees and same-file callers."""
    defs = [n for n in ast.walk(tree) if isinstance(n, FUNCTIONS)]
    names, modified, calls = set(), set(), set()
    for node in ast.walk(tree):
        if getattr(node, "lineno", None) in changed:
            if name := symbol(node):
                names.add(name)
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


def collect(files, read_source):
    snippets, gaps = [], set()
    budget, room = MAX_BYTES, MAX_LINES
    loaded = {}
    seen = {}
    module_requests = {}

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
        if path.endswith(".py"):
            tree = parse(text)
            if tree is None:
                gaps.add("구문 분석 불가")
            else:
                spans, names = referenced_lines(tree, changed)
                for a, b, focus in spans:
                    add(path, lines, a, b, "호출 관계 후보", focus)
                for module in related_modules(tree, path, names):
                    module_requests.setdefault(module, set()).update(names)
        for line in sorted(changed):
            if not nearby or nearby[-1][0] != path or line - 18 > nearby[-1][-1]:
                nearby.append([path, lines, line - 18, line + 18])
            else:
                nearby[-1][-1] = line + 18
    for path, names in module_requests.items():
        if not room or not budget:
            gaps.add("참고 줄 또는 용량 한도")
            break
        text = read(path)
        if not text:
            continue
        tree = parse(text)
        if tree is None:
            gaps.add("참고 파일 구문 분석 불가")
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, FUNCTIONS) and fn.name in names:
                add(
                    path,
                    text.split("\n"),
                    fn.lineno,
                    fn.end_lineno,
                    "가져온 모듈의 정의 후보",
                    fn.lineno,
                )
    for path, lines, start, end in nearby:
        add(path, lines, start, end, "변경 주변")
    return {"snippets": snippets, "gaps": sorted(gaps)}
