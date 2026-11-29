"""End-to-end sessions, including the cases that must abort."""

from __future__ import annotations

import random

import pytest

from bb84sim.channel import NoiseModel, SiftedKey
from bb84sim.pipeline import (
    ABORT_NO_KEY,
    ABORT_QBER,
    ABORT_VERIFICATION,
    ProtocolConfig,
    distill_sifted,
    run_bb84,
)
from bb84sim.privacy import secret_length_bits
from bb84sim.report import format_report


def test_low_noise_session_is_deterministic_and_keys_match() -> None:
    config = ProtocolConfig(
        pulses=4_000,
        seed=11,
        noise_model=NoiseModel.BIT_FLIP,
        noise_probability=0.01,
        loss_probability=0.0,
        verification_bits=16,
        privacy_margin_bits=32,
    )
    first = run_bb84(config)
    second = run_bb84(config)
    assert first.abort_reason == "none"
    assert first.final_key_length > 0
    assert first.final_keys_equal is True
    assert first.alice_final_key == second.alice_final_key
    assert first.bob_final_key == second.bob_final_key
    assert first.to_dict() == second.to_dict()
    assert first.formula_secret_length == first.final_key_length
    assert first.final_key_length == secret_length_bits(
        first.reconciled_length,
        first.cascade_leaked_bits,
        first.verification_leaked_bits,
        first.qber_estimate if first.qber_estimate is not None else 0.0,
        first.privacy_margin_bits,
    )
    assert "alice_final_key" not in first.to_dict()
    assert first.qber_estimate == pytest.approx(0.01, abs=0.015)
    text = format_report(first)
    assert str(first.sifted_length) in text
    assert "secret key rate per pulse" in text
    assert "must not be used" in text


def test_eve_raises_qber_and_aborts_before_reconciliation() -> None:
    result = run_bb84(
        ProtocolConfig(
            pulses=4_000,
            seed=3,
            noise_model=NoiseModel.BIT_FLIP,
            noise_probability=0.0,
            eve_intercept_resend=True,
            sample_fraction=0.5,
        )
    )
    assert result.abort_reason == ABORT_QBER
    assert result.qber_estimate is not None
    assert 0.18 < result.qber_estimate < 0.32
    assert result.cascade_leaked_bits == 0
    assert result.final_key_length == 0
    assert result.final_keys_equal is None
    assert result.secret_key_rate_per_pulse == 0.0
    assert result.leaked_bits == 0


def test_clean_sample_does_not_reveal_hidden_even_errors() -> None:
    """Errors outside the sample must not be repaired by reading the other key.

    The public estimate is 0, so Cascade uses one block per pass. Six errors
    have even parity, every pass reports a match, and the verification tag
    rejects the strings.
    """

    alice = [0] * 8
    bob = [0, 0, 1, 1, 1, 1, 1, 1]
    config = ProtocolConfig(
        pulses=8,
        seed=0,
        min_sifted_bits=2,
        verification_bits=32,
        privacy_margin_bits=0,
    )
    result = distill_sifted(
        SiftedKey(tuple(alice), tuple(bob), tuple(range(8))),
        config,
        random.Random(0),
        sample_indices=[0, 1],
    )
    assert result.qber_estimate == 0.0
    assert result.qber_actual == pytest.approx(0.75)
    assert result.cascade_corrections == 0
    assert result.cascade_leaked_bits == 4
    assert result.abort_reason == ABORT_VERIFICATION
    assert result.verification_passed is False
    assert result.reconciled_keys_equal is False
    assert result.final_key_length == 0
    assert result.final_keys_equal is None


def test_all_errors_in_the_sample_abort_on_the_threshold() -> None:
    alice = tuple(0 for _ in range(40))
    bob = tuple(1 for _ in range(40))
    config = ProtocolConfig(pulses=40, seed=1, min_sifted_bits=2, abort_threshold=0.11)
    result = distill_sifted(
        SiftedKey(alice, bob, tuple(range(40))),
        config,
        random.Random(0),
    )
    assert result.qber_estimate == 1.0
    assert result.abort_reason == ABORT_QBER
    assert result.cascade_leaked_bits == 0
    assert result.reconciled_length == 0


def test_positive_verification_and_a_large_margin_yield_no_key() -> None:
    result = run_bb84(
        ProtocolConfig(
            pulses=2_000,
            seed=5,
            noise_model=NoiseModel.BIT_FLIP,
            noise_probability=0.0,
            privacy_margin_bits=10_000,
            verification_bits=8,
        )
    )
    assert result.verification_passed is True
    assert result.reconciled_keys_equal is True
    assert result.formula_secret_length is not None
    assert result.formula_secret_length < 0
    assert result.abort_reason == ABORT_NO_KEY
    assert result.final_key_length == 0
    assert result.final_keys_equal is None


def test_config_rejects_a_threshold_above_one_half() -> None:
    with pytest.raises(ValueError):
        ProtocolConfig(abort_threshold=0.6)
    with pytest.raises(ValueError):
        ProtocolConfig(sample_fraction=1.0)
