"""Every text-mode file read/write in the package must pin encoding="utf-8".
v1.0.3 died printing an arrow to a cp1252 console; v1.0.4 died decoding
index.html with the cp1252 locale default. Windows is the reason peers get
a working install — keep the whole class extinct."""
import ast
import pathlib

SRC = pathlib.Path(__file__).parents[1] / "src" / "rental_inbox"


def _violations():
    out = []
    for py in sorted(SRC.rglob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = ""
            if isinstance(node.func, ast.Attribute):
                name = node.func.attr
            elif isinstance(node.func, ast.Name):
                name = node.func.id
            if name not in ("read_text", "write_text", "open"):
                continue
            if name == "open":
                # webbrowser.open(url) is a browser launch, not file I/O — the
                # attribute name collides with builtin open() but it takes no
                # encoding kwarg at all. Exclude by receiver name only; do not
                # weaken the encoding rule for real file opens.
                if (
                    isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "webbrowser"
                ):
                    continue
                mode = ""
                if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                    mode = str(node.args[1].value)
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                        mode = str(kw.value.value)
                if "b" in mode:
                    continue
            if not any(kw.arg == "encoding" for kw in node.keywords):
                out.append(f"{py.relative_to(SRC)}:{node.lineno} {name}()")
    return out


def test_all_text_io_pins_utf8():
    assert _violations() == []
