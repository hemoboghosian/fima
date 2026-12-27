"""Build and validate declared public contents from tracked, cache-free sources.

Run from a Git checkout with ``python tools/check_package.py --output-dir dist``.
Only the standard library and the existing ``build`` frontend are needed.
"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import unquote, urlsplit
import zipfile


ROOT_FILES = {"README.md", "CHANGELOG.md", "LICENSE", "MANIFEST.in", "pyproject.toml"}
EGG_FILES = {"PKG-INFO", "SOURCES.txt", "dependency_links.txt", "requires.txt", "top_level.txt"}
CBI_ARCHIVES = ("cbi_monetary", "cbi_cpi", "cbi_ppi", "cbi_monetary_base", "cbi_quarterly_gdp", "cbi_omo")
WHEEL_METADATA = {"METADATA", "WHEEL", "RECORD", "top_level.txt", "licenses/LICENSE"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tracked_files(root):
    result = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
    return {name for name in result.decode("utf-8").split("\0") if name}


def public_inventory(files, root=None):
    """The docs tree is reserved for public Markdown; runtime is one package."""
    docs = {n for n in files if n.startswith("docs/") and n.endswith(".md")}
    runtime = {n for n in files if n.startswith("fima/") and n.endswith(".py")}
    require(docs and runtime, "No tracked documentation or runtime sources found")
    require("fima/Codal.py" not in runtime, "Private Codal.py must not be tracked as runtime")
    require("fima/_cbi_monetary_hybrid.py" not in runtime,
            "The experimental CBI downloader must not be packaged")
    for name in CBI_ARCHIVES:
        csv_path = f"fima/data/{name}.csv"
        manifest_path = f"fima/data/{name}.json"
        pair = {csv_path, manifest_path}
        if not pair.intersection(files):
            continue
        require(pair.issubset(files) and root is not None,
                f"{name}: CBI archive and provenance manifest required together")
        meta = json.loads((root / manifest_path).read_text(encoding="utf-8"))
        approval = meta.get("RedistributionApproval") or {}
        require(approval.get("Status") == "MaintainerApproved" and bool(approval.get("Reference")),
                "CBI archive has no recorded maintainer approval for bundling")
        digest = hashlib.sha256((root / csv_path).read_bytes()).hexdigest()
        require(meta.get("SHA256") == digest, "CBI archive does not match the provenance manifest checksum")
        runtime.update(pair)
    return docs, runtime


def check_links(root, docs):
    """Check local file destinations in shipped Markdown, without network access.

    Supports inline links/images, reference definitions and HTML href/src links.
    Fragments are left to Markdown renderers; this gate checks file navigation.
    """
    count = 0
    for name in sorted(docs):
        text = (root / name).read_text(encoding="utf-8")
        text = re.sub(r"(?ms)^```.*?^```[^\n]*", "", text)
        targets = re.findall(r"\]\(\s*(<[^>]+>|[^\s)]+)", text)
        targets += re.findall(r"(?m)^\s{0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)", text)
        targets += re.findall(r'''(?:href|src)=["']([^"']+)["']''', text)
        for target in targets:
            parsed = urlsplit(target.strip("<>"))
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            destination = (root / name).parent / unquote(parsed.path)
            require(destination.resolve().is_relative_to(root.resolve()),
                    f"Documentation link escapes archive: {name}: {target}")
            require(destination.is_file(), f"Broken offline link: {name}: {target}")
            count += 1
    return count


def sdist_contents(archive):
    with tarfile.open(archive, "r:gz") as package:
        members = package.getmembers()
        roots = {PurePosixPath(m.name).parts[0] for m in members}
        require(len(roots) == 1, "sdist must have one root directory")
        contents = {}
        for member in members:
            path = PurePosixPath(member.name)
            require(not path.is_absolute() and ".." not in path.parts,
                    f"Unsafe archive member: {member.name}")
            require(member.isdir() or member.isfile(), f"Unexpected archive member: {member.name}")
            if member.isfile():
                name = str(PurePosixPath(*path.parts[1:]))
                require(name not in contents, f"Duplicate archive member: {name}")
                contents[name] = package.extractfile(member).read()
        return contents


def check_sdist(archive, source, docs, runtime, extracted):
    contents = sdist_contents(archive)
    required = ROOT_FILES | docs | runtime
    missing = required - contents.keys()
    require(not missing, f"Missing required sdist files: {sorted(missing)}")
    allowed = required | {"PKG-INFO", "setup.cfg"} | {f"fima.egg-info/{n}" for n in EGG_FILES}
    require(not contents.keys() - allowed,
            f"Unexpected sdist files: {sorted(contents.keys() - allowed)}")
    for name in sorted(required):
        require(contents[name] == (source / name).read_bytes(), f"Changed sdist bytes: {name}")
    # Extract only validated regular files; never follow archive links.
    for name, data in contents.items():
        path = extracted / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    count = check_links(extracted, docs | {"README.md", "CHANGELOG.md"})
    print(f"sdist: {len(contents)} files; {len(docs)} guides and {len(runtime)} runtime "
          f"sources byte-identical; {count} offline file links resolved")
    return contents


def check_wheel(archive, source, runtime):
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        require(len(names) == len(set(names)), "Duplicate wheel members")
        metadata_roots = {n.split("/")[0] for n in names if ".dist-info/" in n}
        require(len(metadata_roots) == 1, "Expected one wheel metadata directory")
        metadata = metadata_roots.pop()
        expected = runtime | {f"{metadata}/{n}" for n in WHEEL_METADATA}
        require(set(names) == expected,
                f"Wheel inventory mismatch: missing={sorted(expected - set(names))}, "
                f"unexpected={sorted(set(names) - expected)}")
        for name in runtime:
            require(package.read(name) == (source / name).read_bytes(), f"Changed wheel bytes: {name}")
        require(package.read(f"{metadata}/licenses/LICENSE") == (source / "LICENSE").read_bytes(),
                "Changed wheel license bytes")
    print(f"wheel: {len(names)} files, {archive.stat().st_size} bytes; runtime byte-identical; no docs/extras")


def build(source, output, no_isolation=False, wheel_only=False):
    command = [sys.executable, "-m", "build", "--outdir", str(output)]
    if no_isolation:
        command.append("--no-isolation")
    if wheel_only:
        command.append("--wheel")
    subprocess.run([*command, str(source)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("dist"))
    parser.add_argument("--no-isolation", action="store_true", help="Use preinstalled build requirements")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = args.output_dir.resolve()
    require(not output.exists() or not any(output.iterdir()), "Output directory must be empty")
    files = tracked_files(root)
    docs, runtime = public_inventory(files, root)
    with tempfile.TemporaryDirectory(prefix="fima-package-") as temporary:
        work = Path(temporary)
        source = work / "source"
        # A complete tracked snapshot exercises the manifest's exclusions too.
        # Git's inventory supplies no ignored egg-info/build outputs/local extras.
        for name in files:
            destination = source / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, destination)
        print("Required public guides:", ", ".join(sorted(docs)), flush=True)
        artifacts = work / "artifacts"
        build(source, artifacts, args.no_isolation)
        sdist, = artifacts.glob("*.tar.gz")
        wheel, = artifacts.glob("*.whl")
        extracted = work / "extracted"
        check_sdist(sdist, source, docs, runtime, extracted)
        check_wheel(wheel, source, runtime)
        # A standalone sdist must also build the same complete runtime package.
        rebuilt = work / "rebuilt"
        build(extracted, rebuilt, args.no_isolation, wheel_only=True)
        rebuilt_wheel, = rebuilt.glob("*.whl")
        check_wheel(rebuilt_wheel, source, runtime)
        output.mkdir(parents=True, exist_ok=True)
        for artifact in (sdist, wheel):
            shutil.copyfile(artifact, output / artifact.name)
    print(f"Validated clean artifacts saved in {output}")


if __name__ == "__main__":
    main()
