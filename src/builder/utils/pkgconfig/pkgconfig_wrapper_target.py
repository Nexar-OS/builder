#!/usr/bin/env python3

import os
import sys

# Ignore PKG_CONFIG_SYSROOT_DIR for --variable queries.
for arg in sys.argv[1:]:
    if arg == "--variable" or arg.startswith("--variable="):
        os.environ.pop("PKG_CONFIG_SYSROOT_DIR")
        break

os.execvp("pkg-config", [ "pkg-config", *sys.argv[1:] ])