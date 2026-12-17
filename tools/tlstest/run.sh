#!/bin/sh
# Builds the reader's wolfSSL sources for the Mac and checks certificate rules against a running bridge.
# Build the device image first, which fetches wolfSSL.
# run.sh <port> <right ca.pem> <wrong ca.pem>
set -eu
T=$(cd "$(dirname "$0")" && pwd -P)
L=$T/../../firmware/.pio/libdeps/pocketos-x4pro/Arduino-wolfSSL/src
DEF="-DWOLFSSL_USER_SETTINGS -DWOLFSSL_OPTIONS_H -DWOLFSSL_CLIENT_EXAMPLE -DWOLFSSL_TLS13 -DWOLFSSL_HAVE_SP_ECC -DWOLFSSL_SP_SMALL -DHAVE_FFDHE_2048 -DHAVE_CURVE25519 -DHAVE_SNI -DHAVE_MAX_FRAGMENT"
mkdir -p "$T/obj"; cd "$T/obj"
[ -f "$T/tlstest" ] || { clang -O1 -w $DEF -I"$L" -c "$L"/src/*.c "$L"/wolfcrypt/src/*.c
  clang -O1 -w $DEF -I"$L" "$T/tlstest.c" "$T"/obj/*.o -framework Security -framework CoreFoundation -o "$T/tlstest"; }
echo junk > "$T/obj/junk.pem"
check() { want="$1"; shift; if "$T/tlstest" "$@"; then got=accepted; else got=refused; fi
  [ "$want" = "$got" ] && echo "  ok: $want" || { echo "  WRONG: expected $want"; exit 1; }; }
check accepted 127.0.0.1 "$1" 127.0.0.1 "$2"
check refused 127.0.0.1 "$1" 192.168.1.99 "$2"
check refused 127.0.0.1 "$1" 127.0.0.1 "$3"
check refused 127.0.0.1 "$1" 127.0.0.1 "$T/obj/junk.pem"
