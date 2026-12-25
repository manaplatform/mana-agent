"""Bounded dependency navigation over revision-stamped structural observations."""

from __future__ import annotations

from collections import defaultdict, deque
from itertools import chain
import posixpath
from pathlib import PurePosixPath
import re
from mana_agent.compat import tomllib

_JS = {"javascript", "typescript", "jsx", "tsx"}
_JS_SUFFIXES = (".js", ".ts", ".jsx", ".tsx", ".mjs", ".mts", ".cjs", ".cts")
_LINK = re.compile(r"\]\(([^\s)#]+)(?:#[^)]*)?\)")
_NODE_LIMIT = 128
_EDGE_LIMIT = 256


def _module_name(path):
    name = path.removesuffix(".pyi").removesuffix(".py").removesuffix("/__init__")
    return name.replace("/", ".")


def _targets(source, edge, documents, modules, declarations, bindings):
    name, kind, path = edge["callee"], edge["kind"], source.path
    base = posixpath.dirname(path)
    if kind in {"dynamic_import", "export"} and not edge.get("reexport"):
        return []
    if kind == "import" and source.language == "python":
        module = edge.get("module", "")
        if module.startswith("."):
            package = path.split("/")[:-1]
            up = len(module) - len(module.lstrip("."))
            if up > len(package):
                return []
            module = ".".join((*package[:len(package) + 1 - up], *module.lstrip(".").split("."))).strip(".")
        imported = edge.get("imported_name")
        child = ".".join((module, imported)) if module and imported else ""
        if child in modules:
            return [(target, "") for target in modules[child]]
        if imported and imported != "*":
            matches = [(target, symbol) for target in modules.get(module, ())
                       for symbol in declarations[target].get(imported, ())]
            if matches:
                return matches
        return [(target, "") for target in modules.get(module, ())]
    if kind == "import" or edge.get("reexport") or kind == "documents":
        literal = name.strip("\"'")
        if edge.get("reexport") or source.language in _JS:
            if not literal.startswith(("./", "../")):
                return []
        elif kind != "documents" and (source.language not in {"c", "cpp"} or not name.startswith('"')):
            return []
        target = posixpath.normpath(posixpath.join(base, literal))
        if target in documents:
            return [(target, "")]
        if source.language in _JS and not PurePosixPath(target).suffix:
            return [(file, "") for suffix in _JS_SUFFIXES
                    for file in (target + suffix, target + "/index" + suffix) if file in documents]
        return []
    if kind == "entry_point":
        module, _, symbol = name.partition(":")
        return [(file, qualified) for file in modules.get(module, ())
                for qualified in declarations[file].get(symbol, ())]
    if kind not in {"call", "inherits", "implements", "reference"}:
        return []
    first, _, remainder = name.partition(".")
    if first in bindings:
        locations = bindings[first]
        if remainder:
            return [(file, symbol) for file, prefix in locations
                    for symbol in declarations[file].get(".".join(filter(None, (prefix, remainder))), ())]
        return [(file, symbol) for file, symbol in locations if symbol]
    # A bare syntactic name is insufficient to resolve runtime dispatch across
    # files. Even within one file, report a declaration candidate only.
    return [(path, symbol) for symbol in declarations[path].get(name, ())]


def _extra_edges(source, check):
    if source.path.endswith(".md"):
        for number, line in enumerate(source.data.decode("utf-8", errors="replace").splitlines(), 1):
            if number % 32 == 1:
                check()
            for match in _LINK.finditer(line):
                if "://" not in match[1] and not match[1].startswith(("/", "#")):
                    yield {**source.location(number, number, column=match.start(1) + 1),
                           "caller": "", "callee": match[1][:240], "kind": "documents"}
    if PurePosixPath(source.path).name == "pyproject.toml":
        try:
            text = source.data.decode("utf-8")
            scripts = tomllib.loads(text).get("project", {}).get("scripts", {})
        except (UnicodeError, ValueError, RecursionError):
            return
        if not isinstance(scripts, dict):
            return
        in_section = False
        for number, line in enumerate(text.splitlines(), 1):
            if number % 32 == 1:
                check()
            if line.lstrip().startswith("["):
                in_section = line.split("#", 1)[0].strip() == "[project.scripts]"
            if in_section:
                key = line.partition("=")[0].strip().strip("\"'")
                value = scripts.get(key)
                if isinstance(value, str) and ":" in value:
                    yield {**source.location(number, number), "caller": key[:240],
                           "callee": value[:240], "kind": "entry_point"}


def dependency_neighbors(documents, seed_path, seed_symbol, direction, depth, check):
    modules, declarations = defaultdict(list), defaultdict(lambda: defaultdict(list))
    for path, document in documents.items():
        check()
        if document.language == "python":
            modules[_module_name(path)].append(path)
            if path.startswith("src/"):
                modules[_module_name(path.removeprefix("src/"))].append(path)
        for index, row in enumerate(document.symbols):
            if index % 64 == 0:
                check()
            for name in {row["name"], row["qualified_name"]}:
                declarations[path][name].append(row["qualified_name"])

    forward, reverse = defaultdict(list), defaultdict(list)
    unresolved = []
    total = 0
    truncated = False
    for path, document in documents.items():
        bindings = defaultdict(list)
        for index, edge in enumerate(document.edges):
            if index % 64 == 0:
                check()
            if edge.get("binding") and edge["caller"] == "<module>":
                bindings[edge["binding"]].extend(_targets(document, edge, documents, modules, declarations, {}))
        calls = {(edge["line"], edge["column"], edge["callee"]) for edge in document.edges if edge["kind"] == "call"}
        # References with explicit import bindings have independently anchored
        # source sites. The symbol channel carries remaining syntax candidates.
        references = ({**row, "caller": "", "callee": row["name"], "kind": "reference"}
                      for row in document.references if row["name"] in bindings and
                      (row["line"], row["column"], row["name"]) not in calls)
        for edge in chain(document.edges, references, _extra_edges(document, check)):
            check()
            if total >= 4096:
                truncated = True
                break
            total += 1
            targets = list(dict.fromkeys(_targets(document, edge, documents, modules, declarations, bindings)))
            target, symbol = targets[0] if len(targets) == 1 else ("", "")
            resolution = "ambiguous" if len(targets) > 1 else "unresolved"
            if target:
                resolution = ("static_path" if edge["kind"] in {"import", "export", "documents", "entry_point"}
                              else "syntactic")
            row = {**edge, "resolution": resolution, "target": target, "target_symbol": symbol}
            if target:
                other = documents[target]
                declaration = next((item for item in other.symbols if item["qualified_name"] == symbol), None) if symbol else None
                row["target_evidence"] = (declaration["source_evidence"] if declaration
                                          else other.location(1, 1)["source_evidence"] if other.data
                                          else {"path": target, "sha256": other.digest, "source_kind": "file"})
                if target != path or seed_symbol:
                    reverse[target].append(row)
            elif seed_symbol and edge["callee"] == seed_symbol:
                unresolved.append(row)
            forward[path].append(row)
        if truncated:
            break

    queue = deque()
    for path in documents:
        if (path == seed_path or seed_path and path.startswith(seed_path + "/")
                or not seed_path and seed_symbol in declarations[path]):
            queue.append((path, 0))
    seen_nodes, seen_edges, output = set(), set(), []
    while queue:
        check()
        if len(seen_nodes) >= _NODE_LIMIT or len(output) >= _EDGE_LIMIT:
            truncated = True
            break
        path, distance = queue.popleft()
        if path in seen_nodes or distance >= depth:
            continue
        seen_nodes.add(path)
        adjacent = []
        if direction in {"forward", "both"}:
            adjacent.extend((row, row["target"]) for row in forward[path])
        if direction in {"reverse", "both"}:
            adjacent.extend((row, row["file"]) for row in reverse[path])
        for row, neighbor in adjacent:
            check()
            if len(output) >= _EDGE_LIMIT:
                truncated = True
                break
            if distance == 0 and seed_symbol and seed_symbol not in {
                row["caller"], row["callee"], row["target_symbol"],
            }:
                continue
            identity = (row["file"], row["line"], row["column"], row["kind"], row["callee"])
            if identity in seen_edges:
                continue
            seen_edges.add(identity)
            output.append((distance, row))
            if neighbor and neighbor not in seen_nodes and distance + 1 < depth:
                queue.append((neighbor, distance + 1))
    if seed_symbol and direction in {"both", "reverse"}:
        for row in unresolved:
            identity = (row["file"], row["line"], row["column"], row["kind"], row["callee"])
            if identity not in seen_edges and len(output) < _EDGE_LIMIT:
                output.append((depth, row))
                seen_edges.add(identity)
    return output, truncated or not seen_nodes
