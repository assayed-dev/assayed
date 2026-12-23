"""Check the two built release artefacts of airflow-provider-assayed before they are uploaded.

Usage: python3 -I release/check_provider_artefacts.py <source archive .tar.gz> <wheel .whl>

Standard library only. Exits 1 and names every failure. It checks:
- each artefact's exact file set, in both directions (no tests, no caches, nothing extra or missing);
- the wheel's metadata: name, version, Python floor, Airflow floor, the reader's bounds, the extras,
  licence, and the apache_airflow_provider entry point;
- that the provider's purpose sentence is, word for word, the registry summary, the description
  get_provider_info returns, and line 3 of the README as shipped;
- that the version agrees across the wheel's metadata, the module's __version__, pyproject.toml
  and the CHANGELOG's top entry;
- that no shipped text names "oracle";
- that the wheel's modules are byte-identical to the source archive's.
"""
import ast
import re
import sys
import tarfile
import zipfile

# The provider's purpose sentence, verbatim.
PURPOSE = ("The Assayed provider brings into Airflow a structured reading of how each agent payment method "
           "works, and of what happens when a payment on it goes wrong.")
NAME = "airflow-provider-assayed"
MODULES = ["__init__.py", "example_dags/__init__.py", "example_dags/example_assayed_agent_lookup.py",
           "example_dags/example_assayed_change_watch.py", "example_dags/example_assayed_nightly_load.py",
           "hooks/__init__.py", "hooks/assayed.py", "operators/__init__.py", "operators/assayed.py",
           "sensors/__init__.py", "sensors/assayed.py"]
SDIST_FILES = {"src/assayed_airflow/" + m for m in MODULES} | {
    "CHANGELOG.md", "README.md", "LICENSE", "NOTICE", "pyproject.toml", "PKG-INFO", ".gitignore"}
WHEEL_FILES = {"assayed_airflow/" + m for m in MODULES} | {
    "METADATA", "WHEEL", "entry_points.txt", "licenses/LICENSE", "licenses/NOTICE", "RECORD"}
EXPECTED = {
    "Name": [NAME],
    "Requires-Python": [">=3.11"],
    "License-Expression": ["Apache-2.0"],
    "Provides-Extra": ["ai", "verify"],
    "Requires-Dist": ["apache-airflow>=3.4.1", "assayed<0.2.0,>=0.1.0",
                      "apache-airflow-providers-common-ai>=1.3.0; extra == 'ai'",
                      "assayed[verify]<0.2.0,>=0.1.0; extra == 'verify'"],
}
ENTRY_POINT = "[apache_airflow_provider]\nprovider_info = assayed_airflow:get_provider_info"

failures = []


def fail(message):
    failures.append(message)


def no_oracle(name, text):
    for line in text.splitlines():
        if "oracle" in line.lower():
            fail(f"{name}: names 'oracle': {line.strip()[:100]}")


def provider_info_description(source):
    """The description get_provider_info returns, read from the module's source without importing Airflow."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == "get_provider_info":
            for ret in ast.walk(node):
                if isinstance(ret, ast.Return) and isinstance(ret.value, ast.Dict):
                    for key, value in zip(ret.value.keys, ret.value.values):
                        if isinstance(key, ast.Constant) and key.value == "description":
                            return ast.literal_eval(value)
    return None


def main(sdist_path, wheel_path):
    with tarfile.open(sdist_path) as t:
        names = [m.name for m in t.getmembers() if m.isfile()]
        top = names[0].split("/")[0] + "/"
        listed = {n[len(top):] for n in names}
        if listed != SDIST_FILES:
            fail(f"source archive files: extra {sorted(listed - SDIST_FILES)}, missing {sorted(SDIST_FILES - listed)}")
        read = lambda n: t.extractfile(top + n).read() if n in listed else b""
        sdist_modules = {n[len("src/"):]: read(n) for n in listed if n.startswith("src/assayed_airflow/")}
        sdist_text = {n: read(n).decode("utf-8") for n in listed if n.endswith((".py", ".md", ".toml"))}

    with zipfile.ZipFile(wheel_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        info_dir = next(n.split("/")[0] for n in names if n.endswith(".dist-info/METADATA"))
        listed = {n[len(info_dir) + 1:] if n.startswith(info_dir + "/") else n for n in names}
        if listed != WHEEL_FILES:
            fail(f"wheel files: extra {sorted(listed - WHEEL_FILES)}, missing {sorted(WHEEL_FILES - listed)}")
        metadata = z.read(info_dir + "/METADATA").decode("utf-8")
        entry_points = z.read(info_dir + "/entry_points.txt").decode("utf-8") if info_dir + "/entry_points.txt" in names else ""
        wheel_modules = {n: z.read(n) for n in names if n.startswith("assayed_airflow/")}

    header, _, readme = metadata.partition("\n\n")
    fields = {}
    for line in header.splitlines():
        key, _, value = line.partition(": ")
        fields.setdefault(key, []).append(value)
    for key, want in EXPECTED.items():
        if sorted(fields.get(key, [])) != sorted(want):
            fail(f"wheel {key} is {fields.get(key)}, not {want}")
    if entry_points.strip() != ENTRY_POINT:
        fail(f"wheel entry point is {entry_points.strip()!r}")

    init = wheel_modules.get("assayed_airflow/__init__.py", b"").decode("utf-8")
    described = provider_info_description(init)
    readme_lines = sdist_text.get("README.md", "").splitlines()
    for where, text in (("registry summary", (fields.get("Summary") or [None])[0]),
                        ("get_provider_info description", described),
                        ("README line 3", readme_lines[2] if len(readme_lines) > 2 else None),
                        ("registry README line 3", readme.splitlines()[2] if len(readme.splitlines()) > 2 else None)):
        if text != PURPOSE:
            fail(f"{where} is not the provider's purpose sentence: {text!r}")

    m = re.search(r'^__version__ = "([^"]+)"', init, re.M)
    p = re.search(r'^version = "([^"]+)"', sdist_text.get("pyproject.toml", ""), re.M)
    c = re.search(r"^## ([0-9][^ \n]*)", sdist_text.get("CHANGELOG.md", ""), re.M)
    versions = {"wheel metadata": (fields.get("Version") or [None])[0], "module __version__": m and m.group(1),
                "pyproject.toml": p and p.group(1), "CHANGELOG": c and c.group(1)}
    if len(set(versions.values())) != 1:
        fail(f"versions disagree: {versions}")

    if wheel_modules != sdist_modules:
        differ = sorted(n for n in set(wheel_modules) | set(sdist_modules) if wheel_modules.get(n) != sdist_modules.get(n))
        fail(f"wheel modules differ from the source archive's: {differ}")
    for name, text in sdist_text.items():
        no_oracle(f"source archive {name}", text)

    print(f"version {versions['wheel metadata']}; Requires-Python {fields.get('Requires-Python')}; "
          f"files: source archive {len(SDIST_FILES)}, wheel {len(WHEEL_FILES)}")
    for f in failures:
        print("FAIL:", f)
    print("all checks passed" if not failures else f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
