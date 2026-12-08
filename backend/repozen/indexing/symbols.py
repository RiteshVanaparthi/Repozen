"""Tree-sitter symbol and import extraction with a safe regex fallback."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Any

from repozen.logging_setup import get_logger

logger = get_logger("repozen.symbols")

_get_parser: Callable[[Any], Any] | None
try:  # optional dependency at runtime; the pack ships wheels for common platforms
    from tree_sitter_language_pack import get_parser as _get_parser
except Exception:
    _get_parser = None


@dataclass
class ExtractedSymbol:
    name: str
    qualified_name: str
    kind: str
    parent: str | None
    start_line: int
    end_line: int
    signature: str


@dataclass
class ExtractedImport:
    module: str
    imported_name: str | None
    line: int


GRAMMAR_BY_LANGUAGE = {
    "Python": "python",
    "JavaScript": "javascript",
    "TypeScript": "typescript",
    "Java": "java",
    "Go": "go",
    "Rust": "rust",
    "Ruby": "ruby",
    "C#": "c_sharp",
    "Kotlin": "kotlin",
    "PHP": "php",
}

SYMBOL_TYPES: dict[str, dict[str, str]] = {
    "Python": {"function_definition": "function", "class_definition": "class"},
    "JavaScript": {
        "function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
    },
    "TypeScript": {
        "function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
        "interface_declaration": "interface",
        "type_alias_declaration": "type",
        "enum_declaration": "enum",
    },
    "Java": {
        "class_declaration": "class",
        "interface_declaration": "interface",
        "enum_declaration": "enum",
        "method_declaration": "method",
        "constructor_declaration": "constructor",
    },
    "Go": {
        "function_declaration": "function",
        "method_declaration": "method",
        "type_declaration": "type",
    },
    "Rust": {
        "function_item": "function",
        "struct_item": "struct",
        "enum_item": "enum",
        "trait_item": "trait",
        "impl_item": "impl",
        "mod_item": "module",
    },
    "Ruby": {"method": "method", "class": "class", "module": "module"},
    "C#": {
        "class_declaration": "class",
        "interface_declaration": "interface",
        "method_declaration": "method",
        "struct_declaration": "struct",
    },
    "Kotlin": {
        "class_declaration": "class",
        "function_declaration": "function",
        "object_declaration": "object",
    },
    "PHP": {
        "function_definition": "function",
        "class_declaration": "class",
        "method_declaration": "method",
        "interface_declaration": "interface",
    },
}

IMPORT_TYPES: dict[str, set[str]] = {
    "Python": {"import_statement", "import_from_statement"},
    "JavaScript": {"import_statement"},
    "TypeScript": {"import_statement"},
    "Java": {"import_declaration"},
    "Go": {"import_declaration"},
    "Rust": {"use_declaration"},
    "C#": {"using_directive"},
    "Kotlin": {"import_header"},
    "PHP": {"namespace_use_declaration"},
}

STRUCTURAL_PARENTS = {"class", "interface", "struct", "impl", "trait", "module", "object", "enum"}

CONTROL_WORDS = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "return",
    "else",
    "try",
    "do",
    "using",
    "throw",
    "new",
    "assert",
    "await",
}


@lru_cache(maxsize=32)
def _parser_for(grammar: str):
    if _get_parser is None:
        return None
    try:
        return _get_parser(grammar)
    except Exception:
        return None


def _line_signature(node_text: str) -> str:
    for line in node_text.splitlines():
        compact = " ".join(line.strip().split())
        if compact:
            return compact[:300]
    return ""


def _node_name(node, language: str) -> str | None:  # type: ignore[no-untyped-def]
    name_node = node.child_by_field_name("name")
    if name_node is None and language == "Rust":
        for field in ("type", "trait"):
            name_node = node.child_by_field_name(field)
            if name_node is not None:
                break
    if name_node is None:
        # Ruby class/module and some grammar versions expose the name as a child.
        for child in node.children:
            if child.type in {"constant", "identifier", "type_identifier", "property_identifier"}:
                name_node = child
                break
    if name_node is None:
        return None
    value = name_node.text.decode("utf-8", "replace").strip()
    return value[:300] or None


def _extract_import_text(language: str, text: str) -> tuple[str, str | None]:
    cleaned = " ".join(text.strip().split())
    if language == "Python":
        if cleaned.startswith("from "):
            match = re.match(r"from\s+(\S+)\s+import\s+(.+)", cleaned)
            if match:
                return match.group(1), match.group(2)[:300]
        match = re.match(r"import\s+(.+)", cleaned)
        if match:
            return match.group(1)[:300], None
    if language in {"JavaScript", "TypeScript"}:
        match = re.search(r"from\s+['\"]([^'\"]+)['\"]", cleaned)
        if match:
            return match.group(1)[:300], None
        match = re.search(r"require\(\s*['\"]([^'\"]+)['\"]", cleaned)
        if match:
            return match.group(1)[:300], None
    if language == "Java":
        return cleaned.removeprefix("import ").removesuffix(";")[:300], None
    if language == "Go":
        match = re.search(r'"([^"]+)"', cleaned)
        return (match.group(1) if match else cleaned)[:300], None
    if language == "Rust":
        return cleaned.removeprefix("use ").removesuffix(";")[:300], None
    if language == "C#":
        return cleaned.removeprefix("using ").removesuffix(";")[:300], None
    if language == "Kotlin":
        return cleaned.removeprefix("import ")[:300], None
    if language == "PHP":
        return cleaned.removeprefix("use ").removesuffix(";")[:300], None
    return cleaned[:300], None


def _walk_tree_sitter(
    node,
    language: str,
    text_lines: list[str],
    parent: str | None,
    output: list[ExtractedSymbol],
    depth: int = 0,
) -> None:  # type: ignore[no-untyped-def]
    if depth > 30:
        return
    symbol_types = SYMBOL_TYPES.get(language, {})
    node_type = node.type
    current_parent = parent
    if node_type in symbol_types:
        name = _node_name(node, language)
        if name and len(output) < 500:
            kind = symbol_types[node_type]
            if language == "Python" and kind == "function" and parent:
                kind = "method"
            if language == "JavaScript" and kind == "function" and parent:
                kind = "function"
            qualified = f"{parent}.{name}" if parent else name
            signature = _line_signature(node.text.decode("utf-8", "replace"))
            output.append(
                ExtractedSymbol(
                    name=name,
                    qualified_name=qualified[:600],
                    kind=kind,
                    parent=parent,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    signature=signature,
                )
            )
            if kind in STRUCTURAL_PARENTS:
                current_parent = qualified
            elif kind in {"function", "method", "constructor"}:
                current_parent = parent  # nested functions are qualified by enclosing type only
    elif language in {"JavaScript", "TypeScript"} and node_type in {
        "lexical_declaration",
        "variable_declaration",
    }:
        for child in node.children:
            if child.type != "variable_declarator":
                continue
            value = child.child_by_field_name("value")
            if value is None or value.type not in {
                "arrow_function",
                "function_expression",
                "function",
            }:
                continue
            name_node = child.child_by_field_name("name")
            if name_node is None:
                continue
            name = name_node.text.decode("utf-8", "replace").strip()
            if not name or len(output) >= 500:
                continue
            qualified = f"{parent}.{name}" if parent else name
            output.append(
                ExtractedSymbol(
                    name=name,
                    qualified_name=qualified[:600],
                    kind="function",
                    parent=parent,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    signature=_line_signature(node.text.decode("utf-8", "replace")),
                )
            )
    for child in node.children:
        _walk_tree_sitter(child, language, text_lines, current_parent, output, depth + 1)


def _tree_sitter_extract(
    language: str, text: str
) -> tuple[list[ExtractedSymbol], list[ExtractedImport], str] | None:
    grammar = GRAMMAR_BY_LANGUAGE.get(language)
    if not grammar:
        return None
    parser = _parser_for(grammar)
    if parser is None:
        return None
    try:
        tree = parser.parse(text.encode("utf-8", "replace"))
    except Exception:
        return None
    symbols: list[ExtractedSymbol] = []
    _walk_tree_sitter(tree.root_node, language, text.splitlines(), None, symbols)
    imports: list[ExtractedImport] = []
    import_types = IMPORT_TYPES.get(language, set())

    def collect(node, depth: int = 0):  # type: ignore[no-untyped-def]
        if depth > 40:
            return
        if node.type in import_types:
            raw = node.text.decode("utf-8", "replace")
            module, imported = _extract_import_text(language, raw)
            if module:
                imports.append(
                    ExtractedImport(
                        module=module,
                        imported_name=imported,
                        line=node.start_point[0] + 1,
                    )
                )
            return
        for child in node.children:
            collect(child, depth + 1)

    collect(tree.root_node)
    return symbols, imports[:500], f"tree-sitter:{grammar}"


PYTHON_FALLBACK_SYMBOL = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)")
JS_FALLBACK_SYMBOL = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|class)\s+([A-Za-z_$][\w$]*)"
)
JS_ARROW = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
)
JVM_SYMBOL = re.compile(
    r"^\s*(?:public|private|protected|static|final|abstract|synchronized|override|open|internal|data|sealed|\s)*"
    r"(class|interface|enum|record|object)\s+([A-Za-z_$][\w$]*)"
)
JVM_METHOD = re.compile(
    r"^\s*(?:public|private|protected|static|final|abstract|synchronized|native|override|open|suspend|\s)+"
    r"(?:[\w<>\[\],.?]+\s+)?([A-Za-z_$][\w$]*)\s*\("
)
GO_SYMBOL = re.compile(r"^\s*(func)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)")
RUST_SYMBOL = re.compile(r"^\s*(pub\s+)?(fn|struct|enum|trait|impl|mod)\s+([A-Za-z_]\w*)")


def _fallback_extract(
    language: str, text: str
) -> tuple[list[ExtractedSymbol], list[ExtractedImport]]:
    symbols: list[ExtractedSymbol] = []
    imports: list[ExtractedImport] = []
    lines = text.splitlines()
    class_stack: list[tuple[int, str]] = []
    for index, line in enumerate(lines, start=1):
        stripped = line.strip()
        comment_line = stripped.startswith("//") or (
            stripped.startswith("#") and language != "Python"
        )
        if not stripped or comment_line:
            continue
        if language == "Python":
            match = PYTHON_FALLBACK_SYMBOL.match(line)
            if match:
                indent = len(match.group(1))
                kind_raw = match.group(2)
                name = match.group(3)
                while class_stack and class_stack[-1][0] >= indent:
                    class_stack.pop()
                parent = class_stack[-1][1] if class_stack else None
                kind = kind_raw
                if kind_raw == "def" and parent:
                    kind = "method"
                qualified = f"{parent}.{name}" if parent else name
                symbols.append(
                    ExtractedSymbol(
                        name, qualified, kind, parent, index, index, stripped[:300]
                    )
                )
                if kind_raw == "class":
                    class_stack.append((indent, qualified))
                    continue
            import_match = re.match(r"^\s*(from\s+(\S+)\s+import\s+(.+)|import\s+(.+))", line)
            if import_match:
                module, imported = _extract_import_text("Python", stripped)
                imports.append(ExtractedImport(module, imported, index))
        elif language in {"JavaScript", "TypeScript"}:
            match = JS_FALLBACK_SYMBOL.match(line)
            arrow = JS_ARROW.match(line)
            if match or arrow:
                name = (match or arrow).group(1)  # type: ignore[union-attr]
                kind = "class" if "class " in stripped else "function"
                symbols.append(
                    ExtractedSymbol(name, name, kind, None, index, index, stripped[:300])
                )
            if re.match(r"^\s*import\s|require\(", line):
                module, imported = _extract_import_text(language, stripped)
                if module:
                    imports.append(ExtractedImport(module, imported, index))
        elif language in {"Java", "C#", "Kotlin"}:
            match = JVM_SYMBOL.match(line)
            method = JVM_METHOD.match(line)
            if match:
                kind = match.group(1)
                name = match.group(2)
                symbols.append(
                    ExtractedSymbol(name, name, kind, None, index, index, stripped[:300])
                )
            elif method and method.group(1) not in CONTROL_WORDS:
                name = method.group(1)
                symbols.append(
                    ExtractedSymbol(name, name, "method", None, index, index, stripped[:300])
                )
            if re.match(r"^\s*(import|using)\s", line):
                module, imported = _extract_import_text(language, stripped)
                imports.append(ExtractedImport(module, imported, index))
        elif language == "Go":
            match = GO_SYMBOL.match(line)
            if match:
                symbols.append(
                    ExtractedSymbol(
                        match.group(2),
                        match.group(2),
                        "function",
                        None,
                        index,
                        index,
                        stripped[:300],
                    )
                )
            if re.match(r"^\s*import\s", line):
                module, imported = _extract_import_text("Go", stripped)
                imports.append(ExtractedImport(module, imported, index))
        elif language == "Rust":
            match = RUST_SYMBOL.match(line)
            if match:
                kind_raw = match.group(2)
                name = match.group(3)
                kind = {
                    "fn": "function",
                    "struct": "struct",
                    "enum": "enum",
                    "trait": "trait",
                    "impl": "impl",
                    "mod": "module",
                }[kind_raw]
                symbols.append(
                    ExtractedSymbol(name, name, kind, None, index, index, stripped[:300])
                )
            if re.match(r"^\s*use\s", line):
                module, imported = _extract_import_text("Rust", stripped)
                imports.append(ExtractedImport(module, imported, index))
        elif language == "Ruby":
            match = re.match(r"^\s*(def|class|module)\s+([A-Za-z_]\w*[!?=]?)", line)
            if match:
                kind = {"def": "method", "class": "class", "module": "module"}[match.group(1)]
                symbols.append(
                    ExtractedSymbol(
                        match.group(2), match.group(2), kind, None, index, index, stripped[:300]
                    )
                )
        if len(symbols) >= 500 and len(imports) >= 500:
            break
    return symbols[:500], imports[:500]


def extract_symbols(
    path: str, language: str, text: str
) -> tuple[list[ExtractedSymbol], list[ExtractedImport], str]:
    """Extract symbols and imports, falling back to heuristics if the grammar is absent."""
    if len(text) > 500_000:
        return [], [], "skipped:too_large"
    result = _tree_sitter_extract(language, text)
    if result is not None:
        symbols, imports, parser_name = result
        if symbols or imports or not text.strip():
            return symbols, imports, parser_name
        # A supported grammar returning nothing can be a file of plain statements.
        return symbols, imports, parser_name
    symbols, imports = _fallback_extract(language, text)
    suffix = PurePosixPath(path).suffix or "unknown"
    return symbols, imports, f"heuristic:{suffix.lstrip('.')}"
