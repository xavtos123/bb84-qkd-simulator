"""Binary entropy, verification tags, Toeplitz hashing, and the secret-length formula.

The secret-length expression implemented here is a finite-block simplification of
the asymptotic Shor–Preskill rate ``1 - 2 h(Q)``. It is not a composable
finite-key security proof (see Tomamichel, Lim, Gisin, and Renner, Nature
Communications 3, 634, 2012).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence

# One-way BB84 post-processing yields no asymptotic key once h(Q) = 1/2.
# The simulator's default abort threshold is the nearby round value 0.11;
# ``asymptotic_qber_threshold`` is the root itself.
DEFAULT_ABORT_QBER = 0.11


def binary_entropy(q: float) -> float:
    """Binary Shannon entropy ``h(q)`` in bits.

    ``h(0) = h(1) = 0`` and ``h(1/2) = 1``. Values outside ``[0, 1]`` raise
    ``ValueError``.
    """

    if q < 0.0 or q > 1.0 or math.isnan(q):
        raise ValueError(f"q must be in [0, 1], got {q}")
    if q == 0.0 or q == 1.0:
        return 0.0
    return -q * math.log2(q) - (1.0 - q) * math.log2(1.0 - q)


def asymptotic_secret_fraction(qber: float) -> float:
    """Asymptotic Shor–Preskill fraction per sifted bit, ``max(0, 1 - 2 h(Q))``.

    This is the infinite-block, one-way rate against collective attacks when
    the bit and phase error rates are both ``Q`` (Shor and Preskill, Physical
    Review Letters 85, 441, 2000). It is a reference value, not the length this
    simulator extracts from a finite block.
    """

    return max(0.0, 1.0 - 2.0 * binary_entropy(qber))


def asymptotic_qber_threshold(tol: float = 1e-12) -> float:
    """QBER at which ``1 - 2 h(Q)`` crosses zero (``h(Q) = 1/2``)."""

    if tol <= 0.0:
        raise ValueError("tol must be positive")
    lo = 0.0
    hi = 0.5
    while hi - lo > tol:
        mid = (lo + hi) / 2.0
        if binary_entropy(mid) < 0.5:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def secret_length_bits(
    reconciled_length: int,
    leaked_parity_bits: int,
    leaked_verification_bits: int,
    qber_estimate: float,
    privacy_margin_bits: int,
) -> int:
    """Finite-block simplification of the BB84 secret length.

    .. code-block:: text

        ell = n - leak_EC - leak_EV - ceil(n * h(Q_hat)) - s

    ``n`` is the reconciled length: sifted bits left after the QBER sample is
    removed. ``leak_EC`` is the number of Cascade parity bits Alice publishes.
    ``leak_EV`` is the verification-tag length in bits. ``h`` is the binary
    entropy, and ``s`` is a constant margin (``privacy_margin_bits``).

    The term ``ceil(n * h(Q_hat))`` is the privacy-amplification sacrifice
    standing in for one ``h(Q)`` in the asymptotic rate ``1 - 2 h(Q)``. The
    other ``h(Q)`` is replaced by the observed classical leakage
    ``leak_EC + leak_EV``, which for Cascade is larger than the Shannon limit
    ``n h(Q)``. The QBER sample is not subtracted again: those bits are
    revealed in full and already removed from ``n``.

    The return value is the raw expression and may be negative. Callers must
    not emit a key when it is not positive. Negative results are not clamped,
    so tests can see the deficit.

    What this is not: a Renner/Tomamichel composable finite-key bound, a
    phase-error confidence interval, or a proof that covers two-way Cascade.
    Cascade is two-way; the Shor–Preskill rate is a one-way result. Using the
    counted Cascade leak together with ``n h(Q_hat)`` is an engineering
    estimate. The constant ``s`` is not an epsilon-security term.
    """

    if reconciled_length < 0:
        raise ValueError("reconciled_length must be >= 0")
    if leaked_parity_bits < 0 or leaked_verification_bits < 0 or privacy_margin_bits < 0:
        raise ValueError("leak and margin counts must be >= 0")
    sacrifice = math.ceil(reconciled_length * binary_entropy(qber_estimate))
    return (
        reconciled_length
        - leaked_parity_bits
        - leaked_verification_bits
        - sacrifice
        - privacy_margin_bits
    )


def privacy_sacrifice_bits(reconciled_length: int, qber_estimate: float) -> int:
    """``ceil(n * h(Q_hat))``, the privacy-amplification term in the formula."""

    if reconciled_length < 0:
        raise ValueError("reconciled_length must be >= 0")
    return math.ceil(reconciled_length * binary_entropy(qber_estimate))


def verification_tag(bits: Sequence[int], nbits: int) -> int:
    """First ``nbits`` bits of SHA-256 over the raw 0/1 byte string.

    The tag is an error-detection code, not the privacy-amplification hash.
    Publishing it leaks at most ``nbits`` bits; the pipeline counts that full
    length. ``nbits`` must be in ``0..256``.
    """

    if nbits < 0 or nbits > 256:
        raise ValueError(f"verification width must be in 0..256, got {nbits}")
    payload = bytes(_as_bit(b) for b in bits)
    if nbits == 0:
        return 0
    digest = hashlib.sha256(payload).digest()
    value = int.from_bytes(digest, "big")
    return value >> (256 - nbits)


def tags_match(alice_bits: Sequence[int], bob_bits: Sequence[int], nbits: int) -> bool:
    """Return whether the verification tags of the two strings agree."""

    return verification_tag(alice_bits, nbits) == verification_tag(bob_bits, nbits)


def toeplitz_seed_length(input_length: int, output_length: int) -> int:
    """Public random bits that specify an output-by-input Toeplitz matrix."""

    if input_length < 0 or output_length < 0:
        raise ValueError("lengths must be >= 0")
    if output_length == 0 or input_length == 0:
        return 0
    return input_length + output_length - 1


def toeplitz_hash(key: Sequence[int], output_length: int, seed_bits: Sequence[int]) -> list[int]:
    """Universal-2 hash implemented by a random binary Toeplitz matrix over GF(2).

    The matrix ``T`` has shape ``(output_length, n)`` with constant diagonals.
    Diagonal ``j - i`` is ``seed_bits[j - i + output_length - 1]``. The seed is
    public randomness shared by both parties; it is not secret-key leakage.
    Output bit ``i`` is the GF(2) dot product of row ``i`` with ``key``.

    A random Toeplitz family is a standard universal-2 hash used for privacy
    amplification (Hayashi and Tsurumaru, arXiv:1107.0589). This uses the plain
    Toeplitz matrix, not the modified ``[I | T]`` construction. An all-zero
    seed is an allowed draw; the constant margin in the length formula is not
    a fix for that negligible failure probability.
    """

    n = len(key)
    if output_length < 0:
        raise ValueError("output_length must be >= 0")
    if output_length == 0:
        return []
    if n == 0:
        raise ValueError("cannot hash an empty string to a positive length")
    expected = toeplitz_seed_length(n, output_length)
    if len(seed_bits) != expected:
        raise ValueError(f"Toeplitz seed must have length {expected}, got {len(seed_bits)}")

    key_int = 0
    for index, bit in enumerate(key):
        if _as_bit(bit):
            key_int |= 1 << index

    # Row 0, column j is seed[j + output_length - 1].
    row = 0
    base = output_length - 1
    for column in range(n):
        if _as_bit(seed_bits[base + column]):
            row |= 1 << column

    mask = (1 << n) - 1
    out: list[int] = []
    for row_index in range(output_length):
        out.append((row & key_int).bit_count() & 1)
        if row_index + 1 == output_length:
            break
        # T[i+1, j] = T[i, j-1] for j > 0, and T[i+1, 0] = seed[output_length - i - 2].
        new_lsb = _as_bit(seed_bits[output_length - row_index - 2])
        row = (row << 1) & mask
        if new_lsb:
            row |= 1
    return out


def _as_bit(bit: int) -> int:
    if bit not in (0, 1):
        raise ValueError(f"bit must be 0 or 1, got {bit}")
    return bit
