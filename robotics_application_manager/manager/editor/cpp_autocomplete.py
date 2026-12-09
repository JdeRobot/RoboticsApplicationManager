"""C++ code autocompletion provider using clangd LSP with lightweight fallback."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

CPP_EXTENSIONS = (".cpp", ".cc", ".cxx", ".c++", ".h", ".hpp", ".hh")

_LSP_KIND_MAP = {
    1: "text",
    2: "method",
    3: "function",
    4: "constructor",
    5: "field",
    6: "variable",
    7: "class",
    8: "interface",
    9: "module",
    10: "property",
    12: "value",
    13: "enum",
    14: "keyword",
    15: "snippet",
    21: "constant",
    22: "struct",
}

_CPP_KEYWORDS = [
    "auto",
    "bool",
    "break",
    "case",
    "catch",
    "char",
    "class",
    "const",
    "constexpr",
    "continue",
    "default",
    "delete",
    "do",
    "double",
    "else",
    "enum",
    "explicit",
    "false",
    "float",
    "for",
    "if",
    "inline",
    "int",
    "long",
    "namespace",
    "new",
    "nullptr",
    "override",
    "private",
    "protected",
    "public",
    "return",
    "short",
    "sizeof",
    "static",
    "struct",
    "switch",
    "template",
    "this",
    "throw",
    "true",
    "try",
    "typedef",
    "typename",
    "using",
    "virtual",
    "void",
    "while",
]

_COMMON_CPP_SYMBOLS = [
    ("std::cout", "std::ostream", "std::cout", "variable", "Standard output stream"),
    ("std::endl", "std", "std::endl", "function", "Insert newline and flush stream"),
    ("std::string", "std", "std::string", "class", "Standard string class"),
    ("std::vector", "std", "std::vector", "class", "Dynamic contiguous array"),
    ("std::shared_ptr", "std", "std::shared_ptr", "class", "Shared-ownership smart pointer"),
    ("rclcpp::init", "rclcpp", "rclcpp::init(", "function", "Initialize ROS 2 C++ client library"),
    ("rclcpp::spin", "rclcpp", "rclcpp::spin(", "function", "Spin ROS 2 node"),
    ("HAL::getImage", "HAL", "HAL::getImage()", "function", "Retrieve latest camera frame"),
    ("HAL::setV", "HAL", "HAL::setV(", "function", "Set linear velocity"),
    ("HAL::setW", "HAL", "HAL::setW(", "function", "Set angular velocity"),
    ("WebGUI::showImage", "WebGUI", "WebGUI::showImage(", "function", "Display image on WebGUI"),
]


def is_cpp_request(app_cfg: dict) -> bool:
    """Return True if an autocomplete request targets C++ code."""
    language = (app_cfg.get("language") or "").strip().lower()
    if language in ("cpp", "c++"):
        return True
    filename = (app_cfg.get("filename") or "").strip().lower()
    return filename.endswith(CPP_EXTENSIONS)


def _lsp_encode(payload: dict) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body


def _lsp_read_messages(raw: bytes) -> List[dict]:
    messages = []
    idx = 0
    while idx < len(raw):
        header_end = raw.find(b"\r\n\r\n", idx)
        if header_end == -1:
            break
        headers = raw[idx:header_end].decode("ascii", errors="ignore")
        length = 0
        for line in headers.split("\r\n"):
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1].strip())
                break
        body_start = header_end + 4
        body_end = body_start + length
        if length <= 0 or body_end > len(raw):
            break
        try:
            messages.append(json.loads(raw[body_start:body_end].decode("utf-8")))
        except json.JSONDecodeError:
            pass
        idx = body_end
    return messages


def _serialize_lsp_items(items: List[dict]) -> List[Dict[str, str]]:
    serialized = []
    for item in items:
        label = str(item.get("label", ""))[:200]
        if not label:
            continue
        code = str(item.get("insertText") or label)[:200]
        kind = _LSP_KIND_MAP.get(item.get("kind"), "text")
        detail = str(item.get("detail") or kind)[:200]
        doc = item.get("documentation")
        if isinstance(doc, dict):
            doc = doc.get("value", "")
        docstring = str(doc or "")[:1000]
        serialized.append(
            {
                "label": label,
                "detail": detail,
                "code": code,
                "type": kind,
                "docstring": docstring,
            }
        )
    return serialized


def _query_clangd(code: str, line: int, col: int, filename: str) -> Optional[List[Dict[str, str]]]:
    clangd_bin = shutil.which("clangd")
    if not clangd_bin:
        return None

    with tempfile.TemporaryDirectory() as tmpdir:
        src_path = Path(tmpdir) / os.path.basename(filename or "academy.cpp")
        src_path.write_text(code, encoding="utf-8")
        uri = src_path.as_uri()
        root_uri = Path(tmpdir).as_uri()

        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"processId": os.getpid(), "rootUri": root_uri, "capabilities": {}},
            },
            {"jsonrpc": "2.0", "method": "initialized", "params": {}},
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {
                        "uri": uri,
                        "languageId": "cpp",
                        "version": 1,
                        "text": code,
                    }
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "textDocument/completion",
                "params": {
                    "textDocument": {"uri": uri},
                    "position": {"line": max(0, line - 1), "character": max(0, col)},
                },
            },
            {"jsonrpc": "2.0", "id": 3, "method": "shutdown", "params": None},
            {"jsonrpc": "2.0", "method": "exit"},
        ]

        stdin_bytes = b"".join(_lsp_encode(req) for req in requests)
        proc = subprocess.run(
            [clangd_bin, "--log=error"],
            input=stdin_bytes,
            capture_output=True,
            timeout=5,
            check=False,
        )
        for msg in _lsp_read_messages(proc.stdout):
            if msg.get("id") == 2 and "result" in msg:
                result = msg["result"]
                items = result.get("items", []) if isinstance(result, dict) else (result or [])
                return _serialize_lsp_items(items)
    return None


def _extract_prefix(code: str, line: int, col: int) -> str:
    lines = code.splitlines()
    if line < 1 or line > len(lines):
        return ""
    current_line = lines[line - 1][: max(0, col)]
    match = re.search(r"([A-Za-z_][A-Za-z0-9_:]*)$", current_line)
    return match.group(1) if match else ""


def _fallback_complete(code: str, line: int, col: int) -> List[Dict[str, str]]:
    prefix = _extract_prefix(code, line, col)
    prefix_lower = prefix.lower()
    seen = set()
    results: List[Dict[str, str]] = []

    def add_item(label: str, detail: str, insert_code: str, kind: str, doc: str) -> None:
        if label in seen:
            return
        if prefix_lower and not label.lower().startswith(prefix_lower):
            return
        seen.add(label)
        results.append(
            {
                "label": label[:200],
                "detail": detail[:200],
                "code": insert_code[:200],
                "type": kind[:64],
                "docstring": doc[:1000],
            }
        )

    for label, detail, insert_code, kind, doc in _COMMON_CPP_SYMBOLS:
        add_item(label, detail, insert_code, kind, doc)

    for ident in sorted(set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{1,}\b", code))):
        if ident not in _CPP_KEYWORDS:
            add_item(ident, "identifier", ident, "variable", "")

    for kw in _CPP_KEYWORDS:
        add_item(kw, "keyword", kw, "keyword", "")

    return results


def complete_cpp(
    code: str, line: int, col: int, filename: str = "academy.cpp"
) -> List[Dict[str, str]]:
    """Return C++ autocomplete items serialized to the frontend schema."""
    try:
        lsp_items = _query_clangd(code, line, col, filename)
        if lsp_items is not None:
            return lsp_items
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return _fallback_complete(code, line, col)
