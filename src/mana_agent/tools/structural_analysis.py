"""Bounded, source-versioned structural observations for selected repository files."""
from __future__ import annotations

import ast
import importlib
import os
import re
import stat
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from mana_agent.repository_evidence.models import relative_source
from mana_agent.repository_evidence.observations import SourceSnapshot

MAX_SOURCE_BYTES = 2_000_000
MAX_FILES = 128
_MAX_NODES = 100_000

# The Python adapter works without native packages. Other grammars load by file type.
_LANGUAGES = {
    ".py": "python", ".pyi": "python", ".js": "javascript", ".mjs": "javascript",
    ".cjs": "javascript", ".jsx": "jsx", ".ts": "typescript", ".mts": "typescript",
    ".cts": "typescript", ".tsx": "tsx", ".go": "go", ".rs": "rust", ".java": "java",
    ".php": "php", ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp",
    ".hh": "cpp", ".hpp": "cpp", ".hxx": "cpp",
}
_GRAMMARS = {
    "javascript": ("javascript", "language"), "jsx": ("javascript", "language"),
    "typescript": ("typescript", "language_typescript"), "tsx": ("typescript", "language_tsx"),
    "go": ("go", "language"), "rust": ("rust", "language"), "java": ("java", "language"),
    "php": ("php", "language_php"), "c": ("c", "language"), "cpp": ("cpp", "language"),
}
_KINDS = {
    "class": "class", "class_declaration": "class", "abstract_class_declaration": "class",
    "class_definition": "class", "class_specifier": "class", "object_creation_expression": "call",
    "function_declaration": "function", "generator_function_declaration": "function",
    "function_definition": "function", "function_item": "function",
    "function_signature_item": "function", "function_signature": "function",
    "local_function_statement": "function", "method_declaration": "method",
    "method_definition": "method", "method_signature": "method", "constructor_declaration": "method", "method_elem": "method",
    "property_signature": "property",
    "interface_declaration": "interface", "interface_type": "interface", "trait_item": "interface",
    "type_alias_declaration": "type", "type_item": "type", "type_definition": "type",
    "type_spec": "type", "type_alias": "type", "associated_type": "type",
    "struct_item": "struct", "struct_specifier": "struct", "struct_type": "struct", "record_declaration": "struct",
    "union_item": "struct", "union_specifier": "struct", "enum_item": "enum",
    "enum_declaration": "enum", "enum_specifier": "enum", "const_item": "constant",
    "const_spec": "constant", "const_element": "constant", "enum_variant": "constant",
    "enum_constant": "constant", "enumerator": "constant", "preproc_def": "constant",
    "preproc_function_def": "constant", "namespace_definition": "namespace",
    "namespace_definition_statement": "namespace", "mod_item": "namespace",
    "impl_item": "implementation",
}
_IMPORTS = {
    "import_statement", "import_declaration", "import_spec", "use_declaration",
    "namespace_use_declaration", "preproc_include", "using_declaration",
}
_CALLS = {"call_expression", "method_invocation", "function_call_expression", "member_call_expression",
          "scoped_call_expression", "macro_invocation", "new_expression", "object_creation_expression"}
_IDENTIFIERS = {"identifier", "type_identifier", "field_identifier", "property_identifier", "name",
                "namespace_identifier", "constant", "variable_name"}
_CONTAINERS = {"class", "struct", "interface", "implementation"}
_RELATION_FIELDS = {"superclass": "inherits", "interfaces": "implements", "trait": "implements"}
_RELATION_NODES = {
    "class_heritage": "inherits", "base_class_clause": "inherits", "base_clause": "inherits",
    "extends_type_clause": "inherits", "extends_interfaces": "inherits", "super_interfaces": "implements",
    "class_interface_clause": "implements", "extends_clause": "inherits", "implements_clause": "implements",
}


def language_for(path: str) -> str:
    return _LANGUAGES.get(Path(path).suffix.lower(), "")


def checked_source(root: Path, path: str) -> Path:
    relative_source(path)
    target = root / path
    if target.resolve() != target or not target.is_file():
        raise ValueError("Select an existing regular file without symlinks in the assigned checkout")
    return target


def source_bytes(target: Path) -> bytes:
    with target.open("rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES or b"\0" in data:
        raise ValueError("Source is binary or exceeds the structural analysis size limit")
    return data


def checkout_source_bytes(root: Path, path: str, limit: int = MAX_SOURCE_BYTES) -> bytes:
    """Read a bounded regular file without following checkout symlinks."""
    target = checked_source(root, path)
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        before = target.stat(follow_symlinks=False)
        with target.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if not os.path.samestat(before, opened) or checked_source(root, path) != target:
                raise ValueError("Source changed while opening it")
            data = stream.read(limit + 1)
    else:
        parts = Path(path).parts
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        directory = os.open(root, directory_flags)
        try:
            for part in parts[:-1]:
                child = os.open(part, directory_flags, dir_fd=directory)
                os.close(directory)
                directory = child
            descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(descriptor, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("Source is not a regular file")
                data = stream.read(limit + 1)
        finally:
            os.close(directory)
    if len(data) > limit or b"\0" in data:
        raise ValueError("Source is binary or exceeds the retrieval size limit")
    return data


def checkout_marker(root: Path, repository_root: Path | None = None) -> tuple:
    """Observe Git metadata only for the checkout and its registered worktree."""
    git = root / ".git"
    if git.resolve() != git:
        return ()
    common = git
    try:
        if git.is_file():
            if repository_root is None:
                return ()
            common = repository_root.resolve() / ".git"
            with git.open("rb") as stream:
                link = stream.read(4097).decode("utf-8").strip()
            if len(link) > 4096 or not link.startswith("gitdir: "):
                return ()
            git = (root / link.removeprefix("gitdir: ")).resolve()
            if common.resolve() != common or git.parent != common / "worktrees":
                return ()
        head = git / "HEAD"
        if head.resolve() != head or not head.is_file():
            return ()
        with head.open("rb") as stream:
            value = stream.read(512)
        ref = value.decode("ascii").strip().removeprefix("ref: ")
        if ref.startswith("refs/") and ".." not in Path(ref).parts:
            pointer = common / ref
            if pointer.resolve() == pointer and pointer.is_file():
                with pointer.open("rb") as stream:
                    return value, stream.read(512)
            packed = common / "packed-refs"
            if packed.resolve() == packed and packed.is_file():
                return value, packed.stat().st_mtime_ns
        return (value,)
    except (OSError, ValueError, UnicodeError):
        return ()


@dataclass
class ParsedSource:
    path: str
    digest: str
    language: str
    backend: str
    symbols: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)
    limitation: str = ""
    tree: Any = None
    data: bytes = b""
    lexical: tuple = ()
    lexical_profile: tuple | None = None
    lexical_weight: int = 0
    lexical_limited: bool = False

    def location(self, start: int, end: int, *, resolution: str = "syntactic",
                 column: int = 1, symbol: str = "") -> dict[str, Any]:
        return {
            "file": self.path, "line": start, "start_line": start, "end_line": end, "column": column,
            "language": self.language, "sha256": self.digest, "backend": self.backend, "resolution": resolution,
            "source_evidence": {"path": self.path, "source_kind": "file", "sha256": self.digest,
                                "start_line": start, "end_line": end, "symbol": symbol},
        }

    def declaration(self, name: str, kind: str, parents: tuple[str, ...], start: int, end: int,
                    column: int, signature: str, *, definition_line=None, definition_column=None) -> None:
        qualified = ".".join((*parents, name))
        self.symbols.append({
            **self.location(start, end, column=column, symbol=qualified), "name": name,
            "qualified_name": qualified, "kind": kind, "parent": ".".join(parents), "parents": list(parents),
            "definition_line": definition_line or start,
            **({"definition_column": definition_column} if definition_column else {}),
            "signature": signature[:400],
            **({"signature_truncated": True} if len(signature) > 400 else {}),
        })

    @property
    def retained_weight(self):
        return (len(self.data) * 8 + self.lexical_weight
                + (len(self.symbols) + len(self.edges) + len(self.references)) * 1000)

    def relation(self, caller: str, callee: str, kind: str, start: int, end: int,
                 column: int) -> None:
        if callee:
            self.edges.append({**self.location(start, end, column=column, symbol=caller), "caller": caller,
                               "callee": callee[:240], "kind": kind})


def _python_analysis(parsed: ParsedSource, check: Callable[[], None]) -> None:
    try:
        tree = ast.parse(parsed.data, filename=parsed.path)
    except (SyntaxError, ValueError, RecursionError):
        parsed.limitation = "syntax_error"
        return
    lines = parsed.data.decode("utf-8", errors="replace").splitlines()
    pending = [(tree, (), "")]
    count = 0
    while pending:
        count += 1
        if count % 256 == 0:
            check()
        if count > _MAX_NODES:
            parsed.limitation = "node_limit"
            break
        node, parents, container = pending.pop()
        child_parents, child_container = parents, container
        if not isinstance(node, (ast.stmt, ast.expr, ast.alias)):
            pending.extend((child, parents, container) for child in reversed(list(ast.iter_child_nodes(node))))
            continue
        start = node.lineno
        end = node.end_lineno or start
        column = node.col_offset + 1
        caller = ".".join(parents) or "<module>"
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "method" if container == "class" else "function"
            declaration_start = min((item.lineno for item in node.decorator_list), default=start)
            signature_end = min(max(start, node.body[0].lineno - 1), start + 12)
            parsed.declaration(node.name, kind, parents, declaration_start, end, column,
                               " ".join(line.strip() for line in lines[start - 1:signature_end]), definition_line=start)
            child_parents, child_container = (*parents, node.name), kind
            if kind == "class":
                for base in node.bases:
                    parsed.relation(".".join(child_parents), _python_name(base), "inherits", start, start, column)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            prefix = "." * getattr(node, "level", 0) + (getattr(node, "module", None) or "")
            for alias in node.names:
                imported = prefix + ("." if prefix and not prefix.endswith(".") else "") + alias.name
                parsed.relation(caller, imported, "import", start, end, column)
                parsed.edges[-1].update(module=prefix if isinstance(node, ast.ImportFrom) else alias.name,
                                        imported_name=alias.name if isinstance(node, ast.ImportFrom) else "",
                                        binding=alias.asname or alias.name.split(".", 1)[0])
        elif isinstance(node, ast.Call):
            callee = _python_name(node.func)
            kind = "dynamic_import" if callee in {"importlib.import_module", "__import__"} else "call"
            parsed.relation(caller, callee, kind, start, end, column)
        elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
            name = node.id if isinstance(node, ast.Name) else node.attr
            byte_column = column if isinstance(node, ast.Name) else (node.end_col_offset or column) - len(name.encode()) + 1
            parsed.references.append({**parsed.location(start, end, column=byte_column, symbol=name), "name": name})
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and (target.id.isupper() or
                        isinstance(node, ast.AnnAssign) and _python_name(node.annotation).split(".")[-1] == "Final"):
                    parsed.declaration(target.id, "constant", parents, start, end, column, lines[start - 1].strip())
        elif hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            parsed.declaration(node.name.id, "type", parents, start, end, column, lines[start - 1].strip())
        pending.extend((child, child_parents, child_container) for child in reversed(list(ast.iter_child_nodes(node))))


def _python_name(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute) and len(parts) < 32:
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _point(data: bytes, offset: int) -> tuple[int, int]:
    return data.count(b"\n", 0, offset), offset - data.rfind(b"\n", 0, offset) - 1


def _changed_lines(before: bytes, after: bytes) -> tuple[int, int, int]:
    # Whole physical lines give Tree-sitter exact byte offsets and valid encoding boundaries.
    old_lines, new_lines = before.splitlines(keepends=True), after.splitlines(keepends=True)
    start = 0
    while start < min(len(old_lines), len(new_lines)) and old_lines[start] == new_lines[start]:
        start += 1
    tail = 0
    while (tail < min(len(old_lines), len(new_lines)) - start
           and old_lines[-tail - 1] == new_lines[-tail - 1]):
        tail += 1
    prefix = sum(map(len, old_lines[:start]))
    suffix = sum(map(len, old_lines[len(old_lines) - tail:]))
    return prefix, len(before) - suffix, len(after) - suffix


def _tree_analysis(parsed: ParsedSource, parser: Any, previous: ParsedSource | None,
                   check: Callable[[], None]) -> None:
    old_tree = None
    if previous and previous.tree and previous.data != parsed.data:
        start, old_end, new_end = _changed_lines(previous.data, parsed.data)
        old_tree = previous.tree.copy()
        old_tree.edit(start, old_end, new_end, _point(previous.data, start),
                      _point(previous.data, old_end), _point(parsed.data, new_end))

    cancellation = None

    def read_chunk(offset, _point_value):
        nonlocal cancellation
        try:
            check()
        except (InterruptedError, TimeoutError) as exc:
            cancellation = exc
            return b""
        return parsed.data[offset:offset + 4096]

    parsed.tree = parser.parse(read_chunk, old_tree) if old_tree else parser.parse(read_chunk)
    if cancellation is not None:
        raise cancellation
    check()
    if parsed.tree is None:
        parsed.limitation = "parse_unavailable"
        return
    if parsed.tree.root_node.has_error:
        parsed.limitation = "partial_syntax_error"

    def text(node):
        return parsed.data[node.start_byte: min(node.end_byte, node.start_byte + 480)].decode("utf-8", errors="replace")

    def position(node):
        start = node.start_point.row + 1
        end = max(start, node.end_point.row + bool(node.end_point.column))
        return start, end, node.start_point.column + 1

    pending = [(child, (), "") for child in reversed(parsed.tree.root_node.named_children)]
    count = 0
    file_namespace = ()
    while pending:
        count += 1
        if count % 256 == 0:
            check()
        if count > _MAX_NODES:
            parsed.limitation = "node_limit"
            break
        node, parents, container = pending.pop()
        parents = parents or file_namespace
        kind = _KINDS.get(node.type)
        name_node = node.child_by_field_name("name")
        if node.type in {"variable_declarator", "init_declarator"}:
            value = node.child_by_field_name("value")
            if value and value.type in {"arrow_function", "function_expression", "generator_function"}:
                kind = "function"
            elif (node.parent and node.parent.type == "lexical_declaration"
                  and node.parent.children[0].type == "const"):
                kind = "constant"
        if node.type == "type_spec":
            inner = node.child_by_field_name("type")
            kind = _KINDS.get(inner.type, "type") if inner else "type"
        if node.type in {"function_definition", "type_definition"} and name_node is None:
            declarator = node.child_by_field_name("declarator")
            while declarator and declarator.type not in _IDENTIFIERS | {"qualified_identifier", "operator_name"}:
                declarator = declarator.child_by_field_name("declarator")
            name_node = declarator
        if node.type == "impl_item":
            name_node = node.child_by_field_name("type")
        if node.type == "namespace_definition_statement" and name_node is None:
            name_node = next((child for child in node.named_children if child.type == "namespace_name"), None)
        if kind in {"interface", "struct"} and not name_node:
            # Go embeds the type body in a named type_spec.
            kind = None
        start, end, column = position(node)
        caller = ".".join(parents) or "<module>"
        child_parents, child_container = parents, container
        if kind and name_node is not None:
            name = text(name_node)
            if parsed.language == "go" and node.type == "method_declaration":
                receiver = node.child_by_field_name("receiver")
                if receiver is not None and receiver.named_children:
                    receiver_type = receiver.named_children[-1].child_by_field_name("type")
                    if receiver_type is not None:
                        parents = (*parents, text(receiver_type).lstrip("*"))
            if parsed.language == "php" and kind == "namespace" and not node.child_by_field_name("body"):
                file_namespace = (name,)
            kind = "method" if kind == "function" and container in _CONTAINERS else kind
            body = node.child_by_field_name("body")
            signature = parsed.data[node.start_byte:min(body.start_byte if body else node.end_byte,
                                                       node.start_byte + 480)].decode("utf-8", errors="replace")
            declaration = node
            if node.parent and node.parent.type in {"lexical_declaration", "type_declaration"}:
                declaration = node.parent
            if declaration.parent and declaration.parent.type == "export_statement":
                declaration = declaration.parent
            declaration_start, declaration_end, declaration_column = position(declaration)
            parsed.declaration(name, kind, parents, declaration_start, declaration_end, declaration_column,
                               " ".join(signature.split()), definition_line=position(name_node)[0],
                               definition_column=position(name_node)[2])
            child_parents, child_container = (*parents, name), kind
            qualified = ".".join(child_parents)
            fields = [(node.child_by_field_name(key), relation) for key, relation in _RELATION_FIELDS.items()]
            visited = {reference.id for reference, _ in fields if reference is not None}
            fields.extend((child, _RELATION_NODES[child.type]) for child in node.named_children
                          if child.type in _RELATION_NODES and child.id not in visited)
            for reference, relation in fields:
                if reference is None:
                    continue
                clauses = reference.named_children if reference.type == "class_heritage" else [reference]
                for clause in clauses:
                    resolution = _RELATION_NODES.get(clause.type, relation)
                    for target in clause.named_children or [clause]:
                        targets = target.named_children if target.type == "type_list" else [target]
                        for entry in targets:
                            if entry.type not in {"access_specifier", "comment"}:
                                parsed.relation(qualified, text(entry), resolution, *position(entry))
        if node.type in _IMPORTS and not (node.type == "import_declaration" and parsed.language == "go"):
            target = node.child_by_field_name("source") or node.child_by_field_name("path")
            parsed.relation(caller, text(target or node), "import", start, end, column)
        elif node.type == "export_statement" or (
            parsed.language in {"rust", "go"} and kind and name_node and
            (parsed.language == "go" and text(name_node)[:1].isupper()
             or any(child.type == "visibility_modifier" for child in node.named_children))
        ):
            target = node.child_by_field_name("source") or node.child_by_field_name("declaration") or name_node
            if target and node.type == "export_statement" and target.type not in _IDENTIFIERS:
                if target.type == "lexical_declaration" and target.named_children:
                    target = target.named_children[0]
                target = target.child_by_field_name("name") or target
            parsed.relation(caller, text(target or node).split("\n", 1)[0], "export", start, end, column)
            if node.type == "export_statement" and node.child_by_field_name("source") is not None:
                parsed.edges[-1]["reexport"] = True
        if node.type in _CALLS:
            callee = (node.child_by_field_name("function") or node.child_by_field_name("name")
                      or node.child_by_field_name("constructor") or node.child_by_field_name("type"))
            receiver = node.child_by_field_name("object")
            if callee is not None:
                label = f"{text(receiver)}.{text(callee)}" if receiver is not None and receiver != callee else text(callee)
                parsed.relation(caller, label, "call", start, end, column)
        if node.type in _IDENTIFIERS:
            name = text(node)
            parsed.references.append({**parsed.location(start, end, column=column, symbol=name), "name": name})
        pending.extend((child, child_parents, child_container) for child in reversed(node.named_children))


class StructuralAnalysis:
    """A bounded cache owned by one coding dispatcher. Exact bytes validate every reuse."""
    def __init__(self, root: Path, *, cache_files: int = 32, repository_root: Path | None = None):
        self.root = root.resolve()
        self.repository_root = repository_root
        self.cache_files = max(0, min(cache_files, 128))
        self._cache: OrderedDict[str, ParsedSource] = OrderedDict()
        self._parsers: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._checkout = None
        self._invalidated = 0

    def clear(self) -> None:
        with self._lock:
            self._invalidated += len(self._cache)
            self._cache.clear()

    def invalidate(self, paths) -> None:
        with self._lock:
            for path in list(self._cache):
                if any(path == changed or path.startswith(changed + "/") for changed in paths):
                    del self._cache[path]
                    self._invalidated += 1

    def invalidated_entries(self) -> int:
        with self._lock:
            return self._invalidated

    def _trim(self) -> None:
        size = sum(entry.retained_weight for entry in self._cache.values())
        while self._cache and (len(self._cache) > self.cache_files or size > 32_000_000):
            size -= self._cache.popitem(last=False)[1].retained_weight

    def index(self, path, data, check, *, parse, policy=None, marker=None):
        """Project lexical and structural data from the same source snapshot."""
        parsed, status = self.analyze(path, check, data=data, parse=parse, marker=marker)
        if policy is None:
            return parsed, status, ()
        from mana_agent.tools.retrieval_ranking import lexical_units

        profile = (policy.unit, policy.subtokens, bool(parsed.symbols))
        with self._lock:
            check()
            if parsed.lexical_profile != profile:
                lines = data.decode("utf-8", errors="replace").splitlines()
                parsed.lexical, parsed.lexical_limited = lexical_units(path, lines, parsed.symbols, policy, check)
                parsed.lexical_profile = profile
                parsed.lexical_weight = sum(256 + sum(128 + len(term) * 4 for term in unit.counts)
                                            for unit in parsed.lexical)
                self._trim()
            return parsed, status, parsed.lexical

    def analyze(self, path: str, check: Callable[[], None], *, data: bytes | None = None,
                parse: bool = True, marker: tuple | None = None,
                snapshot: SourceSnapshot | None = None) -> tuple[ParsedSource, str]:
        check()
        language = language_for(path)
        if not language and data is None:
            return ParsedSource(path, "", "", "none", limitation="unsupported_language"), "skipped"
        if snapshot is None:
            data = source_bytes(checked_source(self.root, path)) if data is None else data
            digest = sha256(data).hexdigest()
        else:
            data, digest = snapshot.data, snapshot.digest
        with self._lock:
            check()
            if marker is None:
                marker = checkout_marker(self.root, self.repository_root)
            if marker != self._checkout:
                self._invalidated += len(self._cache)
                self._cache.clear()
                self._checkout = marker
            previous = self._cache.get(path)
            wants_parse = parse and bool(language)
            if previous and previous.digest == digest and (not wants_parse or previous.backend != "none"):
                self._cache.move_to_end(path)
                return previous, "hit"
            if previous and previous.digest != digest:
                self._invalidated += 1
            backend = "python_ast" if language == "python" else "tree_sitter"
            parsed = ParsedSource(path, digest, language, backend if wants_parse else "none", data=data)
            if not wants_parse:
                if not language:
                    parsed.limitation = "unsupported_language"
            elif language == "python":
                _python_analysis(parsed, check)
            else:
                try:
                    if language not in self._parsers:
                        binding = importlib.import_module("tree_sitter")
                        grammar, factory = _GRAMMARS[language]
                        module = importlib.import_module("tree_sitter_" + grammar)
                        self._parsers[language] = binding.Parser(binding.Language(getattr(module, factory)()))
                    _tree_analysis(parsed, self._parsers[language], previous, check)
                except (ImportError, OSError, AttributeError, TypeError, ValueError):
                    parsed.limitation = "grammar_unavailable"
                    if language in self._parsers:
                        del self._parsers[language]
            check()
            if self.cache_files:
                self._cache[path] = parsed
                self._cache.move_to_end(path)
                self._trim()
            if not wants_parse or parsed.limitation == "grammar_unavailable":
                return parsed, "skipped"
            return parsed, "incremental" if previous and previous.tree and parsed.tree else "parsed"


def inspect_structure(root: Path, tool: str, arguments: dict, *, cache: StructuralAnalysis | None = None,
                      scope: tuple[str, ...] | None = None, max_output_bytes: int = 48_000) -> dict:
    """Run one model-selected structural operation in an already assigned checkout."""
    from mana_agent.multi_agent.agents.tool_runner_agent import current_operation
    from mana_agent.repository_evidence.observations import cached_source_snapshot, read_source, source_snapshot
    from mana_agent.tools.repository import list_files, normalize_discovery_path, repo_search

    operation = current_operation()
    check = operation.check_active if operation is not None else lambda: None
    started = time.monotonic()
    limit = max(1, min(int(arguments.get("limit") or 100), 1000))
    path = arguments.get("path")
    query = str(arguments.get("query") or arguments.get("symbol") or "").strip()
    test_symbol = str(arguments.get("test_symbol") or "").strip()
    action = arguments.get("operation") or "definition"
    glob = str(arguments.get("glob") or "**/*")
    if tool == "navigate_symbol" and action in {"hover", "document_symbols", "workspace_symbols", "diagnostics"}:
        return {"ok": False, "error_code": "UNSUPPORTED_OPERATION",
                "error": "The selected operation requires a configured language server."}
    if path:
        path = normalize_discovery_path(path)
        checked_source(root, path)
        if scope and not any(path == prefix or path.startswith(prefix + "/") for prefix in scope):
            raise PermissionError("The selected symbol file exceeds the requested scope")
        if tool == "read_symbol" and arguments.get("start_line") and arguments.get("end_line"):
            result = read_source(root, path, start_line=arguments["start_line"], end_line=arguments["end_line"],
                                 max_chars=max_output_bytes)
            expected = arguments.get("sha256")
            if expected and result.get("sha256") != expected:
                return {"ok": False, "stale": True, "path": path, "error_code": "STALE_EVIDENCE",
                        "error": "Source changed since this symbol was observed. Locate its current range."}
            result["coverage"] = "truncated" if result.get("truncated") else "range"
            return result
    if tool == "navigate_symbol" and arguments.get("backend") == "text":
        if not query:
            raise ValueError("Select a symbol name for textual matching")
        result = repo_search(root, query=query, scope=(path,) if path else scope, glob=glob, limit=limit)
        return {**result, "resolution": "text", "limitations": ["Text matches do not resolve symbols."]}

    if path:
        paths, listing_truncated = [path], False
    else:
        globs = arguments.get("globs")
        if tool != "repository_map" and glob == "**/*" and not globs:
            glob = "**/*.{" + ",".join(extension[1:] for extension in _LANGUAGES) + "}"
        listing = list_files(root, scope=scope, glob=glob, globs=globs,
                             exclude_dirs=arguments.get("exclude_dirs"), limit=MAX_FILES + 1)
        if not listing.get("ok"):
            return listing
        paths = listing["files"][:MAX_FILES]
        listing_truncated = listing.get("truncated", False) or len(listing["files"]) > MAX_FILES
    if tool == "repository_map":
        from collections import Counter

        counts = Counter(language_for(item) for item in paths if language_for(item))
        anchors = {"package.json", "pyproject.toml", "go.mod", "Cargo.toml", "pom.xml", "build.gradle",
                   "composer.json", "CMakeLists.txt", "tsconfig.json", "vite.config.ts"}
        entry_names = {"__main__.py", "main.py", "main.go", "main.rs", "lib.rs", "index.ts", "index.js",
                       "Main.java", "main.c", "main.cpp", "index.php"}
        categories = {
            "package_boundaries": [item for item in paths if Path(item).name in anchors],
            "entry_candidates": [item for item in paths if Path(item).name in entry_names],
            "test_candidates": [item for item in paths if re.search(r"(^|/)(tests?|__tests__)/|(^|/)test_|[._](test|spec)\.", item)],
            "directories": sorted({Path(item).parent.as_posix() for item in paths}),
        }
        map_result = {
            "ok": True, "scope": list(scope or ()), "files_examined": len(paths), "languages": dict(sorted(counts.items())),
            **{name: entries[:limit] for name, entries in categories.items()},
            "truncated": listing_truncated or any(len(items) > limit for items in categories.values()),
            "resolution": "layout_candidates",
        }
        if test_symbol:
            map_result["test_symbol"] = test_symbol
            map_result["test_candidate_basis"] = "naming"
            paths = categories["test_candidates"]
        elif not arguments.get("include_relationships"):
            return map_result

    cache = cache or StructuralAnalysis(root, cache_files=0)
    rows, limitations, backends = [], [], set()
    cache_hits = files_parsed = processed = 0
    symbol_snapshot = None
    needle = query.casefold()
    wanted_kind = arguments.get("kind")
    if tool == "call_graph" or tool == "navigate_symbol" and action in {"imports", "implementations", "callers", "callees"}:
        key = "edges"
    elif tool == "navigate_symbol" and action == "references":
        key = "references"
    else:
        key = "symbols"
    for selected in paths:
        check()
        if not language_for(selected):
            if path:
                limitations.append({"file": selected, "reason": "unsupported_language"})
            continue
        try:
            snapshot = None
            if tool == "read_symbol":
                snapshot = cached_source_snapshot(root, selected) or source_snapshot(root, selected)
            elif tool in {"find_symbols", "navigate_symbol", "call_graph", "repository_map"} and language_for(selected):
                snapshot = cached_source_snapshot(root, selected) or source_snapshot(root, selected)
            parsed, status = cache.analyze(selected, check, snapshot=snapshot)
        except (OSError, ValueError) as exc:
            limitations.append({"file": selected, "reason": str(exc)})
            continue
        processed += 1
        if parsed.limitation:
            limitations.append({"file": selected, "language": parsed.language, "reason": parsed.limitation})
        backends.add(parsed.backend)
        cache_hits += status == "hit"
        files_parsed += status in {"parsed", "incremental"}
        if path and arguments.get("sha256") and arguments["sha256"] != parsed.digest:
            return {"ok": False, "stale": True, "path": path, "error_code": "STALE_EVIDENCE",
                    "error": "Source changed since this symbol was observed. Locate its current range."}
        if tool == "repository_map":
            if test_symbol:
                name = test_symbol.casefold().rsplit(".", 1)[-1]
                candidates = [{**row, "coverage": "syntax_candidate"} for row in parsed.edges
                              if row["kind"] in {"call", "import"}
                              and row["callee"].casefold().rsplit(".", 1)[-1] == name]
            else:
                candidates = [row for row in parsed.edges if row["kind"] in {"import", "export"}]
        elif key == "edges":
            if tool == "call_graph":
                candidates = [row for row in parsed.edges if row["kind"] == "call"
                              and needle in f"{row['file']} {row['caller']} {row['callee']}".casefold()]
            elif action in {"imports", "implementations"}:
                relation_types = {"import", "export"} if action == "imports" else {"inherits", "implements"}
                candidates = [row for row in parsed.edges if row["kind"] in relation_types
                              and (not needle or needle in f"{row['caller']} {row['callee']}".casefold())]
            else:
                column = "callee" if action == "callers" else "caller"
                candidates = [row for row in parsed.edges if row["kind"] == "call"
                              and (not needle or needle in row[column].casefold())]
        elif key == "references":
            declarations = {(row["name"], row["line"]) for row in parsed.symbols}
            candidates = [row for row in parsed.references if row["name"].casefold() == needle.rsplit(".", 1)[-1]
                          and (row["name"], row["line"]) not in declarations]
        else:
            candidates = [row for row in parsed.symbols
                          if (not wanted_kind or row["kind"] == wanted_kind)
                          and (action != "related_types" or row["kind"] in {"type", "class", "struct", "interface", "enum"})
                          and (needle in row["qualified_name"].casefold() if tool == "find_symbols" else
                               not needle or needle in {row["name"].casefold(), row["qualified_name"].casefold()})
                          and (not arguments.get("line") or row["start_line"] <= arguments["line"] <= row["end_line"])]
        if snapshot is not None and not rows and candidates:
            symbol_snapshot = snapshot
        rows.extend(candidates[:max(0, limit + 1 - len(rows))])
        if len(rows) > limit:
            break

    truncated = listing_truncated or len(rows) > limit or any(row["reason"] == "node_limit" for row in limitations)
    metadata = {"scope": [path] if path else list(scope or ()), "backends": sorted(backends),
                "files_examined": processed, "files_parsed": files_parsed, "cache_hits": cache_hits,
                "limitations": limitations[:20], "truncated": truncated, "limit": limit,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "analysis_status": "partial" if limitations or truncated else "complete"}
    if operation is not None:
        operation.emit("tool.structural", metadata={"backends": metadata["backends"],
                       "files_examined": processed, "files_parsed": files_parsed, "cache_hits": cache_hits,
                       "limitations": len(limitations), "truncated": truncated, "duration_ms": metadata["duration_ms"]})
    if tool == "repository_map":
        return {**map_result, **metadata, "truncated": map_result["truncated"] or truncated,
                "relationships": rows[:limit],
                **({"test_coverage": "syntax_candidates"} if test_symbol and rows else {})}
    if tool == "read_symbol":
        if len(rows) != 1 or truncated:
            return {"ok": False, "error_code": "AMBIGUOUS_SYMBOL" if rows else "SYMBOL_NOT_FOUND",
                    "error": "Select a specific definition path and range.", "symbols": rows[:limit], **metadata}
        symbol = rows[0]
        result = read_source(root, symbol["file"], start_line=symbol["start_line"], end_line=symbol["end_line"],
                             max_chars=max_output_bytes, snapshot=symbol_snapshot)
        if result.get("sha256") != symbol["sha256"]:
            return {"ok": False, "stale": True, "error_code": "STALE_EVIDENCE",
                    "error": "Source changed while reading the selected symbol."}
        result["source_evidence"]["symbol"] = symbol["qualified_name"]
        return {**result, "symbol": symbol, "coverage": "partial_symbol" if result["truncated"] else "complete_symbol"}
    if not rows and limitations and not files_parsed and not cache_hits:
        return {"ok": False, "error_code": "UNSUPPORTED_OPERATION" if path and not processed else "MISSING_DEPENDENCY",
                "error": "Structural analysis unavailable. Select a compatible language server or scoped text search.",
                key: [], **metadata}
    return {"ok": True, key: rows[:limit], "resolution": "syntactic", **metadata}
