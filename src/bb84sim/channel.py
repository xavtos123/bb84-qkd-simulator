"""Stochastic model of BB84 preparation, loss, noise, and intercept-resend.

The objects here are classical bits. A "qubit" is a pair ``(bit, basis)``.
Loss is an independent erasure. Noise is applied only when Bob measures in
the same basis as the state he received. Nothing in this module is a
solution of a master equation, a Fock-space loss channel, or a link budget.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum


class NoiseModel(Enum):
    """How a received qubit is disturbed when Bob's basis matches its preparation."""

    BIT_FLIP = "bit_flip"
    DEPOLARIZING = "depolarizing"


@dataclass(frozen=True)
class FreeSpaceParams:
    """Inputs to the simplified far-field free-space transmittance.

    ``divergence_urad`` is the far-field 1/e^2 half-angle in microradians.
    ``atmospheric_db_per_km`` is a lumped Beer–Lambert coefficient, not a
    layered atmospheric profile. ``optical_efficiency`` folds together every
    constant optical loss the user wants to assume.
    """

    distance_km: float
    receiver_diameter_m: float
    divergence_urad: float
    atmospheric_db_per_km: float = 0.0
    optical_efficiency: float = 1.0

    def __post_init__(self) -> None:
        if self.distance_km <= 0.0:
            raise ValueError("distance_km must be positive")
        if self.receiver_diameter_m <= 0.0:
            raise ValueError("receiver_diameter_m must be positive")
        if self.divergence_urad <= 0.0:
            raise ValueError("divergence_urad must be positive")
        if self.atmospheric_db_per_km < 0.0:
            raise ValueError("atmospheric_db_per_km must be >= 0")
        if not 0.0 <= self.optical_efficiency <= 1.0:
            raise ValueError("optical_efficiency must be in [0, 1]")


def free_space_transmittance(params: FreeSpaceParams) -> float:
    """Simplified far-field Gaussian collection efficiency.

    With range ``L`` in metres, receiver radius ``r``, and far-field 1/e^2
    beam radius ``w(L) = theta * L``:

    .. code-block:: text

        eta_geo = 1 - exp(-2 r^2 / w(L)^2)
        eta_atm = 10^(-alpha * L_km / 10)
        eta     = clip(eta_opt * eta_atm * eta_geo, 0, 1)

    Omitted on purpose: beam waist and near-field propagation, pointing
    jitter, turbulence and scintillation, background light, diffraction
    beyond this closed form, and detector effects. The result is a
    probability for a classical erasure, not a certified satellite link budget.
    """

    distance_m = params.distance_km * 1000.0
    theta_rad = params.divergence_urad * 1e-6
    radius_m = params.receiver_diameter_m / 2.0
    beam_radius_m = theta_rad * distance_m
    eta_geo = 1.0 - math.exp(-2.0 * radius_m * radius_m / (beam_radius_m * beam_radius_m))
    eta_atm = 10.0 ** (-params.atmospheric_db_per_km * params.distance_km / 10.0)
    eta = params.optical_efficiency * eta_atm * eta_geo
    if eta < 0.0:
        return 0.0
    if eta > 1.0:
        return 1.0
    return eta


def conditional_qber(noise_model: NoiseModel, noise_probability: float, eve: bool) -> float:
    """Model QBER given that the pulse was detected and the bases match.

    Bit-flip: the matched-basis bit flips with probability ``p``.
    Depolarizing: with probability ``lambda`` the qubit is replaced by the
    completely mixed state, so the matched-basis error probability is
    ``lambda / 2``. ``noise_probability`` stores ``p`` or ``lambda``.

    Intercept-resend: Eve measures in a uniformly random basis and resends
    the outcome. She mismatches Alice with probability 1/2; Bob, sifting on
    Alice's basis, then sees a uniformly random bit (error probability 1/2).
    When she matches, the resent state still suffers the channel error
    probability ``q``. The conditional QBER is ``0.25 + 0.5 * q``. With a
    noiseless channel this is exactly 1/4.
    """

    _check_probability(noise_probability, "noise_probability")
    if noise_model is NoiseModel.BIT_FLIP:
        channel_qber = noise_probability
    elif noise_model is NoiseModel.DEPOLARIZING:
        channel_qber = noise_probability / 2.0
    else:
        raise ValueError(f"unknown noise model {noise_model}")
    if eve:
        return 0.25 + 0.5 * channel_qber
    return channel_qber


@dataclass(frozen=True)
class Transmission:
    """One simulated exchange, before sifting."""

    alice_bits: tuple[int, ...]
    alice_bases: tuple[int, ...]
    bob_bits: tuple[int, ...]
    bob_bases: tuple[int, ...]
    detected: tuple[bool, ...]
    loss_probability: float
    model_conditional_qber: float
    free_space_transmittance: float | None

    @property
    def pulses(self) -> int:
        return len(self.alice_bits)

    @property
    def detected_count(self) -> int:
        return sum(self.detected)


def transmit(
    pulses: int,
    rng: random.Random,
    *,
    noise_model: NoiseModel,
    noise_probability: float,
    loss_probability: float,
    eve_intercept_resend: bool,
    free_space: FreeSpaceParams | None = None,
) -> Transmission:
    """Prepare ``pulses`` BB84 signals and sample Bob's detections.

    Random draws for pulse ``i``, in order, after Alice's bits and bases have
    already been drawn:

    1. If Eve is enabled, her basis, and her bit when that basis mismatches.
    2. The erasure coin.
    3. If the pulse is kept: Bob's basis, then either a matched-basis noise
       draw or a fresh random outcome when the bases differ.

    Eve sits at the transmitter. She measures every pulse and resends a pure
    BB84 state. Loss is applied to that resent state. Bob does not see a
    detection on an erased pulse, and erased pulses are dropped at sifting.
    """

    if pulses < 1:
        raise ValueError("pulses must be >= 1")
    _check_probability(noise_probability, "noise_probability")
    if free_space is not None and loss_probability != 0.0:
        raise ValueError("set either loss_probability or free_space, not both")
    transmittance: float | None = None
    if free_space is not None:
        transmittance = free_space_transmittance(free_space)
        loss = 1.0 - transmittance
    else:
        _check_probability(loss_probability, "loss_probability")
        loss = loss_probability

    alice_bits = [rng.randrange(2) for _ in range(pulses)]
    alice_bases = [rng.randrange(2) for _ in range(pulses)]
    bob_bits = [0] * pulses
    bob_bases = [0] * pulses
    detected = [False] * pulses
    model_qber = conditional_qber(noise_model, noise_probability, eve_intercept_resend)

    for index in range(pulses):
        state_bit = alice_bits[index]
        state_basis = alice_bases[index]
        if eve_intercept_resend:
            eve_basis = rng.randrange(2)
            if eve_basis == state_basis:
                eve_bit = state_bit
            else:
                eve_bit = rng.randrange(2)
            state_bit = eve_bit
            state_basis = eve_basis
        if rng.random() < loss:
            continue
        detected[index] = True
        bob_basis = rng.randrange(2)
        bob_bases[index] = bob_basis
        if bob_basis == state_basis:
            measured = _apply_matched_noise(state_bit, noise_model, noise_probability, rng)
        else:
            measured = rng.randrange(2)
        bob_bits[index] = measured

    return Transmission(
        alice_bits=tuple(alice_bits),
        alice_bases=tuple(alice_bases),
        bob_bits=tuple(bob_bits),
        bob_bases=tuple(bob_bases),
        detected=tuple(detected),
        loss_probability=loss,
        model_conditional_qber=model_qber,
        free_space_transmittance=transmittance,
    )


@dataclass(frozen=True)
class SiftedKey:
    alice_bits: tuple[int, ...]
    bob_bits: tuple[int, ...]
    pulse_indices: tuple[int, ...]

    @property
    def length(self) -> int:
        return len(self.alice_bits)


def sift(transmission: Transmission) -> SiftedKey:
    """Keep detections where Alice and Bob announced the same basis.

    Basis strings are treated as public. Discarded bits are not part of the
    key and are not counted as reconciliation leakage.
    """

    alice: list[int] = []
    bob: list[int] = []
    indices: list[int] = []
    for index, kept in enumerate(transmission.detected):
        if kept and transmission.alice_bases[index] == transmission.bob_bases[index]:
            alice.append(transmission.alice_bits[index])
            bob.append(transmission.bob_bits[index])
            indices.append(index)
    return SiftedKey(tuple(alice), tuple(bob), tuple(indices))


def hamming_fraction(left: Sequence[int], right: Sequence[int]) -> float:
    """Fraction of positions that differ. Empty strings return 0.0."""

    if len(left) != len(right):
        raise ValueError("strings must have the same length")
    if not left:
        return 0.0
    errors = sum(a != b for a, b in zip(left, right, strict=True))
    return errors / len(left)


def _apply_matched_noise(
    bit: int,
    noise_model: NoiseModel,
    noise_probability: float,
    rng: random.Random,
) -> int:
    if noise_model is NoiseModel.BIT_FLIP:
        if rng.random() < noise_probability:
            return bit ^ 1
        return bit
    if noise_model is NoiseModel.DEPOLARIZING:
        # Replacing the qubit by I/2 yields a uniform bit, hence error rate λ/2.
        if rng.random() < noise_probability:
            return rng.randrange(2)
        return bit
    raise ValueError(f"unknown noise model {noise_model}")


def _check_probability(value: float, name: str) -> None:
    if math.isnan(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{name} must be in [0, 1], got {value}")
