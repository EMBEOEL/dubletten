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
    for name in ("_add_path", "_remove_path",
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


def test_mode_radios_exist_and_are_referenced():
    source = GUI_PATH.read_text(encoding="utf-8")
    assert 'value="exact"' in source
    assert 'value="visual"' in source
    assert 'value="both"' in source
    assert "var_mode = tk.StringVar" in source


def test_delete_worker_posts_groups_with_cancelled_flag():
    source = GUI_PATH.read_text(encoding="utf-8")
    assert '("__groups__", (groups, cancelled))' in source
    assert '("__groups__", groups)' not in source


def test_groups_handler_tolerates_bare_list_payload():
    source = GUI_PATH.read_text(encoding="utf-8")
    assert "isinstance(payload, tuple) and len(payload) == 2" in source


def test_compare_view_toggles_between_strip_and_full_size():
    source = GUI_PATH.read_text(encoding="utf-8")
    assert "compare_back_button" in source
    assert "_show_strip_view" in source
    assert 'command=self._show_strip_view' in source
