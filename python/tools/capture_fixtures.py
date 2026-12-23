"""Capture the published capability data as offline test fixtures.

Reads the site's own index and capabilities index to find which files to
copy, saves each one unmodified under tests/fixtures/capability-data/ at its URL path,
and writes MANIFEST.json with the URL, retrieval time, SHA-256 and ETag of
every file. A path the index lists is resolved against the site's address; a file
it names on another host (the shared contract's schema) is read and listed under
notCopied with its hash, but not copied, since it is not the site's file and not
under the site's licence. Standard library only. Read-only: plain HTTP GET requests.

Usage (from the python/ directory):

    python tools/capture_fixtures.py [--base-url URL]

Rerunning it and diffing MANIFEST.json shows whether the published data changed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_URL = "https://data.assayed.dev/"
FIXTURE_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "capability-data"
USER_AGENT = "assayed-fixture-capture"
TIMEOUT_SECONDS = 30


def fetch(url: str) -> tuple[bytes, dict[str, str]]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        headers = {k.lower(): v for k, v in response.headers.items()}
        return response.read(), headers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    args = parser.parse_args(argv)
    base = args.base_url if args.base_url.endswith("/") else args.base_url + "/"

    entries = []
    not_copied = []

    def capture(path: str) -> bytes:
        url = urllib.parse.urljoin(base, path)
        body, headers = fetch(url)
        entry = {
            "url": url,
            "retrievedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sha256": hashlib.sha256(body).hexdigest(),
            "etag": headers.get("etag"),
            "contentType": headers.get("content-type"),
        }
        if not url.startswith(base):
            not_copied.append(entry)
            return body
        relative = url[len(base):]
        target = FIXTURE_DIR / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append({"path": relative, **entry})
        return body

    index = json.loads(capture("index.json"))
    capture(index["posture"])
    surfaces = index["surfaces"]
    capabilities = json.loads(capture(surfaces["tier2_capabilities"]))
    for rail in capabilities["rails"]:
        capture(rail["vc"])  # served paths are relative to the site root
    capture(surfaces["did"])
    for schema_path in surfaces["schema"].values():
        capture(schema_path)

    manifest = {
        "source": base,
        "note": (
            "Unmodified copies of files served at the site, kept as offline test "
            "fixtures. They are the work of Everyday AI Ltd and are not under this "
            "package's licence: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), "
            "attribute Everyday AI Ltd; words quoted from a rail's or an operator's own "
            "documents remain theirs."
        ),
        "files": entries,
        "notCopied": not_copied,
    }
    (FIXTURE_DIR / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"captured {len(entries)} files into {FIXTURE_DIR}; read and not copied: {len(not_copied)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
