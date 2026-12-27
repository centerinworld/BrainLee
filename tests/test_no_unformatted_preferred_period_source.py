"""Guard SQL interpolation for preferred_period_source()."""

import ast
from pathlib import Path


TOKEN = "{preferred_period_source("
ROOT = Path(__file__).resolve().parents[1]


def _python_files():
    for path in ROOT.rglob("*.py"):
        if any(part in {"venv", ".venv", "tests"} for part in path.parts):
            continue
        if path.name == "signal_data_gate.py":
            continue
        yield path


class _UnformattedPreferredPeriodSource(ast.NodeVisitor):
    def __init__(self, path):
        self.path = path
        self.joined_string_depth = 0
        self.matches = []

    def visit_JoinedStr(self, node):
        self.joined_string_depth += 1
        self.generic_visit(node)
        self.joined_string_depth -= 1

    def visit_Constant(self, node):
        if (
            self.joined_string_depth == 0
            and isinstance(node.value, str)
            and TOKEN in node.value
        ):
            self.matches.append(f"{self.path}:{node.lineno}")
        self.generic_visit(node)


def test_preferred_period_source_literals_are_formatted():
    matches = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        visitor = _UnformattedPreferredPeriodSource(path)
        visitor.visit(tree)
        matches.extend(visitor.matches)

    assert matches == [], "Unformatted preferred_period_source SQL: " + ", ".join(matches)
