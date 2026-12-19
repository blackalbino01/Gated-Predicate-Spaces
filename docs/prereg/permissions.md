# Pre-registration: the kernel's permission check as an authority oracle

`gps/analysis/errno_map.py` classifies `EACCES`, `EPERM` and `EROFS` as `C3`, reading
authority as an invariant: a write is admissible only if the state permits it. This tests
that reading against the kernel that produces those codes.

## Predictions

1. For a non-root process, writing to a file raises `PermissionError` exactly when the
   mode lacks the owner write bit. Modes `0o644`, `0o600`, `0o444`, `0o244`, `0o400`.
2. Reading raises `PermissionError` exactly when the mode lacks the owner read bit.
3. As root, prediction 1 fails for every mode, because root bypasses the check. The test
   must *skip* rather than pass silently: a skipped check reported as a pass is the failure
   mode this project exists to avoid.
4. The kernel's answer depends only on the mode, not on the file's content or size.

## Falsifier

Any mode where the gate's authority predicate and the kernel's answer disagree, at
`euid != 0`.

## Result

Confirmed. `tests/test_permissions_conformance.py`, at `euid != 0`.

- P1: the gate and the kernel agree on write for all five modes, including `0o244` — group
  write without owner write, which is the case a naive "has a write bit" test would get
  wrong.
- P2: agreement on read for all five modes.
- P3: the root branch is *not exercised* in this environment. The test skips when
  `geteuid() == 0`, and a separate test asserts the bypass only when running as root. On
  a normal CI runner this means one test is skipped, and the skip is visible rather than
  absorbed into a pass.
- P4: a 1-byte file and a 1 MB file with the same mode produce the same verdict.

This supports the classification of `EACCES`, `EPERM` and `EROFS` as `C3`: authority
behaves as an invariant on the state, not as a separate condition.
