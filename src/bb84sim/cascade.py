"""Original Cascade information reconciliation (Brassard and Salvail).

Bob's corrector receives only a parity channel. It never takes the other
party's key as an argument. Each parity bit published on that channel counts
as one leaked bit. Permutations are public randomness and are not counted.

The schedule is the original one: four passes by default, first block size
``ceil(0.73 / Q)`` (capped at the string length), and each later pass doubles
the block size (Brassard and Salvail, EUROCRYPT 1993; the integer ceiling is
the choice used by Martinez-Mateo, Elkouss, and Martin, arXiv:1407.3257).
Pass 1 is in natural order. Later passes apply a public shuffle. There is no
BICONF round, no sub-block reuse, and no LDPC code.

Cascade does not promise that every error disappears. A later verification
tag is what the pipeline trusts.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class ParityChannel(Protocol):
    """Answers with the parity (0 or 1) of the hidden string on ``indices``."""

    def parity(self, indices: Sequence[int]) -> int:
        """Return the XOR of the hidden bits at ``indices``."""


@dataclass(frozen=True)
class CascadeResult:
    """Bob's string after reconciliation, plus the leakage he caused."""

    key: tuple[int, ...]
    leaked_bits: int
    corrections: int
    block_size_pass1: int
    passes: int


@dataclass
class _Block:
    indices: list[int]
    odd: bool


class AliceParityChannel:
    """Parity oracle backed by one party's string.

    The only public operation is :meth:`parity`. The pipeline gives this object
    to :func:`reconcile`; the corrector is not given the string itself.
    """

    def __init__(self, key: Sequence[int]) -> None:
        self._key = tuple(_bit(b) for b in key)
        self.leaked_bits = 0

    def parity(self, indices: Sequence[int]) -> int:
        parity = 0
        for index in indices:
            parity ^= self._key[index]
        self.leaked_bits += 1
        return parity


class _CountingChannel:
    def __init__(self, inner: ParityChannel) -> None:
        self._inner = inner
        self.calls = 0

    def parity(self, indices: Sequence[int]) -> int:
        self.calls += 1
        bit = self._inner.parity(indices)
        if bit not in (0, 1):
            raise ValueError("parity channel returned a non-bit")
        return bit


def initial_block_size(qber: float, length: int) -> int:
    """First-pass block size ``min(length, max(1, ceil(0.73 / Q)))``.

    A non-positive ``qber`` selects one block covering the whole string, which
    is the ``Q -> 0`` limit of the same schedule. The estimate can be zero
    when the public sample happened to contain no errors; Cascade then has
    very little parity information and may leave errors for verification.
    """

    if length < 0:
        raise ValueError("length must be >= 0")
    if length <= 1:
        return max(length, 0) if length != 1 else 1
    if math.isnan(qber) or qber < 0.0 or qber > 1.0:
        raise ValueError(f"qber must be in [0, 1], got {qber}")
    if qber == 0.0:
        return length
    size = math.ceil(0.73 / qber)
    if size < 1:
        size = 1
    if size > length:
        size = length
    return size


def reconcile(
    bob_key: Sequence[int],
    channel: ParityChannel,
    qber: float,
    rng: random.Random,
    passes: int = 4,
) -> CascadeResult:
    """Run Cascade on a copy of ``bob_key``.

    ``qber`` sizes the blocks. It is the public estimate, not a count of
    errors, and this function cannot see the hidden string except by calling
    ``channel.parity``. ``rng`` supplies the public shuffles on passes after
    the first. ``bob_key`` is not modified.
    """

    if passes < 1:
        raise ValueError("passes must be >= 1")
    key = [_bit(b) for b in bob_key]
    n = len(key)
    block_size = initial_block_size(qber, n)
    counter = _CountingChannel(channel)
    if n == 0:
        return CascadeResult((), 0, 0, block_size, passes)

    blocks_by_pass: list[list[_Block]] = []
    locate: list[list[int]] = []
    corrections = 0

    def binary(indices: list[int]) -> int:
        """Flip one bit inside a block already known to have odd error parity."""

        block = indices
        while len(block) > 1:
            mid = (len(block) + 1) // 2
            left = block[:mid]
            if counter.parity(left) != _parity(key, left):
                block = left
            else:
                block = block[mid:]
        index = block[0]
        key[index] ^= 1
        return index

    odd: set[tuple[int, int]] = set()

    for pass_index in range(passes):
        size = block_size * (2**pass_index)
        if size > n:
            size = n
        if size < 1:
            size = 1
        order = list(range(n))
        if pass_index > 0:
            rng.shuffle(order)

        blocks: list[_Block] = []
        position_to_block = [-1] * n
        cursor = 0
        while cursor < n:
            chunk = order[cursor : cursor + size]
            block = _Block(indices=chunk, odd=counter.parity(chunk) != _parity(key, chunk))
            block_index = len(blocks)
            for position in chunk:
                position_to_block[position] = block_index
            if block.odd:
                odd.add((pass_index, block_index))
            blocks.append(block)
            cursor += size
        blocks_by_pass.append(blocks)
        locate.append(position_to_block)

        steps = 0
        while odd:
            steps += 1
            if steps > n + 1:
                raise RuntimeError(
                    "Cascade exceeded one correction per bit; parity invariant failed"
                )
            chosen = min(
                odd, key=lambda item: (len(blocks_by_pass[item[0]][item[1]].indices), item)
            )
            odd.discard(chosen)
            pass_id, block_index = chosen
            block = blocks_by_pass[pass_id][block_index]
            if not block.odd:
                continue
            corrected = binary(block.indices)
            corrections += 1
            for earlier in range(len(blocks_by_pass)):
                owner = locate[earlier][corrected]
                owner_block = blocks_by_pass[earlier][owner]
                owner_block.odd = not owner_block.odd
                if owner_block.odd:
                    odd.add((earlier, owner))
                else:
                    odd.discard((earlier, owner))

        if any(block.odd for group in blocks_by_pass for block in group):
            raise RuntimeError("Cascade finished a pass with an odd-parity block still open")

    return CascadeResult(
        key=tuple(key),
        leaked_bits=counter.calls,
        corrections=corrections,
        block_size_pass1=block_size,
        passes=passes,
    )


def _parity(bits: Sequence[int], indices: Sequence[int]) -> int:
    parity = 0
    for index in indices:
        parity ^= bits[index]
    return parity


def _bit(bit: int) -> int:
    if bit not in (0, 1):
        raise ValueError(f"key bits must be 0 or 1, got {bit}")
    return bit
