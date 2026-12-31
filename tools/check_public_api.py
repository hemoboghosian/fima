"""Verify the current fima compatibility baseline against an installed wheel."""

import argparse
import builtins
from contextlib import ExitStack
import csv
import hashlib
import http.client
from importlib import import_module, metadata, resources, util
import inspect
import json
from pathlib import Path
import socket
import ssl
import sys
import sysconfig
from types import ModuleType, UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints
from unittest.mock import patch


BASELINE = Path(__file__).resolve().parents[1] / "test" / "fixtures" / "public_api_180.json"
UNRELEASED = BASELINE.with_name("public_api_unreleased.json")


def load_baseline():
    snapshot = json.loads(BASELINE.read_text(encoding="utf-8"))
    additions = json.loads(UNRELEASED.read_text(encoding="utf-8"))
    functions = snapshot["functions"]
    require(not functions.keys() & additions.keys(), "Unreleased additions overlap the published baseline")
    functions.update(additions)
    return snapshot


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_membership(scope, actual, expected):
    require(actual == expected,
            f"{scope} membership: missing={sorted(expected - actual)}, "
            f"unexpected={sorted(actual - expected)}")


def literal_repr(value):
    # Keep tuples distinct from lists and booleans distinct from integers.
    if type(value) is tuple:
        items = ", ".join(literal_repr(item) for item in value)
        return f"({items}{',' if len(value) == 1 else ''})"
    require(type(value) in (type(None), bool, int, float, str),
            f"Unsupported API literal type: {type(value).__name__}")
    return repr(value)


def parameter_contract(function):
    parameters = []
    for parameter in inspect.signature(function).parameters.values():
        entry = [parameter.name, parameter.kind.name]
        if parameter.default is not inspect.Parameter.empty:
            entry.append(literal_repr(parameter.default))
        parameters.append(entry)
    return parameters


def annotation_name(annotation):
    from pandas import DataFrame, Series

    if annotation is DataFrame:
        return "pandas.DataFrame"
    if annotation is Series:
        return "pandas.Series"
    if annotation is type(None):
        return "None"
    if annotation is Ellipsis:
        return "..."
    if annotation is Any:
        return "typing.Any"
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in (Union, UnionType):
        return " | ".join(sorted(annotation_name(member) for member in args))
    if origin is Literal:
        return f"Literal[{', '.join(literal_repr(value) for value in args)}]"
    if origin is not None:
        return f"{annotation_name(origin)}[{', '.join(annotation_name(arg) for arg in args)}]"
    if annotation.__module__ == "builtins":
        return annotation.__qualname__
    return f"{annotation.__module__}.{annotation.__qualname__}"


def annotation_contract(function):
    return {name: annotation_name(hint)
            for name, hint in get_type_hints(function, include_extras=True).items()}


def public_paths(snapshot):
    """Map all supported dotted symbol paths to their canonical provider paths."""
    paths = {}
    for canonical, contract in snapshot["functions"].items():
        paths[canonical] = canonical
        if contract["root"]:
            paths["fima." + canonical.rsplit(".", 1)[1]] = canonical
        for alias in contract.get("aliases", []):
            paths[alias] = canonical
    paths.update({path: path for path in snapshot["exceptions"]})
    return paths


def validate_api(snapshot):
    modules = {name: import_module(name) for name in ["fima", *snapshot["modules"]]}
    paths = public_paths(snapshot)
    expected_names = {name: set() for name in modules}
    for path in paths:
        module_name, name = path.rsplit(".", 1)
        expected_names[module_name].add(name)

    root = modules["fima"]
    check_membership("fima callables",
                     {name for name, obj in vars(root).items()
                      if not name.startswith("_") and callable(obj)}, expected_names["fima"])
    check_membership("fima provider modules",
                     {name for name, obj in vars(root).items()
                      if not name.startswith("_") and isinstance(obj, ModuleType)
                      and obj.__name__.startswith("fima.")},
                     {name.rsplit(".", 1)[1] for name in snapshot["modules"]})
    for name, export_style in snapshot["modules"].items():
        module = modules[name]
        require(getattr(root, name.rsplit(".", 1)[1]) is module,
                f"{name}: provider module identity differs")
        # Older providers use an explicit documentation boundary. Check their
        # own definitions without treating imported implementation aids as exports.
        if export_style == "explicit" or hasattr(module, "__all__"):
            check_membership(f"{name}.__all__", set(getattr(module, "__all__", ())),
                             expected_names[name])
        else:
            local = {symbol for symbol, obj in vars(module).items()
                     if not symbol.startswith("_") and callable(obj)
                     and getattr(obj, "__module__", None) == name}
            expected_local = {symbol for symbol in expected_names[name]
                              if snapshot["functions"].get(f"{name}.{symbol}", {}).get("defined_in") == name
                              or f"{name}.{symbol}" in snapshot["exceptions"]}
            check_membership(f"{name} local public definitions", local, expected_local)

    objects = {}
    for path in paths:
        module_name, name = path.rsplit(".", 1)
        require(hasattr(modules[module_name], name), f"{path}: missing supported import")
        objects[path] = getattr(modules[module_name], name)
    for path, canonical in paths.items():
        require(objects[path] is objects[canonical], f"{path}: alias does not resolve to {canonical}")

    for path, contract in snapshot["functions"].items():
        function = objects[path]
        require(inspect.isfunction(function), f"{path}: expected a function")
        require(function.__module__ == contract["defined_in"],
                f"{path}: defining module expected {contract['defined_in']}, got {function.__module__}")
        parameters = parameter_contract(function)
        require(parameters == contract["parameters"],
                f"{path}: parameters expected {contract['parameters']!r}, got {parameters!r}")
        try:
            annotations = annotation_contract(function)
        except NameError as error:
            raise AssertionError(f"{path}: unresolved type hint: {error}") from error
        require(annotations == contract["annotations"],
                f"{path}: annotations expected {contract['annotations']!r}, got {annotations!r}")

    for path, base_name in snapshot["exceptions"].items():
        exception = objects[path]
        base = getattr(builtins, base_name.removeprefix("builtins."))
        require(isinstance(exception, type) and issubclass(exception, base)
                and f"{exception.__module__}.{exception.__name__}" == path,
                f"{path}: expected an exception derived from {base_name}")
    return root


def validate_imports(snapshot):
    """Run in a fresh interpreter to check first-import HTTP, DNS and SSL state."""
    import requests
    import urllib3.util
    import urllib3.util.ssl_

    require("fima" not in sys.modules, "Import checks require a fresh fima interpreter")
    watched = [
        (ssl, "SSLContext"),
        (ssl, "_create_default_https_context"),
        (urllib3.util, "SSLContext"),
        (urllib3.util.ssl_, "SSLContext"),
        (requests.adapters, "_preloaded_ssl_context"),
    ]
    originals = [getattr(module, name, None) for module, name in watched]
    blocked = [
        (requests.Session, "request"), (requests.Session, "send"),
        (http.client.HTTPConnection, "request"),
        (socket.socket, "connect"), (socket.socket, "connect_ex"),
        (socket, "getaddrinfo"), (socket, "getnameinfo"), (socket, "gethostbyaddr"),
        (socket, "gethostbyname"), (socket, "gethostbyname_ex"),
    ]
    with ExitStack() as stack:
        probes = []
        for owner, name in blocked:
            label = f"{owner.__name__}.{name}"
            probe = stack.enter_context(patch.object(
                owner, name, side_effect=AssertionError(f"{label} called during public API imports")))
            probes.append((label, probe))
        root = validate_api(snapshot)
        for label, probe in probes:
            require(not probe.called, f"{label} called during public API imports")
    for (module, name), original in zip(watched, originals):
        require(getattr(module, name, None) is original, f"{module.__name__}.{name} was replaced")
    return root


def validate_wheel(root, expected_version):
    installed = metadata.distribution("fima")
    imported = Path(root.__file__).resolve()
    site_packages = Path(sysconfig.get_path("purelib")).resolve()
    require(imported.is_relative_to(site_packages)
            and imported == Path(installed.locate_file("fima/__init__.py")).resolve(),
            f"Expected fima from installed wheel in {site_packages}, imported {imported}")
    require(installed.version == expected_version,
            f"Expected fima {expected_version}, installed {installed.version}")
    for field, expected in {
        "Name": "fima",
        "Requires-Python": ">=3.10",
        "License-Expression": "MIT",
    }.items():
        actual = installed.metadata[field]
        require(actual == expected, f"{field}: expected {expected!r}, got {actual!r}")
    development_status = [value for value in installed.metadata.get_all("Classifier", [])
                          if value.startswith("Development Status ::")]
    require(development_status == ["Development Status :: 5 - Production/Stable"],
            f"Unexpected development status: {development_status!r}")


def _read_cbi_offline(function, *args):
    import requests

    with ExitStack() as stack:
        for obj, field in ((requests.Session, "request"), (socket.socket, "connect"),
                           (socket.socket, "connect_ex"), (socket, "getaddrinfo")):
            stack.enter_context(patch.object(obj, field, side_effect=AssertionError(
                "The installed CBI archive must not access the network")))
        return function(*args)


def _validate_cbi_filtered_slice(function, full):
    expected = full.iloc[1:-1].reset_index(drop=True)
    periods = expected.iloc[:, 0].tolist()
    start, end = periods[0], periods[-1]
    actual = _read_cbi_offline(function, start, end)
    require(actual.equals(expected), f"Unexpected filtered data from {function.__name__}")
    require((actual.attrs["RequestedStart"], actual.attrs["RequestedEnd"]) == (start, end)
            and (actual.attrs["CoverageStart"], actual.attrs["CoverageEnd"]) == (start, end)
            and actual.attrs["Provenance"] == {p: full.attrs["Provenance"][p] for p in periods},
            f"Unexpected filtered coverage or provenance from {function.__name__}")


def validate_cbi_archive(root, expected, *, monetary_base=False):
    """Call the installed no-argument API with HTTP and networking blocked."""
    require(util.find_spec("fima._cbi_monetary_hybrid") is None,
            "The experimental CBI downloader was installed")
    function = root.CBI.get_cbi_monetary_base if monetary_base else root.CBI.get_cbi_monetary_aggregates
    filename = "cbi_monetary_base.csv" if monetary_base else "cbi_monetary.csv"
    path = resources.files("fima").joinpath("data", filename)
    df = _read_cbi_offline(function)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected["csv_sha256"], "Unexpected bundled CBI CSV")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    rows = list(reader)
    require(len(df) == len(rows) == expected["row_count"], "Unexpected CBI monetary row count")
    require(df.columns.tolist() == reader.fieldnames and
            df["JalaliMonth"].tolist() == [row["JalaliMonth"] for row in rows],
            "Installed CBI dates or columns do not match the shipped snapshot")
    for stock in df.columns[1:]:
        require(df[stock].tolist() == [float(row[stock]) for row in rows],
                f"Installed CBI {stock} does not match the shipped snapshot")
    require(df.attrs["Unit"] == "TrillionRials" and df.attrs["SourceMode"] == "HistoricalArchive"
            and df.attrs["CoverageStart"] == expected["coverage_start"]
            and df.attrs["CoverageEnd"] == expected["coverage_end"],
            "Unexpected installed CBI unit or coverage")
    require(list(df.attrs["Provenance"]) == df["JalaliMonth"].tolist() and df.attrs["UpdateStatus"] == "NotChecked",
            "Installed CBI provenance or offline status is missing")
    if monetary_base:
        require(df.attrs["MissingPeriods"] == expected["missing_periods"] and not df.attrs["CoverageComplete"]
                and df.attrs["ArchiveSHA256"] == expected["csv_sha256"],
                "Unexpected installed CBI monetary base gaps or checksum")
    _validate_cbi_filtered_slice(function, df)
    print(f"Verified all {len(df)} bundled CBI {'monetary base' if monetary_base else 'monetary'} observations offline "
          f"through {df.attrs['CoverageEnd']}")


def validate_cbi_price_indices(root, expected_indices):
    """Check every installed price level and rate, including missing cells."""
    data = resources.files("fima").joinpath("data")
    for kind, expected in expected_indices.items():
        function = getattr(root.CBI, f"get_cbi_{kind}")
        df = _read_cbi_offline(function)
        raw = data.joinpath(f"cbi_{kind}.csv").read_bytes()
        reader = csv.DictReader(raw.decode("utf-8").splitlines())
        rows = list(reader)
        require(hashlib.sha256(raw).hexdigest() == expected["csv_sha256"], f"Unexpected CBI {kind} CSV")
        require(len(df) == len(rows) == expected["row_count"], f"Unexpected CBI {kind} row count")
        require(df.columns.tolist() == reader.fieldnames and
                df["JalaliMonth"].tolist() == [row["JalaliMonth"] for row in rows],
                f"Installed CBI {kind} periods or fields differ from the shipped snapshot")
        for field in df.columns[1:]:
            actual = df[field].astype(object).where(df[field].notna(), None).tolist()
            require(actual == [float(row[field]) if row[field] else None for row in rows],
                    f"Installed CBI {kind} {field} differs from the shipped snapshot")
        require(df.attrs["BaseYear"] == 1400 and df.attrs["BaseValue"] == 100
                and df.attrs["Unit"] == "IndexPoints" and df.attrs["RateUnit"] == "Percent"
                and df.attrs["SourceMode"] == "HistoricalArchive"
                and df.attrs["CoverageStart"] == expected["coverage_start"]
                and df.attrs["CoverageEnd"] == expected["coverage_end"]
                and df.attrs["CoverageComplete"] and df.attrs["ArchiveSHA256"] == expected["csv_sha256"]
                and list(df.attrs["Provenance"]) == df["JalaliMonth"].tolist(),
                f"Unexpected installed CBI {kind} coverage, provenance or base year")
        _validate_cbi_filtered_slice(function, df)
        print(f"Verified all {len(df)} bundled CBI {kind.upper()} observations offline through {df.attrs['CoverageEnd']}")


def validate_cbi_quarterly_gdp(root, expected):
    """Compare every installed GDP amount with the bundled verified table offline."""
    df = _read_cbi_offline(root.CBI.get_cbi_quarterly_gdp)
    raw = resources.files("fima").joinpath("data", "cbi_quarterly_gdp.csv").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected["csv_sha256"], "Unexpected bundled CBI GDP CSV")
    reader = csv.reader(raw.decode("utf-8").splitlines())
    require(df.columns.tolist() == next(reader), "Unexpected installed CBI GDP columns")
    rows = [(row[0], *(int(value) for value in row[1:])) for row in reader]
    require(len(df) == len(rows) == expected["row_count"], "Unexpected installed CBI GDP row count")
    require(list(df.itertuples(index=False, name=None)) == rows, "Unexpected installed CBI GDP values")
    require(df.dtypes.astype(str).tolist() == ["string", *["int64"] * (len(df.columns) - 1)],
            "Unexpected installed CBI GDP types")
    attrs = df.attrs
    require(attrs["CoverageStart"] == expected["coverage_start"] and attrs["CoverageEnd"] == expected["coverage_end"]
            and attrs["CoverageComplete"] and not attrs["MissingPeriods"]
            and list(attrs["Provenance"]) == df["JalaliQuarter"].tolist()
            and attrs["ArchiveSHA256"] == expected["csv_sha256"],
            "Unexpected installed CBI GDP coverage or provenance")
    require(attrs["Unit"] == "BillionRials" and attrs["Frequency"] == "quarterly"
            and attrs["ValuationBasis"] == "BasicPrices" and attrs["RealBaseYear"] == 1400
            and attrs["SeasonallyAdjusted"] is False and attrs["SourceMode"] == "HistoricalArchive",
            "Unexpected installed CBI GDP methodology")
    _validate_cbi_filtered_slice(root.CBI.get_cbi_quarterly_gdp, df)
    print(f"Verified all {len(df)} bundled CBI quarterly GDP observations offline through {attrs['CoverageEnd']}")


def validate_cbi_omo(root, expected):
    """Compare every installed auction field with the verified offline archive."""
    df = _read_cbi_offline(root.CBI.get_cbi_open_market_operations)
    raw = resources.files("fima").joinpath("data", "cbi_omo.csv").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected["csv_sha256"], "Unexpected bundled CBI OMO CSV")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    rows = list(reader)
    require(df.columns.tolist() == [reader.fieldnames[0], "GregorianDate", *reader.fieldnames[1:]]
            and len(df) == len(rows) == expected["row_count"], "Unexpected installed CBI OMO schema or row count")
    for column in reader.fieldnames:
        actual = df[column].astype(object).where(df[column].notna(), None).tolist()
        if column in ("JalaliDate", "JalaliCatalogDate", "OperationType"):
            values = [row[column] for row in rows]
        else:
            values = [float(row[column]) if row[column] else None for row in rows]
        require(actual == values, f"Unexpected installed CBI OMO {column} values")
    attrs = df.attrs
    require(attrs["Unit"] == "TrillionRials" and attrs["RateUnit"] == "PercentagePoints"
            and attrs["Frequency"] == "Auction" and attrs["SourceMode"] == "HistoricalArchive"
            and attrs["CoverageStart"] == expected["coverage_start"] and attrs["CoverageEnd"] == expected["coverage_end"]
            and attrs["ArchiveSHA256"] == expected["csv_sha256"]
            and attrs["CoverageComplete"] and not attrs["MissingAuctionNumbers"]
            and list(attrs["Provenance"]) == df["JalaliDate"].tolist(),
            "Unexpected installed CBI OMO coverage, units or provenance")
    _validate_cbi_filtered_slice(root.CBI.get_cbi_open_market_operations, df)
    print(f"Verified all {len(df)} bundled CBI open market operations offline through {attrs['CoverageEnd']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel-version", required=True, help="Expected installed distribution version")
    args = parser.parse_args()
    snapshot = load_baseline()
    require(snapshot["api_version"] == args.wheel_version,
            f"API baseline {snapshot['api_version']} does not match wheel version {args.wheel_version}")
    root = validate_imports(snapshot)
    validate_wheel(root, args.wheel_version)
    validate_cbi_archive(root, snapshot["cbi_monetary"])
    validate_cbi_archive(root, snapshot["cbi_monetary_base"], monetary_base=True)
    validate_cbi_price_indices(root, snapshot["cbi_price_indices"])
    validate_cbi_quarterly_gdp(root, snapshot["cbi_quarterly_gdp"])
    validate_cbi_omo(root, snapshot["cbi_omo"])
    print(f"Installed fima {args.wheel_version} against API {snapshot['api_version']}: "
          f"verified {len(snapshot['functions'])} functions, "
          f"{len(snapshot['exceptions'])} exceptions, {len(public_paths(snapshot))} symbol paths and "
          f"{len(snapshot['modules'])} provider modules")


if __name__ == "__main__":
    main()
