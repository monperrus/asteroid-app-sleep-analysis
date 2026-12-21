#!/bin/sh
# Cross-build sleep-hal for the watch (32-bit ARM, hard float) on a Debian or
# Ubuntu host: apt install gcc-arm-linux-gnueabihf. Writes ./sleep-hal.
set -eu
cd "$(dirname "$0")"
arm-linux-gnueabihf-gcc -O2 -Wall -Wextra -march=armv7-a -mfpu=neon -mfloat-abi=hard \
    -pthread -o sleep-hal sleep-hal.c -ldl
arm-linux-gnueabihf-strip sleep-hal
echo "built sleep-hal"
