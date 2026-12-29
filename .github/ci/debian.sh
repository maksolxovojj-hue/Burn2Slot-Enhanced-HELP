#!/usr/bin/env bash
# Match the Debian 13 reference host, including its GCC warning defaults.
set -euo pipefail
args=()
if [[ $1 != host ]]; then
  args+=(-v "$DEVKITPRO:/opt/devkitpro:ro" -e DEVKITPRO=/opt/devkitpro
         -e DEVKITARM=/opt/devkitpro/devkitARM -e EXPECTED_SOURCE -e EXPECTED_NDS -e EXPECTED_GBA)
fi
mkdir "$RUNNER_TEMP/ci-output"
docker run --rm -v "$PWD:/src:ro" -w /src -v "$RUNNER_TEMP/ci-output:/out" \
  -e RUNNER_TEMP=/out "${args[@]}" debian:13-slim bash -euc '
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends g++ make python3 git ca-certificates unzip
    git config --global --add safe.directory /src
    g++ --version
    if [[ $1 == host ]]; then
      bash .github/ci/host.sh
    else
      export PATH="$DEVKITARM/bin:$DEVKITPRO/tools/bin:$PATH"
      if [[ $1 == arm ]]; then
        # Keep the checkout read-only, build in a clean disposable copy.
        cp -a /src /tmp/build-src
        cd /tmp/build-src
        git config --global --add safe.directory "$PWD"
      fi
      bash .github/ci/build.sh "$1"
    fi
  ' bash "$1"
