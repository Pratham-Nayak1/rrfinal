"""Independent Git blob identity and local content identity helpers.

Git blob identity here means the SHA-1 Git loose-object identity for a blob
header plus exact bytes. It is not commit or tree provenance, and it does not
claim support for another repository object format.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import hashlib
import re


class BlobIdentityStatus(StrEnum):
    VERIFIED = "verified"
    MISMATCH = "mismatch"
    MALFORMED = "malformed"
    UNSUPPORTED = "unsupported"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class BlobIdentity:
    retrieval_sha: str | None
    computed_sha: str | None
    local_sha256: str
    status: BlobIdentityStatus
    byte_length: int


def compute_git_blob_sha(raw_bytes: bytes) -> str:
    if not isinstance(raw_bytes, bytes):
        raise TypeError("raw_bytes must be bytes")
    header = f"blob {len(raw_bytes)}\0".encode("ascii")
    # Git blob identity uses SHA-1 per the Git specification; not used for security
    return hashlib.sha1(header + raw_bytes, usedforsecurity=False).hexdigest()


def verify_blob_identity(raw_bytes: bytes, retrieval_sha: str | None) -> BlobIdentity:
    if not isinstance(raw_bytes, bytes):
        raise TypeError("raw_bytes must be bytes")
    computed = compute_git_blob_sha(raw_bytes)
    local_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    if retrieval_sha is None or retrieval_sha == "":
        status = BlobIdentityStatus.UNAVAILABLE
    elif not isinstance(retrieval_sha, str) or not re.fullmatch(r"[0-9a-fA-F]+", retrieval_sha):
        status = BlobIdentityStatus.MALFORMED
    elif len(retrieval_sha) != 40:
        status = BlobIdentityStatus.UNSUPPORTED
    elif retrieval_sha.casefold() == computed:
        status = BlobIdentityStatus.VERIFIED
    else:
        status = BlobIdentityStatus.MISMATCH
    return BlobIdentity(retrieval_sha, computed, local_sha256, status, len(raw_bytes))
