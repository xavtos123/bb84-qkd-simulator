"""Channel statistics: noise, loss, intercept-resend, and the free-space formula."""

from __future__ import annotations

import math
import random

import pytest

from bb84sim.channel import (
    FreeSpaceParams,
    NoiseModel,
    conditional_qber,
    free_space_transmittance,
    hamming_fraction,
    sift,
    transmit,
)


def test_conditional_qber_formulas() -> None:
    assert conditional_qber(NoiseModel.BIT_FLIP, 0.05, eve=False) == 0.05
    assert conditional_qber(NoiseModel.DEPOLARIZING, 0.1, eve=False) == 0.05
    assert conditional_qber(NoiseModel.BIT_FLIP, 0.0, eve=True) == 0.25
    assert conditional_qber(NoiseModel.BIT_FLIP, 0.02, eve=True) == pytest.approx(0.26)
    assert conditional_qber(NoiseModel.DEPOLARIZING, 0.04, eve=True) == pytest.approx(0.25 + 0.01)


def test_bit_flip_and_depolarizing_qber_match_the_model() -> None:
    bit_flip = _observed_qber(NoiseModel.BIT_FLIP, 0.05, eve=False)
    depolarizing = _observed_qber(NoiseModel.DEPOLARIZING, 0.10, eve=False)
    assert bit_flip == pytest.approx(0.05, abs=0.015)
    assert depolarizing == pytest.approx(0.05, abs=0.015)


def test_loss_is_an_erasure_and_does_not_set_the_qber() -> None:
    rng = random.Random(4)
    transmission = transmit(
        20_000,
        rng,
        noise_model=NoiseModel.BIT_FLIP,
        noise_probability=0.02,
        loss_probability=0.3,
        eve_intercept_resend=False,
    )
    assert transmission.detected_count / transmission.pulses == pytest.approx(0.7, abs=0.02)
    sifted = sift(transmission)
    assert sifted.length / transmission.detected_count == pytest.approx(0.5, abs=0.03)
    assert hamming_fraction(sifted.alice_bits, sifted.bob_bits) == pytest.approx(0.02, abs=0.015)


def test_intercept_resend_qber_is_about_one_quarter() -> None:
    observed = _observed_qber(NoiseModel.BIT_FLIP, 0.0, eve=True)
    assert observed == pytest.approx(0.25, abs=0.02)


def test_free_space_transmittance_matches_the_documented_expression() -> None:
    params = FreeSpaceParams(
        distance_km=500.0,
        receiver_diameter_m=1.0,
        divergence_urad=10.0,
        atmospheric_db_per_km=0.0,
        optical_efficiency=1.0,
    )
    distance_m = 500_000.0
    radius = 0.5
    beam = 10e-6 * distance_m
    expected = 1.0 - math.exp(-2.0 * radius * radius / (beam * beam))
    assert free_space_transmittance(params) == pytest.approx(expected, rel=1e-12)
    assert free_space_transmittance(params) == pytest.approx(0.0198013266932447, rel=1e-12)

    with_optics = FreeSpaceParams(
        distance_km=10.0,
        receiver_diameter_m=1.0,
        divergence_urad=20.0,
        atmospheric_db_per_km=0.1,
        optical_efficiency=0.5,
    )
    eta = free_space_transmittance(with_optics)
    w = 20e-6 * 10_000.0
    geo = 1.0 - math.exp(-2.0 * 0.5 * 0.5 / (w * w))
    assert eta == pytest.approx(0.5 * 10 ** (-0.1 * 10.0 / 10.0) * geo, rel=1e-12)


def test_free_space_parameters_are_validated() -> None:
    with pytest.raises(ValueError):
        FreeSpaceParams(distance_km=0.0, receiver_diameter_m=1.0, divergence_urad=10.0)
    with pytest.raises(ValueError):
        FreeSpaceParams(
            distance_km=10.0, receiver_diameter_m=1.0, divergence_urad=10.0, optical_efficiency=1.2
        )


def test_free_space_sets_the_erasure_probability() -> None:
    params = FreeSpaceParams(distance_km=500.0, receiver_diameter_m=1.0, divergence_urad=10.0)
    eta = free_space_transmittance(params)
    transmission = transmit(
        20_000,
        random.Random(8),
        noise_model=NoiseModel.BIT_FLIP,
        noise_probability=0.0,
        loss_probability=0.0,
        eve_intercept_resend=False,
        free_space=params,
    )
    assert transmission.free_space_transmittance == pytest.approx(eta)
    assert transmission.loss_probability == pytest.approx(1.0 - eta)
    assert transmission.detected_count / transmission.pulses == pytest.approx(eta, abs=0.01)


def test_loss_and_free_space_together_are_rejected() -> None:
    params = FreeSpaceParams(distance_km=100.0, receiver_diameter_m=0.5, divergence_urad=15.0)
    with pytest.raises(ValueError):
        transmit(
            10,
            random.Random(0),
            noise_model=NoiseModel.BIT_FLIP,
            noise_probability=0.0,
            loss_probability=0.2,
            eve_intercept_resend=False,
            free_space=params,
        )


def _observed_qber(model: NoiseModel, noise: float, eve: bool) -> float:
    transmission = transmit(
        30_000,
        random.Random(3),
        noise_model=model,
        noise_probability=noise,
        loss_probability=0.0,
        eve_intercept_resend=eve,
    )
    sifted = sift(transmission)
    assert sifted.length > 1000
    return hamming_fraction(sifted.alice_bits, sifted.bob_bits)
