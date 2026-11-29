"""Cascade must correct from parity replies and must fail closed when it cannot."""

from __future__ import annotations

import inspect
import random

import pytest

from bb84sim.cascade import AliceParityChannel, initial_block_size, reconcile


def test_initial_block_size_follows_original_schedule() -> None:
    assert initial_block_size(0.125, 8) == 6
    assert initial_block_size(0.4, 8) == 2
    assert initial_block_size(0.01, 1000) == 73
    assert initial_block_size(0.0, 8) == 8
    assert initial_block_size(0.5, 100) == 2
    with pytest.raises(ValueError):
        initial_block_size(-0.1, 8)


def test_single_error_is_corrected_from_parities_only() -> None:
    alice = [1, 0, 1, 1, 0, 0, 1, 0]
    bob = [1, 0, 0, 1, 0, 0, 1, 0]
    channel = AliceParityChannel(alice)
    result = reconcile(bob, channel, qber=0.125, rng=random.Random(0), passes=4)
    assert result.key == tuple(alice)
    assert result.corrections == 1
    assert result.leaked_bits == 7
    assert result.block_size_pass1 == 6
    assert channel.leaked_bits == 7
    assert bob == [1, 0, 0, 1, 0, 0, 1, 0]


def test_cascade_backtrack_corrects_an_even_block_from_a_later_pass() -> None:
    alice = [0, 0, 0, 0, 0, 0, 0, 0]
    bob = [1, 1, 0, 0, 0, 0, 0, 0]

    class ScriptedShuffle:
        def __init__(self, permutation: list[int]) -> None:
            self.permutation = permutation
            self.calls = 0

        def shuffle(self, values: list[int]) -> None:
            self.calls += 1
            values[:] = self.permutation

    scripted = ScriptedShuffle([0, 2, 3, 4, 1, 5, 6, 7])
    result = reconcile(list(bob), AliceParityChannel(alice), qber=0.4, rng=scripted, passes=2)  # type: ignore[arg-type]
    assert scripted.calls == 1
    assert result.block_size_pass1 == 2
    assert result.corrections == 2
    assert result.leaked_bits == 9
    assert result.key == tuple(alice)


def test_one_pass_leaves_a_double_error_untouched() -> None:
    """An even number of errors in every block is invisible to parity checks."""

    alice = [0, 0, 0, 0]
    bob = [1, 1, 0, 0]
    result = reconcile(bob, AliceParityChannel(alice), qber=0.4, rng=random.Random(0), passes=1)
    assert result.corrections == 0
    assert result.leaked_bits == 2
    assert result.key == tuple(bob)


def test_parity_echo_does_not_flip_bits() -> None:
    bob = [1, 0, 0, 1, 0, 1]

    class Echo:
        def parity(self, indices: list[int]) -> int:
            parity = 0
            for index in indices:
                parity ^= bob[index]
            return parity

    result = reconcile(bob, Echo(), qber=0.2, rng=random.Random(1), passes=3)
    assert result.corrections == 0
    assert result.key == tuple(bob)
    assert result.leaked_bits > 0


def test_random_errors_are_corrected_without_a_key_attribute() -> None:
    source = inspect.getsource(reconcile)
    assert "alice" not in source.lower()
    assert "._key" not in source
    assert "__closure__" not in source

    rng = random.Random(123)
    length = 1500
    alice = [rng.randrange(2) for _ in range(length)]
    bob = [bit ^ (1 if rng.random() < 0.03 else 0) for bit in alice]
    hidden = list(alice)

    def parity(indices: list[int]) -> int:
        value = 0
        for index in indices:
            value ^= hidden[index]
        parity.calls += 1  # type: ignore[attr-defined]
        return value

    parity.calls = 0  # type: ignore[attr-defined]

    class Channel:
        pass

    channel = Channel()
    channel.parity = parity  # type: ignore[attr-defined]
    assert not hasattr(channel, "key")
    original = list(bob)
    result = reconcile(bob, channel, qber=0.03, rng=random.Random(7), passes=4)  # type: ignore[arg-type]
    assert result.key == tuple(alice)
    assert result.leaked_bits == parity.calls  # type: ignore[attr-defined]
    assert result.leaked_bits > 0
    assert bob == original


def test_reconcile_rejects_non_bits_and_empty_input() -> None:
    assert reconcile([], AliceParityChannel([]), qber=0.0, rng=random.Random(0)).key == ()
    with pytest.raises(ValueError):
        reconcile([0, 2], AliceParityChannel([0, 0]), qber=0.1, rng=random.Random(0))
