#!/usr/bin/env python3
"""Compatibility shim forwarding to the standalone xllm repository's test_xllm.py."""

from __future__ import annotations

import sys
from pathlib import Path

from companion_repos import xllm_source_root


def _load_xllm_tests():
    xllm_scripts = xllm_source_root() / "scripts"
    target = xllm_scripts / "test_xllm.py"
    if not target.is_file():
        raise FileNotFoundError(
            f"Missing standalone xllm checkout at {xllm_scripts.parent}; "
            "clone https://github.com/xulang-org/xllm as a sibling directory or set XU_XLLM_ROOT"
        )
    if str(xllm_scripts) not in sys.path:
        sys.path.insert(0, str(xllm_scripts))


_load_xllm_tests()
from test_xllm import *  # noqa: E402, F401, F403
from test_xllm import main  # noqa: E402

if __name__ == "__main__":
    main()
