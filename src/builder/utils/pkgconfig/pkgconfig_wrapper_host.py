#!/usr/bin/env python3

#
# This wrapper extends the search paths of pkg-config to first
# search the host_tools directories and then the native ones.
#

import tempfile
import os
import shutil
from pathlib import Path
import sys
import subprocess

# Directory of host_tools
host_prefix = os.environ.get("HOST_TOOLS_PREFIX")
assert host_prefix, "HOST_TOOLS_PREFIX must be set."
host_prefix = Path(host_prefix).resolve()
host_usr = host_prefix / "usr"

# Pkg-config binary to use
pkg_config = shutil.which("pkg-config")
pkg_config = pkg_config or os.environ.get("PKG_CONFIG_REAL")
assert pkg_config, "Couldn't find a pkg-config installation."

with tempfile.TemporaryDirectory() as dir:
    overlay = Path(dir) / "host-tools"
    overlay.mkdir()

    # Copy host_tools .pc files
    for pc_file in host_usr.rglob("*.pc"):
        relative = pc_file.relative_to(host_prefix)
        output = overlay / relative

        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pc_file, output)

        # !! Rewriting prefixes was too hacky and caused new issues in systemd !!
        # lines = pc_file.read_text().splitlines()
        # with output.open("w") as f:
        #     for line in lines:
        #         if line.startswith("prefix="):
        #             f.write(f"prefix={host_usr}\n")
        #         else:
        #             f.write(f"{line}\n")
    
    # Collect relocated HOST pkg-config dirs.
    host_pc_dirs = []
    for directory in host_usr.rglob("pkgconfig"):
        if directory.is_dir():
            relative = directory.relative_to(host_prefix)
            relocated = overlay / relative

            if relocated.is_dir():
                host_pc_dirs.append(str(relocated))
    

    # Obtain native pkg-config search paths
    env = os.environ.copy()
    env.pop("PKG_CONFIG_PATH", None)
    env.pop("PKG_CONFIG_LIBDIR", None)
    env.pop("PKG_CONFIG_SYSROOT_DIR", None)

    native_pc_dirs = subprocess.check_output(
        [ pkg_config, "--variable=pc_path", "pkg-config" ],
        env=env,
        text=True
    ).strip()

    # First query host-metadata, then native.
    env = os.environ.copy()
    env["PKG_CONFIG_LIBDIR"] = ":".join(
        host_pc_dirs + [ native_pc_dirs ]
    )
    env["PKG_CONFIG_PATH"] = ""
    env.pop("PKG_CONFIG_SYSROOT_DIR", None)

    # Execute actual pkg-config
    sys.exit(
        subprocess.call(
            [pkg_config, *sys.argv[1:]],
            env=env
        )
    )