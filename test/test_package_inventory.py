"""Negative controls for the clean-artifact gate (no build/network needed)."""

import importlib.util
from pathlib import Path
import tarfile
import io
import zipfile

import pytest


spec = importlib.util.spec_from_file_location(
    "check_package", Path(__file__).resolve().parents[1] / "tools/check_package.py"
)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    contents = {n: b"public\n" for n in gate.ROOT_FILES}
    contents.update({"docs/current.md": b"[Next](nested/future.md)\n",
                     "docs/nested/future.md": b"[Home](../../README.md)\n",
                     "fima/__init__.py": b"# runtime\n"})
    for name, data in contents.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root, contents


def archive(tmp_path, contents):
    path = tmp_path / "fima.tar.gz"
    with tarfile.open(path, "w:gz") as package:
        for name, data in contents.items():
            member = tarfile.TarInfo("fima-0.23.0/" + name)
            member.size = len(data)
            package.addfile(member, io.BytesIO(data))
    return path


def validate(tmp_path, source, contents):
    root, original = source
    docs, runtime = gate.public_inventory(original)
    return gate.check_sdist(archive(tmp_path, contents), root, docs, runtime,
                            tmp_path / "extracted")


def test_complete_inventory_and_future_nested_guide(tmp_path, source):
    validate(tmp_path, source, source[1])


@pytest.mark.parametrize("name", ["docs/current.md", "docs/nested/future.md", "fima/__init__.py"])
def test_missing_required_member_fails(tmp_path, source, name):
    contents = dict(source[1])
    del contents[name]
    with pytest.raises(ValueError, match="Missing required sdist files"):
        validate(tmp_path, source, contents)


@pytest.mark.parametrize("name", ["docs/current.md", "fima/__init__.py", "README.md"])
def test_changed_bytes_fail(tmp_path, source, name):
    contents = dict(source[1], **{name: b"changed"})
    with pytest.raises(ValueError, match="Changed sdist bytes"):
        validate(tmp_path, source, contents)


@pytest.mark.parametrize("name", ["fima/Codal.py", "unreleased/private.md", "test/test_x.py",
                                      "fima/__pycache__/x.pyc", "build/output", "tools/check_package.py",
                                      "docs/local.txt", "docs/untracked.md"])
def test_forbidden_or_undeclared_extras_fail(tmp_path, source, name):
    contents = dict(source[1], **{name: b"extra"})
    with pytest.raises(ValueError, match="Unexpected sdist files"):
        validate(tmp_path, source, contents)


@pytest.mark.parametrize("link", ["[bad](missing.md)", "[bad][ref]\n\n[ref]: missing.md",
                                      '<a href="missing.md">bad</a>', "[bad](../../../outside.md)"])
def test_broken_offline_links_fail(tmp_path, source, link):
    root, contents = source
    contents["docs/current.md"] = link.encode()
    (root / "docs/current.md").write_bytes(contents["docs/current.md"])
    with pytest.raises(ValueError, match="Broken offline link|escapes archive"):
        validate(tmp_path, source, contents)


def test_wheel_inventory_and_source_bytes(tmp_path, source):
    root, contents = source
    _, runtime = gate.public_inventory(contents)
    wheel = tmp_path / "fima.whl"
    metadata = {f"fima-0.23.0.dist-info/{n}": b"metadata" for n in gate.WHEEL_METADATA}
    metadata["fima-0.23.0.dist-info/licenses/LICENSE"] = contents["LICENSE"]

    def write(extra=None):
        with zipfile.ZipFile(wheel, "w") as package:
            for name, data in {**metadata, **{n: contents[n] for n in runtime}, **(extra or {})}.items():
                package.writestr(name, data)

    write()
    gate.check_wheel(wheel, root, runtime)
    write({"docs/current.md": contents["docs/current.md"]})
    with pytest.raises(ValueError, match="Wheel inventory mismatch"):
        gate.check_wheel(wheel, root, runtime)
    write({"fima/__init__.py": b"changed"})
    with pytest.raises(ValueError, match="Changed wheel bytes"):
        gate.check_wheel(wheel, root, runtime)


@pytest.mark.parametrize("name", [
    "cbi_monetary", "cbi_cpi", "cbi_ppi", "cbi_monetary_base", "cbi_quarterly_gdp", "cbi_omo",
])
def test_cbi_archive_requires_pair_permission_and_checksum(source, name):
    import hashlib
    import json

    root, original = source
    csv_path = f"fima/data/{name}.csv"
    manifest = f"fima/data/{name}.json"
    files = set(original) | {csv_path}
    with pytest.raises(ValueError, match="required together"):
        gate.public_inventory(files, root)
    files.add(manifest)
    (root / csv_path).parent.mkdir(exist_ok=True)
    (root / csv_path).write_bytes(b"synthetic test data\n")
    (root / manifest).write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="no recorded maintainer approval"):
        gate.public_inventory(files, root)
    meta = {"RedistributionApproval": {"Status": "MaintainerApproved", "Reference": "synthetic testing only"}}
    (root / manifest).write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        gate.public_inventory(files, root)
    meta["SHA256"] = hashlib.sha256((root / csv_path).read_bytes()).hexdigest()
    (root / manifest).write_text(json.dumps(meta), encoding="utf-8")
    _, runtime = gate.public_inventory(files, root)
    assert {csv_path, manifest} <= runtime



def test_experimental_cbi_module_cannot_be_packaged(source):
    root, original = source
    with pytest.raises(ValueError, match="experimental CBI downloader"):
        gate.public_inventory(set(original) | {"fima/_cbi_monetary_hybrid.py"}, root)
