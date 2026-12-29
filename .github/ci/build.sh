#!/usr/bin/env bash
set -euo pipefail
mode=${1:?arm or release}
version=$(sed -nE 's/^TARGET[[:space:]]*:=[[:space:]]*Burn2Slot_Enhanced_v([0-9]+\.[0-9]+\.[0-9]+)[[:space:]]*$/\1/p' Makefile)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
target=Burn2Slot_Enhanced_v$version
out="$RUNNER_TEMP/b2s"
mkdir "$out"
git rev-parse HEAD > "$out/commit.txt"
case "$mode" in
  arm)
    sh tests/check_ui_syntax.sh
    make -C gba_test -j4
    python3 -B tests/check_artifacts.py "$target.nds" gba_test/B2SE_SaveTest.gba --version "$version"
    python3 -B tests/check_sd_sdk.py "$target.elf" "$DEVKITPRO/libnds/lib/libfat.a"
    cp "$target.nds" gba_test/B2SE_SaveTest.gba "$out/"
    (cd "$out" && sha256sum *.nds *.gba > SHA256SUMS)
    ;;
  release)
    git archive --format=zip --prefix=Burn2Slot_Enhanced/ -o "$out/source.zip" HEAD -- . ':!releases' ':!.github'
    (cd "$out" && sha256sum source.zip > SHA256SUMS)
    hash=$(cut -d ' ' -f1 "$out/SHA256SUMS")
    echo "Source SHA-256 $hash"
    args=()
    if [[ -n ${EXPECTED_SOURCE:-} ]]; then hash=$EXPECTED_SOURCE; fi
    if [[ -n ${EXPECTED_NDS:-} ]]; then args+=(--nds-sha256 "$EXPECTED_NDS"); fi
    if [[ -n ${EXPECTED_GBA:-} ]]; then args+=(--gba-sha256 "$EXPECTED_GBA"); fi
    python3 -B tests/release_check.py "$out/source.zip" --version "$version" \
      --source-sha256 "$hash" --out "$out/int02" "${args[@]}"
    (cd "$out" && sha256sum int02/artifacts/* >> SHA256SUMS)
    cat "$out/SHA256SUMS"
    ;;
  *) exit 2 ;;
esac
