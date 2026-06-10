"""CLI: verify the audit log's hash chain.

Usage (from the repo root):  python verify_chain.py
Exits 0 if the chain is intact, 1 if any tampering is detected.
"""

import sys

from src.audit import verify_chain
from src.run import load_config

if __name__ == "__main__":
    ok, problems = verify_chain(load_config())
    if ok:
        print("audit chain OK - no tampering detected.")
        sys.exit(0)
    print("audit chain BROKEN:")
    for problem in problems:
        print(f"  - {problem}")
    sys.exit(1)
