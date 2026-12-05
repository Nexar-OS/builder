#!/usr/bin/env python3

import os
import sys

args = sys.argv[1:]

# Some data directories should be discovered with sysroot prepended
exclude_data_dirs = (
    "wayland-protocols",
)

# Ignore PKG_CONFIG_SYSROOT_DIR for --variable queries.
for arg in args:
    if arg == "--variable" or arg.startswith("--variable="):
        if arg.endswith("pkgdatadir") and args[-1] in exclude_data_dirs:
            break

        os.environ.pop("PKG_CONFIG_SYSROOT_DIR")
        break

os.execvp("pkg-config", [ "pkg-config", *sys.argv[1:] ])