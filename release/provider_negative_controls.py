"""Negative controls for check_provider_artefacts.py: each makes a copy of the real artefacts with one
planted fault and confirms the check refuses it (exit 1, naming the fault).

Usage: python3 -I release/provider_negative_controls.py <source archive> <wheel> <scratch directory>
"""
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from negative_controls import rewrite_tar, rewrite_zip  # noqa: E402

PURPOSE_START = b"The Assayed provider brings into Airflow"


def run(sdist, wheel, expect):
    out = subprocess.run([sys.executable, "-I", str(HERE / "check_provider_artefacts.py"), str(sdist), str(wheel)],
                         capture_output=True, text=True)
    ok = out.returncode == 1 and expect in out.stdout
    print(("REFUSED as expected" if ok else "NOT REFUSED"), "|", expect)
    return ok


def main(sdist, wheel, scratch):
    scratch = pathlib.Path(scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    top = __import__("tarfile").open(sdist).getmembers()[0].name.split("/")[0]
    meta = lambda n: n.endswith(".dist-info/METADATA")
    results = []

    w = scratch / "airflow-floor.whl"
    rewrite_zip(wheel, w, lambda n, d: d.replace(b"Requires-Dist: apache-airflow>=3.4.1", b"Requires-Dist: apache-airflow>=3.0") if meta(n) else d)
    results.append(run(sdist, w, "wheel Requires-Dist is"))

    w = scratch / "no-upper-bound.whl"
    rewrite_zip(wheel, w, lambda n, d: d.replace(b"Requires-Dist: assayed<0.2.0,>=0.1.0\n", b"Requires-Dist: assayed>=0.1.0\n") if meta(n) else d)
    results.append(run(sdist, w, "wheel Requires-Dist is"))

    w = scratch / "summary.whl"
    rewrite_zip(wheel, w, lambda n, d: d.replace(b"Summary: " + PURPOSE_START, b"Summary: A provider that brings into Airflow") if meta(n) else d)
    results.append(run(sdist, w, "registry summary is not the provider's purpose sentence"))

    s = scratch / "readme.tar.gz"
    rewrite_tar(sdist, s, lambda n, d: d.replace(PURPOSE_START, b"This provider brings into Airflow", 1) if n.endswith("/README.md") else d)
    results.append(run(s, wheel, "README line 3 is not the provider's purpose sentence"))

    s, w = scratch / "info.tar.gz", scratch / "info.whl"
    edit = lambda n, d: d.replace(b'"The Assayed provider brings into Airflow', b'"The provider brings into Airflow') if n.endswith("assayed_airflow/__init__.py") else d
    rewrite_tar(sdist, s, edit)
    rewrite_zip(wheel, w, edit)
    results.append(run(s, w, "get_provider_info description is not the provider's purpose sentence"))

    s = scratch / "with-test.tar.gz"
    rewrite_tar(sdist, s, lambda n, d: d, extra={f"{top}/tests/test_provider.py": b"# test\n"})
    results.append(run(s, wheel, "source archive files: extra ['tests/test_provider.py']"))

    w = scratch / "with-cache.whl"
    import zipfile
    shutil.copy(wheel, w)
    with zipfile.ZipFile(w, "a") as z:
        z.writestr("assayed_airflow/hooks/__pycache__/oracle.cpython-312.pyc", b"\x00")
    results.append(run(sdist, w, "wheel files: extra ['assayed_airflow/hooks/__pycache__/oracle.cpython-312.pyc']"))

    s = scratch / "oracle.tar.gz"
    rewrite_tar(sdist, s, lambda n, d: d + b"\nThe oracle provider.\n" if n.endswith("/CHANGELOG.md") else d)
    results.append(run(s, wheel, "names 'oracle'"))

    w = scratch / "module.whl"
    rewrite_zip(wheel, w, lambda n, d: d + b"\n# changed after the build\n" if n == "assayed_airflow/hooks/assayed.py" else d)
    results.append(run(sdist, w, "wheel modules differ from the source archive's: ['assayed_airflow/hooks/assayed.py']"))

    print(f"{sum(results)} of {len(results)} planted faults refused")
    return 0 if all(results) else 1


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
