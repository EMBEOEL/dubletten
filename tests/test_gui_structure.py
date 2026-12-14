import ast
from pathlib import Path

GUI_PATH = Path(__file__).resolve().parent.parent / "dubletten" / "gui.py"

REQUIRED_WIDGETS = {
    "scan_button", "stop_button", "apply_button", "clear_button", "update_button",
    "delete_button", "review_button", "progress", "progressbar", "paned", "tree",
    "preview_left", "preview_right", "log_text", "path_list",
}


def _methods(tree):
    cls = next(n for n in ast.walk(tree)
               if isinstance(n, ast.ClassDef) and n.name == "DublettenApp")
    return {fn.name: fn for fn in cls.body if isinstance(fn, ast.FunctionDef)}


def test_build_ui_creates_all_widgets():
    tree = ast.parse(GUI_PATH.read_text(encoding="utf-8"))
    methods = _methods(tree)
    assert "_build_ui" in methods
    build = methods["_build_ui"]
    assigned = {
        node.attr
        for stmt in ast.walk(build)
        for node in ast.walk(stmt)
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
    }
    missing = REQUIRED_WIDGETS - assigned
    assert not missing, f"_build_ui legt nicht an: {sorted(missing)}"


def test_callbacks_do_not_build_widgets():
    tree = ast.parse(GUI_PATH.read_text(encoding="utf-8"))
    methods = _methods(tree)
    for name in ("_on_quick_toggle", "_add_path", "_remove_path",
                 "_on_double_click", "_apply_rule"):
        assert name in methods
        build = methods[name]
        assigned = {
            node.attr
            for stmt in ast.walk(build)
            for node in ast.walk(stmt)
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
        }
        overlap = REQUIRED_WIDGETS & assigned
        assert not overlap, f"{name} baut UI-Widgets: {sorted(overlap)}"


def test_quick_toggle_exists_and_is_referenced():
    source = GUI_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    methods = _methods(tree)
    assert "_on_quick_toggle" in methods
    assert "command=self._on_quick_toggle" in source
