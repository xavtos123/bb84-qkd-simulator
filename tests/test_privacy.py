"""Entropy, the length formula, verification tags, and the Toeplitz hash."""

from __future__ import annotations

import math
import random

import pytest

from bb84sim.privacy import (
    asymptotic_qber_threshold,
    asymptotic_secret_fraction,
    binary_entropy,
    secret_length_bits,
    tags_match,
    toeplitz_hash,
    toeplitz_seed_length,
    verification_tag,
)


def test_binary_entropy_endpoints_and_known_value() -> None:
    assert binary_entropy(0.0) == 0.0
    assert binary_entropy(1.0) == 0.0
    assert binary_entropy(0.5) == 1.0
    assert binary_entropy(0.11) == pytest.approx(0.4999159582, abs=1e-9)
    with pytest.raises(ValueError):
        binary_entropy(1.1)


def test_asymptotic_rate_vanishes_near_eleven_percent() -> None:
    root = asymptotic_qber_threshold()
    assert 0.110 < root < 0.1101
    assert binary_entropy(root) == pytest.approx(0.5, abs=1e-9)
    assert asymptotic_secret_fraction(0.0) == 1.0
    assert asymptotic_secret_fraction(0.25) == 0.0
    assert asymptotic_secret_fraction(0.11) == pytest.approx(0.0001680837, abs=1e-9)


def test_secret_length_formula_is_the_documented_expression() -> None:
    # h(0.02) gives ceil(1000 * h) = 142, so 1000 - 400 - 32 - 142 - 64 = 362.
    assert secret_length_bits(1000, 400, 32, 0.02, 64) == 362
    assert secret_length_bits(10, 5, 5, 0.0, 5) == -5
    assert secret_length_bits(0, 0, 0, 0.0, 0) == 0
    with pytest.raises(ValueError):
        secret_length_bits(-1, 0, 0, 0.0, 0)


def test_verification_tag_detects_a_single_flip() -> None:
    bits = [0, 1, 1, 0, 1, 0, 0, 1]
    assert tags_match(bits, bits, 32)
    flipped = list(bits)
    flipped[3] ^= 1
    assert not tags_match(bits, flipped, 32)
    assert verification_tag(bits, 0) == 0
    assert verification_tag(bits, 32) == verification_tag(bits, 32)


def test_toeplitz_hand_vector_length_and_linearity() -> None:
    assert toeplitz_hash([1, 1, 0], 2, [1, 0, 1, 1]) == [1, 1]
    assert toeplitz_seed_length(3, 2) == 4
    assert toeplitz_hash([1, 0, 1], 0, []) == []
    with pytest.raises(ValueError):
        toeplitz_hash([1, 0], 2, [1, 0])

    rng = random.Random(5)
    n, ell = 12, 5
    seed = [rng.randrange(2) for _ in range(n + ell - 1)]
    left = [rng.randrange(2) for _ in range(n)]
    right = [rng.randrange(2) for _ in range(n)]
    summed = [a ^ b for a, b in zip(left, right, strict=True)]
    hashed_sum = toeplitz_hash(summed, ell, seed)
    xor_hashes = [
        a ^ b
        for a, b in zip(
            toeplitz_hash(left, ell, seed), toeplitz_hash(right, ell, seed), strict=True
        )
    ]
    assert hashed_sum == xor_hashes


def test_toeplitz_matches_direct_matrix_product() -> None:
    rng = random.Random(9)
    for n, ell in ((1, 1), (4, 1), (5, 7), (9, 3)):
        key = [rng.randrange(2) for _ in range(n)]
        seed = [rng.randrange(2) for _ in range(n + ell - 1)]
        direct: list[int] = []
        for row in range(ell):
            acc = 0
            for column, bit in enumerate(key):
                if seed[column - row + ell - 1]:
                    acc ^= bit
            direct.append(acc)
        assert toeplitz_hash(key, ell, seed) == direct


def test_secret_length_tracks_binary_entropy_ceiling() -> None:
    n = 250
    q = 0.05
    sacrifice = math.ceil(n * binary_entropy(q))
    assert secret_length_bits(n, 10, 4, q, 3) == n - 10 - 4 - sacrifice - 3
