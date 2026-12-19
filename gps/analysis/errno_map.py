"""Every POSIX error the OS can report, classified against the five conditions.

The exhaustiveness question is usually answered with prose. This answers it with an
enumeration: ``errno`` is a real, independent, externally maintained vocabulary of the
ways an operation can fail, and it is right there in the standard library. If the five
conditions are exhaustive, every entry lands in exactly one bucket. If one does not,
that is a sixth condition or a broken claim.

Seven buckets, five of which are the conditions:

    C1  the snapshot or the link is stale        coupling lost
    C2  the system cannot proceed at the world's rate
    C3  the transition leaves the invariant region (capacity included)
    C4  the deliberation itself is unaffordable
    C5  the operation was interrupted, or cannot be undone

and two named exclusions, which are not conditions because they are not about
admissibility:

    PRECONDITION  the request was malformed — prior to the gate, which quantifies
                  over well-formed proposals
    WORLD_FAULT   the substrate itself misbehaved — outside the system's decision

A third bucket, OBSOLETE, holds constants that survive in headers with no defined
modern semantics. They are listed rather than silently dropped, because quietly
excluding the awkward cases is how an exhaustiveness argument becomes a story.
"""

from __future__ import annotations

import errno

CONDITIONS = ("C1", "C2", "C3", "C4", "C5")
EXCLUSIONS = ("PRECONDITION", "WORLD_FAULT", "OBSOLETE")

#: The capacity sub-family of C3: every one of these is literally `obligation > capacity`.
CAPACITY = frozenset(
    {
        "E2BIG", "EDQUOT", "EFBIG", "ELIBMAX", "EMFILE", "EMLINK", "ENAMETOOLONG",
        "ENFILE", "ENOBUFS", "ENOLCK", "ENOMEM", "ENOSPC", "ENOSR", "EOVERFLOW",
        "ETOOMANYREFS", "EUSERS", "EXFULL",
    }
)

BUCKETS: dict[str, frozenset[str]] = {
    "C1": frozenset(
        {
            "ECOMM", "ECONNABORTED", "ECONNREFUSED", "ECONNRESET", "EHOSTDOWN",
            "EHOSTUNREACH", "EIDRM", "EKEYEXPIRED", "EKEYREVOKED", "ENETDOWN",
            "ENETRESET", "ENETUNREACH", "ENOLINK", "ENONET", "ENOTCONN",
            "ENOTRECOVERABLE", "EPIPE", "EREMCHG", "EREMOTE", "ESHUTDOWN",
            "ESTALE", "ESTRPIPE", "ETIME",
        }
    ),
    "C2": frozenset(
        {"EAGAIN", "EALREADY", "EBUSY", "EDEADLK", "EDEADLOCK", "EINPROGRESS", "EWOULDBLOCK"}
    ),
    "C3": frozenset(
        {
            "E2BIG", "EACCES", "EADDRINUSE", "EADDRNOTAVAIL", "EAFNOSUPPORT", "EBADE",
            "EBADMSG", "EBADR", "EBADRQC", "EBADSLT", "ECHRNG", "EDOM", "EDQUOT",
            "EEXIST", "EFBIG", "EILSEQ", "EISCONN", "EISDIR", "EISNAM",
            "EKEYREJECTED", "ELIBMAX", "ELNRNG", "ELOOP", "EMEDIUMTYPE", "EMFILE",
            "EMLINK", "EMSGSIZE", "ENAMETOOLONG", "ENAVAIL", "ENFILE", "ENOBUFS", "ENODATA",
            "ENODEV", "ENOENT", "ENOKEY", "ENOLCK", "ENOMEDIUM", "ENOMEM", "ENOMSG",
            "ENOPROTOOPT", "ENOSPC", "ENOSR", "ENOSTR", "ENOTBLK", "ENOTDIR",
            "ENOTEMPTY", "ENOTNAM", "ENOTSOCK", "ENOTSUP", "ENOTUNIQ", "ENXIO",
            "EOPNOTSUPP", "EOVERFLOW", "EPERM", "EPFNOSUPPORT", "EPROTO",
            "EPROTONOSUPPORT", "EPROTOTYPE", "ERANGE", "EROFS", "ESOCKTNOSUPPORT",
            "ESRCH", "ESRMNT", "ETOOMANYREFS", "ETXTBSY", "EUNATCH", "EUSERS",
            "EXDEV", "EXFULL",
        }
    ),
    "C4": frozenset({"ETIMEDOUT"}),
    "C5": frozenset({"ECANCELED", "EINTR", "EOWNERDEAD", "ERESTART"}),
    "PRECONDITION": frozenset(
        {
            "EBADF", "EBADFD", "ECHILD", "EDESTADDRREQ", "EFAULT", "EINVAL",
            "ELIBACC", "ELIBBAD", "ELIBEXEC", "ELIBSCN", "ENOEXEC", "ENOSYS",
            "ENOTTY", "ESPIPE",
        }
    ),
    "WORLD_FAULT": frozenset({"EIO", "EREMOTEIO", "ERFKILL", "EUCLEAN"}),
    "OBSOLETE": frozenset(
        {
            "EADV", "EBFONT", "EDOTDOT", "EL2HLT", "EL2NSYNC", "EL3HLT", "EL3RST",
            "EMULTIHOP", "ENOANO", "ENOCSI", "ENOPKG",
        }
    ),
}


def all_constants() -> frozenset[str]:
    return frozenset(
        name for name in dir(errno) if name.isupper() and isinstance(getattr(errno, name), int)
    )


def assigned() -> frozenset[str]:
    return frozenset().union(*BUCKETS.values())


def residue() -> frozenset[str]:
    """Constants that fit none of the five conditions or the two exclusions."""
    return all_constants() - assigned()


def duplicated() -> frozenset[str]:
    """Constants claimed by more than one bucket — a classification error."""
    seen: set[str] = set()
    dupes: set[str] = set()
    for names in BUCKETS.values():
        for name in names:
            if name in seen:
                dupes.add(name)
            seen.add(name)
    return frozenset(dupes)


def unknown_to_platform() -> frozenset[str]:
    """Constants named in the table that this platform does not define."""
    return assigned() - all_constants()


def report() -> str:
    total = len(all_constants())
    lines = [f"errno constants on this platform: {total}", ""]
    for bucket, names in BUCKETS.items():
        share = 100.0 * len(names) / total
        lines.append(f"  {bucket:<13} {len(names):>3}  {share:5.1f}%")
    lines.append("")
    lines.append(f"  capacity ⊂ C3  {len(CAPACITY):>3}  {100.0 * len(CAPACITY) / total:5.1f}%")
    lines.append(f"  residue        {len(residue()):>3}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
