"""BB84 pipeline: transmit, sift, estimate QBER, reconcile, verify, compress.

Control flow uses only public data: the sample comparison, parity replies,
the verification tag, and the length formula. The Hamming distance of the
full sifted strings is computed after those decisions and stored as
``qber_actual`` for the report. Reconciliation failure is decided by the tag,
not by that comparison.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

from bb84sim.cascade import AliceParityChannel, reconcile
from bb84sim.channel import (
    FreeSpaceParams,
    NoiseModel,
    SiftedKey,
    Transmission,
    conditional_qber,
    hamming_fraction,
    sift,
    transmit,
)
from bb84sim.privacy import (
    DEFAULT_ABORT_QBER,
    asymptotic_secret_fraction,
    privacy_sacrifice_bits,
    secret_length_bits,
    tags_match,
    toeplitz_hash,
    toeplitz_seed_length,
)

ABORT_NONE = "none"
ABORT_SIFTED_TOO_SHORT = "sifted_key_too_short"
ABORT_QBER = "qber_above_abort_threshold"
ABORT_VERIFICATION = "reconciliation_verification_failed"
ABORT_NO_KEY = "non_positive_secret_length"


@dataclass(frozen=True)
class ProtocolConfig:
    """Inputs for one simulated BB84 session.

    ``loss_probability`` and ``free_space`` are alternatives. A non-zero loss
    together with ``free_space`` is rejected. Leaving loss at 0 and setting
    ``free_space`` uses the simplified transmittance as the erasure probability.
    """

    pulses: int = 10_000
    seed: int = 0
    noise_model: NoiseModel = NoiseModel.DEPOLARIZING
    noise_probability: float = 0.02
    loss_probability: float = 0.0
    free_space: FreeSpaceParams | None = None
    eve_intercept_resend: bool = False
    sample_fraction: float = 0.1
    abort_threshold: float = DEFAULT_ABORT_QBER
    verification_bits: int = 32
    privacy_margin_bits: int = 64
    cascade_passes: int = 4
    min_sifted_bits: int = 32

    def __post_init__(self) -> None:
        if self.pulses < 1:
            raise ValueError("pulses must be >= 1")
        if self.noise_model not in (NoiseModel.BIT_FLIP, NoiseModel.DEPOLARIZING):
            raise ValueError(f"unknown noise model {self.noise_model}")
        _unit_interval(self.noise_probability, "noise_probability")
        _unit_interval(self.loss_probability, "loss_probability")
        if not 0.0 < self.sample_fraction < 1.0:
            raise ValueError("sample_fraction must be in (0, 1)")
        if not 0.0 < self.abort_threshold <= 0.5:
            raise ValueError("abort_threshold must be in (0, 0.5]")
        if not 0 <= self.verification_bits <= 256:
            raise ValueError("verification_bits must be in 0..256")
        if self.privacy_margin_bits < 0:
            raise ValueError("privacy_margin_bits must be >= 0")
        if self.cascade_passes < 1:
            raise ValueError("cascade_passes must be >= 1")
        if self.min_sifted_bits < 2:
            raise ValueError("min_sifted_bits must be >= 2")
        if self.free_space is not None and self.loss_probability != 0.0:
            raise ValueError("set either loss_probability or free_space, not both")


@dataclass(frozen=True)
class ProtocolResult:
    """Metrics from one session. Final key bits are omitted from :meth:`to_dict`."""

    pulses: int
    seed: int
    noise_model: str
    noise_probability: float
    loss_probability: float
    free_space_transmittance: float | None
    eve_intercept_resend: bool
    model_conditional_qber: float
    detected_count: int
    sifted_length: int
    qber_sample_size: int
    qber_sample_errors: int
    qber_estimate: float | None
    qber_actual: float | None
    abort_reason: str
    post_sample_length: int
    reconciled_length: int
    cascade_leaked_bits: int
    verification_leaked_bits: int
    leaked_bits: int
    privacy_sacrifice_bits: int
    privacy_margin_bits: int
    formula_secret_length: int | None
    final_key_length: int
    final_keys_equal: bool | None
    reconciled_keys_equal: bool | None
    verification_passed: bool | None
    secret_key_rate_per_pulse: float
    secret_key_rate_per_sifted_bit: float
    asymptotic_rate_per_sifted_bit: float | None
    cascade_corrections: int
    cascade_block_size: int
    alice_final_key: tuple[int, ...]
    bob_final_key: tuple[int, ...]

    @property
    def aborted(self) -> bool:
        return self.abort_reason != ABORT_NONE

    def to_dict(self) -> dict[str, object]:
        """JSON-ready metrics. Key bits are not included."""

        return {
            "pulses": self.pulses,
            "seed": self.seed,
            "noise_model": self.noise_model,
            "noise_probability": self.noise_probability,
            "loss_probability": self.loss_probability,
            "free_space_transmittance": self.free_space_transmittance,
            "eve_intercept_resend": self.eve_intercept_resend,
            "model_conditional_qber": self.model_conditional_qber,
            "detected_count": self.detected_count,
            "sifted_length": self.sifted_length,
            "qber_sample_size": self.qber_sample_size,
            "qber_sample_errors": self.qber_sample_errors,
            "qber_estimate": self.qber_estimate,
            "qber_actual": self.qber_actual,
            "abort_reason": self.abort_reason,
            "aborted": self.aborted,
            "post_sample_length": self.post_sample_length,
            "reconciled_length": self.reconciled_length,
            "cascade_leaked_bits": self.cascade_leaked_bits,
            "verification_leaked_bits": self.verification_leaked_bits,
            "leaked_bits": self.leaked_bits,
            "privacy_sacrifice_bits": self.privacy_sacrifice_bits,
            "privacy_margin_bits": self.privacy_margin_bits,
            "formula_secret_length": self.formula_secret_length,
            "final_key_length": self.final_key_length,
            "final_keys_equal": self.final_keys_equal,
            "reconciled_keys_equal": self.reconciled_keys_equal,
            "verification_passed": self.verification_passed,
            "secret_key_rate_per_pulse": self.secret_key_rate_per_pulse,
            "secret_key_rate_per_sifted_bit": self.secret_key_rate_per_sifted_bit,
            "asymptotic_rate_per_sifted_bit": self.asymptotic_rate_per_sifted_bit,
            "cascade_corrections": self.cascade_corrections,
            "cascade_block_size": self.cascade_block_size,
        }


def run_bb84(config: ProtocolConfig) -> ProtocolResult:
    """Run one full session from a single ``random.Random`` seed."""

    rng = random.Random(config.seed)
    transmission = transmit(
        config.pulses,
        rng,
        noise_model=config.noise_model,
        noise_probability=config.noise_probability,
        loss_probability=config.loss_probability,
        eve_intercept_resend=config.eve_intercept_resend,
        free_space=config.free_space,
    )
    return distill_sifted(sift(transmission), config, rng, transmission)


def distill_sifted(
    sifted: SiftedKey,
    config: ProtocolConfig,
    rng: random.Random,
    transmission: Transmission | None = None,
    sample_indices: Sequence[int] | None = None,
) -> ProtocolResult:
    """Post-process an already sifted pair.

    ``sample_indices`` overrides the random QBER sample. The indices are
    public in the real protocol, so exposing them is not extra side
    information. Tests use the override to put every error outside the sample.
    """

    alice = list(sifted.alice_bits)
    bob = list(sifted.bob_bits)
    if len(alice) != len(bob):
        raise ValueError("sifted strings differ in length")
    for bit in alice + bob:
        if bit not in (0, 1):
            raise ValueError("sifted bits must be 0 or 1")

    n = len(alice)
    qber_actual = hamming_fraction(alice, bob) if n else None
    detected_count = transmission.detected_count if transmission is not None else 0
    loss_probability = (
        transmission.loss_probability if transmission is not None else config.loss_probability
    )
    model_qber = (
        transmission.model_conditional_qber
        if transmission is not None
        else conditional_qber(
            config.noise_model,
            config.noise_probability,
            config.eve_intercept_resend,
        )
    )
    transmittance = transmission.free_space_transmittance if transmission is not None else None
    common = dict(
        pulses=config.pulses,
        seed=config.seed,
        noise_model=config.noise_model.value,
        noise_probability=config.noise_probability,
        loss_probability=loss_probability,
        free_space_transmittance=transmittance,
        eve_intercept_resend=config.eve_intercept_resend,
        model_conditional_qber=model_qber,
        detected_count=detected_count,
        sifted_length=n,
        qber_actual=qber_actual,
        privacy_margin_bits=config.privacy_margin_bits,
    )

    if n < config.min_sifted_bits:
        return _result(common, abort_reason=ABORT_SIFTED_TOO_SHORT)

    sample = _choose_sample(n, config.sample_fraction, rng, sample_indices)
    sample_errors = sum(alice[i] != bob[i] for i in sample)
    qber_estimate = sample_errors / len(sample)
    keep = [i for i in range(n) if i not in set(sample)]
    alice_keep = [alice[i] for i in keep]
    bob_keep = [bob[i] for i in keep]
    sampled = dict(
        qber_sample_size=len(sample),
        qber_sample_errors=sample_errors,
        qber_estimate=qber_estimate,
        post_sample_length=len(keep),
        asymptotic_rate_per_sifted_bit=asymptotic_secret_fraction(qber_estimate),
    )

    if qber_estimate >= config.abort_threshold:
        return _result(common, abort_reason=ABORT_QBER, **sampled)

    channel = AliceParityChannel(alice_keep)
    cascade = reconcile(
        bob_keep,
        channel,
        qber_estimate,
        rng,
        passes=config.cascade_passes,
    )
    if channel.leaked_bits != cascade.leaked_bits:
        raise RuntimeError("parity-query count disagreed with the channel")
    verification_ok = tags_match(alice_keep, cascade.key, config.verification_bits)
    # Diagnostic only: not consulted by the branch below.
    reconciled_equal = cascade.key == tuple(alice_keep)
    reconciled = dict(
        reconciled_length=len(alice_keep),
        cascade_leaked_bits=cascade.leaked_bits,
        verification_leaked_bits=config.verification_bits,
        leaked_bits=cascade.leaked_bits + config.verification_bits,
        cascade_corrections=cascade.corrections,
        cascade_block_size=cascade.block_size_pass1,
        reconciled_keys_equal=reconciled_equal,
        verification_passed=verification_ok,
    )

    if not verification_ok:
        return _result(common, abort_reason=ABORT_VERIFICATION, **sampled, **reconciled)

    sacrifice = privacy_sacrifice_bits(len(alice_keep), qber_estimate)
    formula = secret_length_bits(
        len(alice_keep),
        cascade.leaked_bits,
        config.verification_bits,
        qber_estimate,
        config.privacy_margin_bits,
    )
    if formula <= 0:
        return _result(
            common,
            abort_reason=ABORT_NO_KEY,
            privacy_sacrifice_bits=sacrifice,
            formula_secret_length=formula,
            **sampled,
            **reconciled,
        )

    seed_bits = [rng.randrange(2) for _ in range(toeplitz_seed_length(len(alice_keep), formula))]
    alice_final = tuple(toeplitz_hash(alice_keep, formula, seed_bits))
    bob_final = tuple(toeplitz_hash(cascade.key, formula, seed_bits))
    return _result(
        common,
        abort_reason=ABORT_NONE,
        privacy_sacrifice_bits=sacrifice,
        formula_secret_length=formula,
        final_key_length=formula,
        final_keys_equal=alice_final == bob_final,
        alice_final_key=alice_final,
        bob_final_key=bob_final,
        **sampled,
        **reconciled,
    )


def _choose_sample(
    length: int,
    sample_fraction: float,
    rng: random.Random,
    sample_indices: Sequence[int] | None,
) -> list[int]:
    if sample_indices is not None:
        sample = [int(i) for i in sample_indices]
        if len(sample) == 0 or len(set(sample)) != len(sample):
            raise ValueError("sample_indices must be non-empty and unique")
        if any(i < 0 or i >= length for i in sample):
            raise ValueError("sample_indices out of range")
        if len(sample) >= length:
            raise ValueError("sample must leave at least one bit for reconciliation")
        return sample
    sample_size = int(round(sample_fraction * length))
    if sample_size < 1:
        sample_size = 1
    if sample_size >= length:
        sample_size = length - 1
    order = list(range(length))
    rng.shuffle(order)
    return order[:sample_size]


def _result(
    common: dict[str, object],
    *,
    abort_reason: str,
    qber_sample_size: int = 0,
    qber_sample_errors: int = 0,
    qber_estimate: float | None = None,
    post_sample_length: int = 0,
    reconciled_length: int = 0,
    cascade_leaked_bits: int = 0,
    verification_leaked_bits: int = 0,
    leaked_bits: int = 0,
    privacy_sacrifice_bits: int = 0,
    formula_secret_length: int | None = None,
    final_key_length: int = 0,
    final_keys_equal: bool | None = None,
    reconciled_keys_equal: bool | None = None,
    verification_passed: bool | None = None,
    asymptotic_rate_per_sifted_bit: float | None = None,
    cascade_corrections: int = 0,
    cascade_block_size: int = 0,
    alice_final_key: tuple[int, ...] = (),
    bob_final_key: tuple[int, ...] = (),
) -> ProtocolResult:
    pulses = int(common["pulses"])  # type: ignore[arg-type]
    sifted_length = int(common["sifted_length"])  # type: ignore[arg-type]
    per_pulse = final_key_length / pulses if pulses else 0.0
    per_sifted = final_key_length / sifted_length if sifted_length else 0.0
    return ProtocolResult(
        qber_sample_size=qber_sample_size,
        qber_sample_errors=qber_sample_errors,
        qber_estimate=qber_estimate,
        abort_reason=abort_reason,
        post_sample_length=post_sample_length,
        reconciled_length=reconciled_length,
        cascade_leaked_bits=cascade_leaked_bits,
        verification_leaked_bits=verification_leaked_bits,
        leaked_bits=leaked_bits,
        privacy_sacrifice_bits=privacy_sacrifice_bits,
        formula_secret_length=formula_secret_length,
        final_key_length=final_key_length,
        final_keys_equal=final_keys_equal,
        reconciled_keys_equal=reconciled_keys_equal,
        verification_passed=verification_passed,
        secret_key_rate_per_pulse=per_pulse,
        secret_key_rate_per_sifted_bit=per_sifted,
        asymptotic_rate_per_sifted_bit=asymptotic_rate_per_sifted_bit,
        cascade_corrections=cascade_corrections,
        cascade_block_size=cascade_block_size,
        alice_final_key=alice_final_key,
        bob_final_key=bob_final_key,
        **common,  # type: ignore[arg-type]
    )


def _unit_interval(value: float, name: str) -> None:
    if value != value or value < 0.0 or value > 1.0:
        raise ValueError(f"{name} must be in [0, 1], got {value}")
