"""The kernel's permission check as an authority oracle. Predictions in
`docs/prereg/permissions.md`."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from gps.oracles.permissions import gate_permits, kernel_permits

MODES = [0o644, 0o600, 0o444, 0o244, 0o400]


def _file_with_mode(root: Path, mode: int, size: int = 1) -> Path:
    path = root / "payload.bin"
    path.write_bytes(b"x" * size)
    os.chmod(path, mode)
    return path


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses the permission check")
@pytest.mark.parametrize("mode", MODES)
def test_write_agrees_on_every_mode(mode):
    """P1: gate authority and kernel agree for write."""
    with tempfile.TemporaryDirectory() as tmp:
        path = _file_with_mode(Path(tmp), mode)
        assert gate_permits(mode, write=True) == kernel_permits(path, write=True), oct(mode)


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses the permission check")
@pytest.mark.parametrize("mode", MODES)
def test_read_agrees_on_every_mode(mode):
    """P2: gate authority and kernel agree for read."""
    with tempfile.TemporaryDirectory() as tmp:
        path = _file_with_mode(Path(tmp), mode)
        assert gate_permits(mode, write=False) == kernel_permits(path, write=False), oct(mode)


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses the permission check")
def test_the_verdict_does_not_depend_on_content_or_size():
    """P4: only the mode matters."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        small = _file_with_mode(root, 0o444, size=1)
        assert not kernel_permits(small, write=True)

        big = root / "big.bin"
        big.write_bytes(b"x" * 1_000_000)
        os.chmod(big, 0o444)
        assert not kernel_permits(big, write=True)


def test_root_is_reported_not_silently_passed():
    """P3: as root every mode is writable, so the test must skip rather than claim a pass."""
    if os.geteuid() != 0:
        pytest.skip("not root; the bypass cannot be observed here")
    with tempfile.TemporaryDirectory() as tmp:
        path = _file_with_mode(Path(tmp), 0o444)
        assert kernel_permits(path, write=True) is True, "root bypasses the check"
