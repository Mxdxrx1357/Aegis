"""Static checks for strategy code before a sandbox run."""

from __future__ import annotations

import ast

BLOCKED_MODULES = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "pathlib",
    "ctypes",
    "multiprocessing",
    "threading",
    "importlib",
    "builtins",
}
WARN_MODULES = {"requests", "urllib", "http", "pickle", "marshal"}


def check_strategy_code(code: str) -> dict:
    """Parse strategy code and report problems without running it."""
    code = code or ""
    errors: list[dict] = []
    warnings: list[dict] = []
    if not code.strip():
        errors.append({"line": 1, "message": "Strategy code cannot be empty."})
        return {"valid": False, "errors": errors, "warnings": warnings}
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        errors.append(
            {
                "line": exc.lineno or 1,
                "message": f"Syntax error: {exc.msg}",
            }
        )
        return {"valid": False, "errors": errors, "warnings": warnings}

    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        for name in names:
            top = name.split(".")[0]
            line = getattr(node, "lineno", 1)
            if top in BLOCKED_MODULES:
                errors.append(
                    {
                        "line": line,
                        "message": f"Import of '{top}' is not allowed in strategy code.",
                    }
                )
            elif top in WARN_MODULES:
                warnings.append(
                    {
                        "line": line,
                        "message": f"Import of '{top}' may not work in the sandbox.",
                    }
                )
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"eval", "exec", "open", "__import__", "compile"}:
                errors.append(
                    {
                        "line": getattr(node, "lineno", 1),
                        "message": f"Call to '{node.func.id}' is not allowed in strategy code.",
                    }
                )

    functions = {
        node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if "generate_signals" not in functions:
        warnings.append(
            {
                "line": 1,
                "message": "No top-level generate_signals function was found.",
            }
        )
    return {"valid": not errors, "errors": errors, "warnings": warnings}
