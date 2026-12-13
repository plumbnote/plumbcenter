"""The packaged app has no console, so every console program it runs must hide its window."""
import ast
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "plumbcenter"


def test_every_subprocess_call_hides_its_window():
    missing = []
    for path in PKG.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
                    and node.func.attr in {"run", "Popen", "call", "check_call", "check_output"}):
                kw = {k.arg for k in node.keywords}
                star = [k.value for k in node.keywords if k.arg is None]
                ok = "creationflags" in kw or any(isinstance(s, ast.Name) and s.id in {"NO_WINDOW", "detach"} for s in star)
                posix_only = any(isinstance(a, ast.List) and a.elts and getattr(a.elts[0], "value", None) == "ps"
                                 for a in node.args)
                if not ok and not posix_only:
                    missing.append(f"{path.relative_to(PKG)}:{node.lineno}")
    assert not missing, f"subprocess calls without NO_WINDOW: {missing}"
