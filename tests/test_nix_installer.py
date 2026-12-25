"""Exercise the pinned Nix installer download without network access."""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts/fetch-nix-installer.sh"
ACTION = ROOT / "actions/setup-nix/action.yml"
PINS = ROOT / "actions/setup-nix/nix-installer.sha256"
GENUINE = b"genuine installer\n"
PLATFORMS = {
    ("Linux", "X64"): "x86_64-linux",
    ("Linux", "ARM64"): "aarch64-linux",
    ("macOS", "ARM64"): "aarch64-darwin",
}


class InstallerDownloadTests(unittest.TestCase):
    def fetch(self, served=GENUINE, *, runner=("Linux", "X64"), pins=None):
        """Run the real script against a stub curl that serves given bytes."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for name in ("bin", "action", "temp"):
            (root / name).mkdir()
        digest = hashlib.sha256(GENUINE).hexdigest()
        (root / "action/nix-installer.sha256").write_text(
            "".join(
                f"{digest}  v1.2.3/nix-installer-{platform}\n"
                for platform in PLATFORMS.values()
            )
            if pins is None
            else pins
        )
        (root / "served").write_bytes(served)
        stub = root / "bin/curl"
        stub.write_text(
            f"#!{shutil.which('bash')}\n"
            'printf "%s\\n" "${@: -1}" >"$STUB_ROOT/url"\n'
            'while [[ "$1" != --output ]]; do shift; done\n'
            'cp "$STUB_ROOT/served" "$2"\n'
        )
        stub.chmod(0o755)
        result = subprocess.run(
            ["bash", str(SCRIPT)],
            check=False,
            capture_output=True,
            text=True,
            env={
                "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
                "STUB_ROOT": str(root),
                "ACTION_PATH": str(root / "action"),
                "RUNNER_TEMP": str(root / "temp"),
                "RUNNER_OS": runner[0],
                "RUNNER_ARCH": runner[1],
                "GITHUB_OUTPUT": str(root / "output"),
            },
        )
        output = root / "output"
        return result, output.read_text() if output.exists() else "", root

    def test_genuine_installer_is_published_as_an_executable(self):
        for runner, platform in PLATFORMS.items():
            with self.subTest(platform=platform):
                result, output, root = self.fetch(runner=runner)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                path = Path(output.strip().removeprefix("path="))
                self.assertEqual(path.read_bytes(), GENUINE)
                self.assertTrue(os.access(path, os.X_OK))
                self.assertEqual(
                    (root / "url").read_text().strip(),
                    "https://github.com/DeterminateSystems/nix-installer/releases/"
                    f"download/v1.2.3/nix-installer-{platform}",
                )

    def test_changed_installer_is_deleted_and_never_published(self):
        result, output, root = self.fetch(served=b"changed installer\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error::", result.stdout)
        self.assertEqual(output, "")
        self.assertEqual([p for p in (root / "temp").rglob("*") if p.is_file()], [])

    def test_missing_or_malformed_pin_downloads_nothing(self):
        for pins in ("", "short  v1.2.3/nix-installer-x86_64-linux\n"):
            with self.subTest(pins=pins):
                result, output, root = self.fetch(pins=pins)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(output, "")
                self.assertFalse((root / "url").exists())

    def test_unsupported_runner_downloads_nothing(self):
        result, output, root = self.fetch(runner=("macOS", "X64"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(output, "")
        self.assertFalse((root / "url").exists())


class InstallerPinTests(unittest.TestCase):
    def test_action_installs_only_the_verified_file(self):
        action = yaml.load(ACTION.read_text(), Loader=yaml.BaseLoader)
        verify, install = action["runs"]["steps"][:2]
        self.assertEqual(verify["id"], "installer")
        self.assertIn("scripts/fetch-nix-installer.sh", verify["run"])
        self.assertTrue(
            install["uses"].startswith("DeterminateSystems/determinate-nix-action@")
        )
        self.assertEqual(
            install["with"]["source-binary"], "${{ steps.installer.outputs.path }}"
        )

    def test_pins_cover_each_platform_at_the_version_of_the_action(self):
        version = re.search(
            r"determinate-nix-action@[0-9a-f]{40} # (v[0-9.]+)$",
            ACTION.read_text(),
            re.MULTILINE,
        )[1]
        entries = [line.split("  ") for line in PINS.read_text().splitlines()]
        self.assertEqual(
            sorted(name for _digest, name in entries),
            sorted(f"{version}/nix-installer-{p}" for p in PLATFORMS.values()),
            "Refresh nix-installer.sha256; see docs/dependency-management.md",
        )
        for digest, _name in entries:
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
