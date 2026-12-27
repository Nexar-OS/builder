#!/bin/bash
echo "> Cleaning build directory."
echo " | Deleting staging dir."
rm -rf build/staging/

echo " | Deleting recipe build dir."
rm -rf build/recipe/

echo " | Deleting test-installs."
sh script/umount.sh
rm -rf build/disk.img
rm -f build/OVMF_VARS.fd

echo " | Clearing logs."
rm -f build/build.log

echo " | Deleting toolchain."
rm -rf build/toolchain/

echo " | Deleting pkg-config-wrapper."
rm -rf build/pkg-config-wrapper