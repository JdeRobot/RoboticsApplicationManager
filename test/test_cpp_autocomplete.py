import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


def _import_cpp_autocomplete():
    with patch.dict(sys.modules, {"rest_framework": MagicMock()}):
        from robotics_application_manager.manager.editor import cpp_autocomplete

    return cpp_autocomplete


def test_is_cpp_request():
    mod = _import_cpp_autocomplete()
    assert mod.is_cpp_request({"language": "cpp"}) is True
    assert mod.is_cpp_request({"language": "C++"}) is True
    assert mod.is_cpp_request({"filename": "academy.cpp"}) is True
    assert mod.is_cpp_request({"filename": "node.hpp"}) is True
    assert mod.is_cpp_request({"language": "python", "filename": "academy.py"}) is False


def test_fallback_complete_filters_by_prefix_and_includes_buffer_symbols():
    mod = _import_cpp_autocomplete()
    code = "int myCustomSpeed = 10;\nHAL::set"
    with patch("shutil.which", return_value=None):
        results = mod.complete_cpp(code, line=2, col=8)

    labels = [item["label"] for item in results]
    assert "HAL::setV" in labels
    assert "HAL::setW" in labels
    assert all(label.lower().startswith("hal::set") for label in labels)


def test_complete_cpp_parses_clangd_lsp_response():
    mod = _import_cpp_autocomplete()
    lsp_payload = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {
                "items": [
                    {
                        "label": "push_back",
                        "kind": 2,
                        "detail": "void push_back(const int &)",
                        "insertText": "push_back(",
                        "documentation": {"kind": "plaintext", "value": "Append element"},
                    }
                ]
            },
        }
    ).encode("utf-8")
    framed = f"Content-Length: {len(lsp_payload)}\r\n\r\n".encode("ascii") + lsp_payload

    with patch("shutil.which", return_value="/usr/bin/clangd"), patch(
        "subprocess.run", return_value=SimpleNamespace(stdout=framed, returncode=0)
    ):
        results = mod.complete_cpp("std::vector<int> v;\nv.push", line=2, col=6)

    assert results == [
        {
            "label": "push_back",
            "detail": "void push_back(const int &)",
            "code": "push_back(",
            "type": "method",
            "docstring": "Append element",
        }
    ]
