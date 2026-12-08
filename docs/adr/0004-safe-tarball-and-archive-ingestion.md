# ADR 0004: Safe Tarball & Archive Ingestion (No Lifecycle Script Execution)

- **Status:** Accepted
- **Context:** Cloning untrusted Git repositories or unpacking arbitrary ZIPs risks path traversal, symlink escapes, archive bombs, and malicious `postinstall`/Git hook execution.
- **Decision:** Ingest GitHub repositories via the GitHub tarball API (never running `git clone` hooks or submodules) and validate every ZIP/tar entry via `ingestion/archive.py` (canonical path checks, symlink/special-file rejection, entry count, file size, total size, compression ratio, and timeout limits). Never run repository install scripts, build tools, or tests during indexing/scanning.
- **Consequences:** Safe static analysis and dependency inventory of untrusted repositories without arbitrary code execution.
