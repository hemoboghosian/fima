"""Compatibility checks for the reviewed 1.0.0 candidate surface."""

import inspect
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType

import pytest

from tools import check_public_api


ROOT = Path(__file__).resolve().parents[1]


def test_candidate_api_and_import_side_effects():
    result = subprocess.run(
        [sys.executable, "-B", "-c",
         "from tools.check_public_api import load_baseline, validate_imports; "
         "validate_imports(load_baseline())"],
        cwd=ROOT, capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stderr


def test_api_reference_lists_every_provider_path():
    reference = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    sections = dict(re.findall(r"^## `(fima\.\w+)`\n(.*?)(?=^## |\Z)", reference, re.M | re.S))
    snapshot = check_public_api.load_baseline()
    assert set(sections) == set(snapshot["modules"])
    documented = {
        f"{module}.{name}"
        for module, section in sections.items()
        for name in re.findall(r"^\| `(\w+)(?:\(|`\s*\|)", section, re.M)
    }
    assert documented == {path for path in check_public_api.public_paths(snapshot)
                          if path.count(".") > 1}


@pytest.fixture
def synthetic_api(monkeypatch):
    root = ModuleType("fima")
    provider = root.Provider = ModuleType("fima.Provider")
    alternate = root.Alternate = ModuleType("fima.Alternate")

    def quote(symbol: str, *, adjusted: bool = False) -> int:
        return 0

    quote.__module__ = provider.__name__
    root.quote = provider.quote = alternate.quote = quote
    provider.__all__ = ["quote"]
    snapshot = {
        "modules": {"fima.Provider": "explicit", "fima.Alternate": "documented"},
        "functions": {
            "fima.Provider.quote": {
                "defined_in": "fima.Provider",
                "root": True,
                "aliases": ["fima.Alternate.quote"],
                "parameters": [
                    ["symbol", "POSITIONAL_OR_KEYWORD"], ["adjusted", "KEYWORD_ONLY", "False"],
                ],
                "annotations": {"symbol": "str", "adjusted": "bool", "return": "int"},
            },
        },
        "exceptions": {},
    }
    modules = {module.__name__: module for module in (root, provider, alternate)}
    monkeypatch.setattr(check_public_api, "import_module", modules.__getitem__)
    check_public_api.validate_api(snapshot)
    return root, snapshot


@pytest.mark.parametrize(("change", "diagnostic"), [
    ("removed function", r"fima callables membership: missing=\['quote'\]"),
    ("unexpected root export", r"fima callables membership: .*unexpected=\['extra'\]"),
    ("unexpected provider export", r"fima.Provider.__all__ membership: .*unexpected=\['extra'\]"),
    ("missing provider alias", r"fima.Alternate.quote: missing supported import"),
    ("wrong provider alias", r"fima.Alternate.quote: alias does not resolve to fima.Provider.quote"),
])
def test_rejects_membership_and_alias_changes(synthetic_api, change, diagnostic):
    root, snapshot = synthetic_api
    if change == "removed function":
        del root.quote
    elif change == "unexpected root export":
        root.extra = root.quote
    elif change == "unexpected provider export":
        root.Provider.extra = root.quote
        root.Provider.__all__.append("extra")
    elif change == "missing provider alias":
        del root.Alternate.quote
    else:
        root.Alternate.quote = lambda: None
    with pytest.raises(AssertionError, match=diagnostic):
        check_public_api.validate_api(snapshot)


@pytest.mark.parametrize(("index", "changes"), [
    (0, {"name": "instrument"}),
    (0, {"default": "ABC"}),
    (1, {"default": True}),
    (0, {"kind": inspect.Parameter.POSITIONAL_ONLY}),
])
def test_rejects_signature_changes(synthetic_api, index, changes):
    root, snapshot = synthetic_api
    signature = inspect.signature(root.quote)
    parameters = list(signature.parameters.values())
    parameters[index] = parameters[index].replace(**changes)
    root.quote.__signature__ = signature.replace(parameters=parameters)
    with pytest.raises(AssertionError, match=r"fima.Provider.quote: parameters expected"):
        check_public_api.validate_api(snapshot)


@pytest.mark.parametrize(("hint", "diagnostic"), [
    (int, "annotations expected"),
    ("MissingType", "unresolved type hint"),
])
def test_rejects_annotation_changes(synthetic_api, hint, diagnostic):
    root, snapshot = synthetic_api
    root.quote.__annotations__["symbol"] = hint
    with pytest.raises(AssertionError, match=f"fima.Provider.quote: {diagnostic}"):
        check_public_api.validate_api(snapshot)
