"""Structural guards for the layering rules in AGENTS.md.

The whole testing strategy depends on the model and utility layers being
importable with no Qt installed. These tests enforce that, so a stray
`from PyQt6...` in the model layer fails the suite instead of quietly making
half the tests unrunnable.
"""

from __future__ import annotations

import ast
import importlib
import pathlib
import sys

import pytest

MODEL_MODULES = [
    "model.cell",
    "model.world",
    "model.rules",
    "model.rule_macro",
    "model.rule_parser",
    "model.heat_range",
    "model.presets",
    "model.ants",
    "model.visitors",
    "model.stats",
    "model.langton_model",
    "utility.observer",
    "utility.palette",
    # The colour wheel's geometry lives in utility precisely so this guard
    # covers it: the widget must stay a thin skin over Qt-free maths.
    "utility.hsv_wheel",
    # Same reason for the swatch keys: the legend, the picker and the controller
    # all pass them around, and none of them should be needed to test them.
    "utility.color_keys",
]


@pytest.mark.parametrize("module_name", MODEL_MODULES)
def test_model_layer_imports(module_name):
    assert importlib.import_module(module_name) is not None


@pytest.mark.parametrize("module_name", MODEL_MODULES)
def test_model_layer_never_imports_qt(module_name):
    """No Qt imports in the model or utility layers -- the core design rule.

    Checked via AST rather than by grepping the text, so a docstring that
    mentions PyQt (several do) does not trip the guard.
    """
    importlib.import_module(module_name)
    source = sys.modules[module_name].__file__
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=source)

    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        offenders.extend(n for n in names if n.split(".")[0] in {"PyQt6", "PyQt5", "PySide6"})

    assert not offenders, f"{module_name} must stay Qt-free, imports {offenders}"


def test_layers_are_importable_bare_from_one_root():
    """`./src` is the single source root, so imports stay bare.

    The GUI half of this project once sat in a separate `./src` *package* with its
    own `src.models` namespace, so the same idea had two spellings (`model.rules`
    vs `src.models.turn_rule`) and nothing kept them honest. Pinning the bare
    names here is what makes that regression loud: a stray root-prefixed import
    fails on collection, not in production.
    """
    import model
    import utility

    assert model.__name__ == "model"
    assert utility.__name__ == "utility"


def test_no_file_anywhere_imports_a_root_prefixed_module():
    """Guard the layout: no import may carry a source-root prefix.

    `src/` is a source root, not a package -- but Python 3 treats any
    directory on sys.path as a namespace package, so `src.model.world` *would*
    quietly resolve whenever the repo root happens to be on the path, reviving
    the two-spellings-of-one-idea problem this guard exists to prevent.

    Checked via AST over the whole source tree, so the guard covers the GUI
    layers too -- test_layers_are_importable_bare_from_one_root only proves the
    model half resolves, and a GUI file could quietly keep the old spelling.
    """
    root = pathlib.Path(__file__).resolve().parent.parent  # ./src
    offenders: list[str] = []
    for source in root.rglob("*.py"):
        if "__pycache__" in source.parts:
            continue
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module or ""]
            else:
                continue
            offenders.extend(
                f"{source.name}: {name}" for name in names if name.split(".")[0] == "src"
            )

    assert not offenders, f"root-prefixed imports found in {offenders}"


def test_registries_stay_mutually_consistent():
    """Adding a 5th ant type requires updating every table; this catches a miss."""
    from model.ants import ANT_TYPES
    from model.rules import DEFAULT_RULE_STRINGS, GRAMMARS
    from model.visitors import VISITOR_TYPES

    assert set(GRAMMARS) == set(VISITOR_TYPES) == set(DEFAULT_RULE_STRINGS)
    assert len(ANT_TYPES) == len(VISITOR_TYPES)

    for _visitor_name, visitor_type in VISITOR_TYPES.items():
        assert visitor_type.ANT_TYPE.__name__ in ANT_TYPES
        # The ant type named by a visitor must be the one its visit method
        # accepts, otherwise the incompatibility guard would fire on the
        # valid pair.
        method_name = "visit_" + visitor_type.ANT_TYPE.__name__
        assert hasattr(visitor_type, method_name)


def test_one_rule_object_per_symbol_program_wide():
    """Design decision: exactly one shared Rule per symbol, referenced everywhere.

    The count is pinned so a new symbol has to be registered rather than conjured
    up at a call site -- adding N (stay) means one new RULE_BY_SYMBOL entry and
    nothing else, and every grammar's symbols must stay a subset of the registry.
    """
    from model.rule_parser import parse_rule_string
    from model.rules import GRAMMARS, RULE_BY_SYMBOL

    assert len(RULE_BY_SYMBOL) == 5
    for grammar in GRAMMARS.values():
        assert grammar.symbol_set <= frozenset(RULE_BY_SYMBOL)
    rules = parse_rule_string("LLLL", "ColorAntHeadVisitor")
    assert all(rule is RULE_BY_SYMBOL["L"] for rule in rules)
    assert len({id(rule) for rule in rules}) == 1
