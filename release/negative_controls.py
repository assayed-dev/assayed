"""Negative controls for check_artefacts.py: each makes a copy of the real artefacts with one planted
fault and confirms the check refuses it (exit 1, naming the fault).

Usage: python3 -I release/negative_controls.py <source archive> <wheel> <npm tarball> <scratch directory>
"""
import io
import pathlib
import shutil
import subprocess
import sys
import tarfile
import zipfile

HERE = pathlib.Path(__file__).resolve().parent


def rewrite_zip(src, dst, edit):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = edit(item.filename, zin.read(item.filename))
            if data is not None:
                zout.writestr(item, data)


def rewrite_tar(src, dst, edit, extra=None):
    with tarfile.open(src) as tin, tarfile.open(dst, "w:gz") as tout:
        for member in tin.getmembers():
            data = tin.extractfile(member).read() if member.isfile() else None
            if data is not None:
                data = edit(member.name, data)
                member.size = len(data)
                tout.addfile(member, io.BytesIO(data))
            else:
                tout.addfile(member)
        for name, data in (extra or {}).items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tout.addfile(info, io.BytesIO(data))


def run(sdist, wheel, npm, expect):
    out = subprocess.run([sys.executable, "-I", str(HERE / "check_artefacts.py"), str(sdist), str(wheel), str(npm)],
                         capture_output=True, text=True)
    ok = out.returncode == 1 and expect in out.stdout
    print(("REFUSED as expected" if ok else "NOT REFUSED"), "|", expect)
    return ok


def main(sdist, wheel, npm, scratch):
    scratch = pathlib.Path(scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    top = tarfile.open(sdist).getmembers()[0].name.split("/")[0]
    results = []

    w = scratch / "floor39.whl"
    rewrite_zip(wheel, w, lambda n, d: d.replace(b"Requires-Python: >=3.11", b"Requires-Python: >=3.9")
                if n.endswith("METADATA") else d)
    results.append(run(sdist, w, npm, "Requires-Python is '>=3.9'"))

    s = scratch / "with-fixture.tar.gz"
    rewrite_tar(sdist, s, lambda n, d: d, extra={f"{top}/tests/fixtures/capability-data/index.json": b"{}"})
    results.append(run(s, wheel, npm, "source archive files: extra ['tests/fixtures/capability-data/index.json']"))

    n = scratch / "version.tgz"
    rewrite_tar(npm, n, lambda name, d: d.replace(b'"version": "0.1.0"', b'"version": "0.1.1"')
                if name == "package/package.json" else d)
    results.append(run(sdist, wheel, n, "versions disagree"))

    o = scratch / "oracle.tgz"
    rewrite_tar(npm, o, lambda name, d: d + b"\nSee the oracle reader.\n" if name == "package/README.md" else d)
    results.append(run(sdist, wheel, o, "names 'oracle'"))

    m = scratch / "module.whl"
    rewrite_zip(wheel, m, lambda name, d: d + b"\n# changed after the build\n" if name == "assayed/capabilities.py" else d)
    results.append(run(sdist, m, npm, "wheel modules differ from the source archive's: ['assayed/capabilities.py']"))

    print(f"{sum(results)} of {len(results)} planted faults refused")
    return 0 if all(results) else 1


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
