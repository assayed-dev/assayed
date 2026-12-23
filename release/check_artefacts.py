"""Check the three built release artefacts of assayed before they are uploaded.

Usage: python3 -I release/check_artefacts.py <source archive .tar.gz> <wheel .whl> <npm tarball .tgz>

Standard library only. Exits 1 and names every failure. It checks:
- each artefact's file list against an allowlist (no tests, fixtures, tools or provider files);
- the wheel's metadata: name, version, Python floor, licence, summary, extras;
- that the version agrees across the wheel's metadata, the Python module, the npm package.json,
  the npm module's VERSION constant and the top entry of each CHANGELOG;
- that the Python and npm summary lines are the same sentence;
- that no shipped text names "oracle";
- that the wheel's modules are byte-identical to the source archive's, so a scan of the source archive covers them.
"""
import io
import json
import re
import sys
import tarfile
import zipfile

FLOOR = ">=3.11"
LICENCE = "Apache-2.0"

SDIST_FILES = {"CHANGELOG.md", "src/assayed/__init__.py", "src/assayed/capabilities.py", "src/assayed/py.typed",
               ".gitignore", "LICENSE", "NOTICE", "README.md", "pyproject.toml", "PKG-INFO"}
WHEEL_FILES = {"assayed/__init__.py", "assayed/capabilities.py", "assayed/py.typed", "METADATA", "WHEEL",
               "licenses/LICENSE", "licenses/NOTICE", "RECORD"}
NPM_FILES = {"LICENSE", "NOTICE", "capabilities.js", "index.js", "package.json", "CHANGELOG.md", "README.md",
             "capabilities.d.ts", "index.d.ts"}

failures = []


def fail(message):
    failures.append(message)


def strip_prefix(names, prefix_re):
    return {re.sub(prefix_re, "", n, count=1) for n in names}


def changelog_version(text):
    m = re.search(r"^## ([0-9][^ \n]*)", text, re.M)
    return m.group(1) if m else None


def no_oracle(name, text):
    for line in text.splitlines():
        if "oracle" in line.lower():
            fail(f"{name}: names 'oracle': {line.strip()[:100]}")


def main(sdist_path, wheel_path, npm_path):
    with tarfile.open(sdist_path) as t:
        names = [m.name for m in t.getmembers() if m.isfile()]
        top = names[0].split("/")[0] + "/"
        listed = strip_prefix(names, "^" + re.escape(top))
        if listed != SDIST_FILES:
            fail(f"source archive files: extra {sorted(listed - SDIST_FILES)}, missing {sorted(SDIST_FILES - listed)}")
        sdist_text = {n: t.extractfile(top + n).read().decode("utf-8") for n in listed & SDIST_FILES
                      if n.endswith((".py", ".md", ".toml"))}
        sdist_modules = {n[len("src/"):]: t.extractfile(top + n).read() for n in listed if n.startswith("src/assayed/")}

    with zipfile.ZipFile(wheel_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        listed = strip_prefix(names, r"^assayed-[^/]+\.dist-info/")
        if listed != WHEEL_FILES:
            fail(f"wheel files: extra {sorted(listed - WHEEL_FILES)}, missing {sorted(WHEEL_FILES - listed)}")
        info = next(n for n in names if n.endswith(".dist-info/METADATA"))
        metadata = z.read(info).decode("utf-8")
        module = z.read("assayed/__init__.py").decode("utf-8")
        wheel_text = {n: z.read(n).decode("utf-8") for n in names if n.startswith("assayed/") and n.endswith(".py")}
        wheel_modules = {n: z.read(n) for n in names if n.startswith("assayed/")}
    if wheel_modules != sdist_modules:
        differ = sorted(n for n in set(wheel_modules) | set(sdist_modules) if wheel_modules.get(n) != sdist_modules.get(n))
        fail(f"wheel modules differ from the source archive's: {differ}")

    header = metadata.split("\n\n", 1)[0]
    fields = {}
    for line in header.splitlines():
        key, _, value = line.partition(": ")
        fields.setdefault(key, []).append(value)
    one = lambda k: (fields.get(k) or [None])[0]
    if one("Name") != "assayed":
        fail(f"wheel Name is {one('Name')!r}")
    if one("Requires-Python") != FLOOR:
        fail(f"wheel Requires-Python is {one('Requires-Python')!r}, not {FLOOR!r}")
    if one("License-Expression") != LICENCE:
        fail(f"wheel License-Expression is {one('License-Expression')!r}")
    if fields.get("Provides-Extra") != ["verify"]:
        fail(f"wheel extras are {fields.get('Provides-Extra')}")
    if fields.get("Requires-Dist") != ["cryptography>=42; extra == 'verify'"]:
        fail(f"wheel Requires-Dist is {fields.get('Requires-Dist')}")
    m = re.search(r'^__version__ = "([^"]+)"', module, re.M)
    py_module_version = m.group(1) if m else None

    with tarfile.open(npm_path) as t:
        names = [m.name for m in t.getmembers() if m.isfile()]
        listed = strip_prefix(names, r"^package/")
        if listed != NPM_FILES:
            fail(f"npm tarball files: extra {sorted(listed - NPM_FILES)}, missing {sorted(NPM_FILES - listed)}")
        npm_text = {n: t.extractfile("package/" + n).read().decode("utf-8") for n in listed & NPM_FILES
                    if n.endswith((".js", ".ts", ".md", ".json"))}
    package = json.loads(npm_text.get("package.json", "{}"))
    m = re.search(r'export const VERSION = "([^"]+)";', npm_text.get("capabilities.js", ""))
    npm_module_version = m.group(1) if m else None

    versions = {
        "wheel metadata": one("Version"),
        "Python module": py_module_version,
        "npm package.json": package.get("version"),
        "npm module VERSION": npm_module_version,
        "Python CHANGELOG": changelog_version(sdist_text.get("CHANGELOG.md", "")),
        "npm CHANGELOG": changelog_version(npm_text.get("CHANGELOG.md", "")),
    }
    if len(set(versions.values())) != 1:
        fail(f"versions disagree: {versions}")
    if one("Summary") != package.get("description"):
        fail(f"summary lines differ: wheel {one('Summary')!r}, npm {package.get('description')!r}")
    if package.get("license") != LICENCE:
        fail(f"npm licence is {package.get('license')!r}")
    if package.get("dependencies"):
        fail(f"npm package has dependencies: {package.get('dependencies')}")

    for group, texts in (("source archive", sdist_text), ("wheel", wheel_text), ("npm tarball", npm_text)):
        for name, text in texts.items():
            no_oracle(f"{group} {name}", text)

    print(f"version {versions['wheel metadata']}; Requires-Python {one('Requires-Python')}; "
          f"files: source archive {len(SDIST_FILES)}, wheel {len(WHEEL_FILES)}, npm {len(NPM_FILES)}")
    for f in failures:
        print("FAIL:", f)
    print("all checks passed" if not failures else f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
