# Pinned copy of the shared contract, version 1.0

Source: contract commit 52ef2d46e260bd2da91cdd338328d3030ec5ff8e.

Unmodified copies of the shared contract's files that concern the reader, taken from that commit of the contract's own repository: the schemas of the capability-list, capability and rail shapes (`src/1.0/`) and their test records (`cases/1.0/`), with a `MANIFEST.sha256` holding the contract manifest's lines for exactly these files. `test_capabilities_contract.py` checks each copy against it, that it holds no other shape and that it names one contract commit; with `ASSAYED_CONTRACT_REPO` set to a clone of the contract's repository, it also checks that every line is the contract's own at that commit.

Licence: Apache License 2.0, as the contract itself.

To refresh the copy after a contract change, run `python tools/pin_contract.py --repo <a clone of the contract's repository> --commit <commit>` from the `python/` directory and review the diff of `MANIFEST.sha256` and of the source line.
