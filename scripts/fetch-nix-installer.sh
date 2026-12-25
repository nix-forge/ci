#!/usr/bin/env bash
# Download the pinned Nix installer. Publish its path only after its SHA-256 matches.
set -euo pipefail

case "$RUNNER_OS/$RUNNER_ARCH" in
Linux/X64) platform=x86_64-linux ;;
Linux/ARM64) platform=aarch64-linux ;;
macOS/ARM64) platform=aarch64-darwin ;;
*)
  echo "::error::No pinned Nix installer for $RUNNER_OS/$RUNNER_ARCH."
  exit 1
  ;;
esac

expected='' asset=''
while read -r digest name; do
  if [[ "$name" == */nix-installer-"$platform" ]]; then
    expected=$digest asset=$name
  fi
done <"$ACTION_PATH/nix-installer.sha256"
if [[ ! "$expected" =~ ^[0-9a-f]{64}$ || ! "$asset" =~ ^v[0-9.]+/[a-z0-9_-]+$ ]]; then
  echo "::error::nix-installer.sha256 has no valid entry for $platform."
  exit 1
fi

# A new private directory: no other step can have placed a file there.
directory=$(mktemp -d "$RUNNER_TEMP/nix-installer.XXXXXX")
installer=$directory/nix-installer
curl --fail --silent --show-error --location --proto '=https' \
  --retry 5 --retry-all-errors --connect-timeout 20 --max-time 300 \
  --output "$installer" \
  "https://github.com/DeterminateSystems/nix-installer/releases/download/$asset"

if command -v sha256sum >/dev/null; then
  actual=$(sha256sum "$installer")
else
  actual=$(shasum -a 256 "$installer")
fi
actual=${actual%% *}
if [[ "$actual" != "$expected" ]]; then
  rm -f "$installer"
  echo "::error::The Nix installer $asset has SHA-256 $actual, expected $expected. Nix was not installed."
  exit 1
fi
chmod 0755 "$installer"
echo "Verified $asset: $actual"
echo "path=$installer" >>"$GITHUB_OUTPUT"
