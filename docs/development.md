# توسعه و آزمون

[User guide](../README.md)

## نصب برای توسعه

نمونهٔ زیر برای پاورشل در ویندوز است. در لینوکس و مک، محیط را با دستور `source .venv/bin/activate` فعال کنید.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install --editable ".[test]"
python -m pytest -m "not integration"
python -m pytest
```

نخستین دستور آزمون، آزمون‌های قطعی و بدون شبکه را اجرا می‌کند. دستور دوم کل مجموعه، شامل آزمون‌های اتصال به منابع زنده، را اجرا می‌کند.

آزمون‌های HTTPS محلی برای ساخت گواهی موقت به دستور `openssl` نیاز دارند. این گواهی فقط در محیط آزمون استفاده می‌شود و مخزن گواهی‌های سیستم تغییر نمی‌کند.

آزمون‌های انتقال دادهٔ صندوق‌ها تغییر مسیرهای واقعی Requests را با منبع ساختگی بررسی می‌کنند. آزمون ثبت می‌کند که کدام درخواست‌ها به لایهٔ ارسال می‌رسند تا رد شدن HTTP پیش از ارسال تأیید شود.

بخش قابل‌توجهی از آزمون‌ها به سرویس‌های آنلاین متصل می‌شوند. تمام آزمون‌های قطعی و بدون شبکه شرط انتشار هستند. آزمون‌های زنده جداگانه اجرا می‌شوند و خطای شبکه یا تغییر API منبع داده باید از خطای منطقی کتابخانه تفکیک، بررسی و پیش از انتشار گزارش شود.

## به‌روزرسانی و بررسی نسخه

```shell
python -m pip install --upgrade fima
python -c "from importlib.metadata import version; print(version('fima'))"
```

## Clean distribution validation

The source distribution (sdist) ships every tracked public `docs/**/*.md`
guide, plus `README.md`, `CHANGELOG.md`, `LICENSE` and the package build inputs.
The `docs/` tree is reserved for public Markdown guides; keep private notes,
unreleased material and local files elsewhere. The runtime wheel contains only
the `fima` package and required distribution metadata, without the docs tree.

After extracting an sdist, open `docs/api.md` to navigate the public guides.
Relative links between shipped files work offline. README links to hosted
GitHub documentation and external provider/website links still require Internet
access; they are not part of the offline guarantee. The validator checks local
file destinations, not renderer-specific heading fragments.

From a Git checkout, install the build tools and validate into an empty output
directory (choose a new path if `dist/` already contains artifacts):

```shell
python -m pip install build twine
python tools/check_package.py --output-dir dist
python -m twine check --strict dist/*
```

The command copies tracked repository files into a temporary source snapshot,
without cached egg-info or previous build outputs, then uses isolated builds.
It compares every required guide, public package source and root input byte for
byte, checks relative Markdown file links in the extracted sdist, and rejects
unexpected archive members. It also builds and inspects a wheel from that
standalone extracted sdist. Tests, private `Codal.py`, `unreleased/`, caches,
build outputs and local verification tools are excluded from published archives.
The tracked-input snapshot also keeps ignored/untracked local Markdown out.

PR CI and the release build use this same command. Existing tag/version,
ancestry, Twine, private-module and fresh-wheel gates still apply. The command
can run without publication. For offline validation with build requirements
already installed, add `--no-isolation`; this does not change archive checks.

Cached `fima.egg-info/SOURCES.txt` is generated metadata, not the public inventory
contract: setuptools can retain old entries when building an ordinary working
tree. Successful builds alone therefore do not prove completeness. The expected
inventory comes from tracked public paths, independently of generated metadata.
This verifies reproducible declared inventory and source contents, not identical
compressed archive bytes across build environments or timestamps.

## Public API compatibility checks

`test/fixtures/public_api_180.json` records the published fima 1.8.0 compatibility
baseline. The published 1.7.1 baseline is archived in `test/fixtures/public_api_171.json`.
The checker adds the function contracts in `test/fixtures/public_api_unreleased.json`
when verifying the development tree and candidate wheel.
Each function is keyed by its primary provider path, with its defining module,
root re-export flag, additional supported paths, ordered parameter names and
kinds, defaults where present, and resolved type hints. The file also lists
public provider modules and the supported Codal exception with its base type.
Type hints are compared by meaning across supported Python versions, and a
defining module records provenance even when it is private.

Review the baseline and API reference together for intentional additions or
changes. Preserve published inventories as historical compatibility evidence
and move accepted additions into the next release's versioned inventory.
Run `python -m pytest test/test_public_api_baseline.py test/test_public_api_usability.py`
for the current contract, historical compatibility, documentation and examples.
Keep the independent financial and retrieval regressions when changing the API.

CI checks the public API on Python 3.10 and 3.11. The package build
also installs the wheel in a fresh virtual environment, runs `pip check`, and
invokes `tools/check_public_api.py --wheel-version VERSION` with that
environment's Python in isolated mode (`-I`) from outside the checkout.
The checker verifies the package's installed origin and metadata, supported
imports and signature contracts, and guards against HTTP, DNS and global SSL
changes during import.
The installed-wheel check also validates all six bundled CBI archives offline,
including their checksums, observation values and filtered provenance.
