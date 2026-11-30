"""Satellite downlink: geometry, noise, key rate, and one small pass."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import pytest

from bb84sim.cli import main
from bb84sim.pipeline import ABORT_QBER
from bb84sim.satellite import (
    CSV_COLUMNS,
    PIRANDOLA_800NM_ZENITH_TRANSMITTANCE,
    DownlinkConfig,
    SweepConfig,
    asymptotic_single_photon_rate_per_pulse,
    background_yield,
    decoy_state_gllp_rate_per_pulse,
    diffraction_transmittance,
    far_field_divergence_rad,
    kasten_young_airmass,
    link_budget,
    mean_motion_rad_s,
    pointing_transmittance,
    simulate_pass,
    single_photon_qber,
    slant_range_m,
    truncation_transmittance,
)

_EARTH = 6_371_000.0


def _demo_downlink() -> DownlinkConfig:
    """Illustrative weak beam and background, not a mission."""

    return DownlinkConfig(
        transmitter_waist_m=0.05,
        transmitter_aperture_diameter_m=0.30,
        receiver_aperture_diameter_m=0.80,
        detector_efficiency=0.5,
        dark_count_rate_hz=0.0,
        background_rate_hz=3.0e5,
        misalignment_error=0.01,
    )


def _demo_sweep() -> SweepConfig:
    return SweepConfig(
        seed=1,
        samples=3,
        min_elevation_rad=math.radians(10.0),
        pulses_per_sample=20_000,
        verification_bits=8,
        privacy_margin_bits=16,
        min_sifted_bits=16,
        sample_fraction=0.2,
    )


def test_diffraction_loss_grows_with_range() -> None:
    ranges = [1.0e3, 1.0e4, 5.0e4, 2.0e5, 1.0e6, 2.0e6]
    values = [
        diffraction_transmittance(
            wavelength_m=800e-9,
            waist_m=0.20,
            receiver_aperture_diameter_m=0.80,
            range_m=distance,
        )
        for distance in ranges
    ]
    assert all(0.0 < value < 1.0 for value in values)
    assert values == sorted(values, reverse=True)
    assert len(set(values)) == len(values)


def test_transmittance_stays_inside_the_unit_interval() -> None:
    config = DownlinkConfig(pointing_loss_db=40.0, background_rate_hz=1.0e7, misalignment_error=0.2)
    for degrees in (1.0, 10.0, 45.0, 90.0):
        budget = link_budget(config, math.radians(degrees))
        for value in (
            budget.eta_truncation,
            budget.eta_diffraction,
            budget.eta_atmosphere,
            budget.eta_pointing,
            budget.eta_receiver_optics,
            budget.eta_detector,
            budget.eta_system,
            budget.background_yield,
            budget.detection_probability,
            budget.qber_model,
        ):
            assert 0.0 <= value <= 1.0
        product = (
            budget.eta_truncation
            * budget.eta_diffraction
            * budget.eta_atmosphere
            * budget.eta_pointing
            * budget.eta_receiver_optics
            * budget.eta_detector
        )
        assert budget.eta_system == pytest.approx(product)


def test_slant_range_is_the_altitude_at_zenith_and_shrinks_as_elevation_rises() -> None:
    zenith = slant_range_m(500_000.0, math.pi / 2.0, _EARTH)
    assert zenith == pytest.approx(500_000.0)
    low = slant_range_m(500_000.0, math.radians(10.0), _EARTH)
    mid = slant_range_m(500_000.0, math.radians(40.0), _EARTH)
    assert low > mid > zenith


def test_airmass_follows_kasten_young_and_falls_toward_zenith() -> None:
    horizon = kasten_young_airmass(0.0)
    thirty = kasten_young_airmass(math.radians(30.0))
    zenith = kasten_young_airmass(math.pi / 2.0)
    assert horizon == pytest.approx(37.92, abs=0.02)
    assert thirty == pytest.approx(1.994, abs=0.01)
    assert zenith == pytest.approx(1.0, abs=0.001)
    elevations = [math.radians(deg) for deg in (0, 5, 15, 30, 60, 90)]
    masses = [kasten_young_airmass(elevation) for elevation in elevations]
    assert masses == sorted(masses, reverse=True)
    assert PIRANDOLA_800NM_ZENITH_TRANSMITTANCE == pytest.approx(math.exp(-0.033))


def test_qber_rises_as_the_signal_to_noise_ratio_falls() -> None:
    quiet = single_photon_qber(0.2, 0.0, 0.01)
    noisy = single_photon_qber(0.2, 0.05, 0.01)
    weaker = single_photon_qber(0.02, 0.05, 0.01)
    assert quiet == pytest.approx(0.01)
    assert noisy > quiet
    assert weaker > noisy
    assert weaker < 0.5

    calm = link_budget(DownlinkConfig(background_rate_hz=0.0), math.pi / 2.0)
    bright = link_budget(DownlinkConfig(background_rate_hz=1.0e8), math.pi / 2.0)
    low = link_budget(DownlinkConfig(background_rate_hz=1.0e8), math.radians(15.0))
    assert bright.qber_model > calm.qber_model
    assert low.eta_system < bright.eta_system
    assert low.qber_model > bright.qber_model


def test_key_rate_is_zero_past_the_abort_threshold() -> None:
    below = link_budget(
        DownlinkConfig(misalignment_error=0.02, dark_count_rate_hz=0.0), math.pi / 2.0
    )
    above = link_budget(
        DownlinkConfig(misalignment_error=0.2, dark_count_rate_hz=0.0), math.pi / 2.0
    )
    assert below.qber_model == pytest.approx(0.02)
    assert below.asymptotic_rate_per_pulse > 0.0
    assert below.decoy_asymptotic_rate_per_pulse > 0.0
    assert above.qber_model == pytest.approx(0.2)
    assert above.asymptotic_rate_per_pulse == 0.0
    assert above.decoy_asymptotic_rate_per_pulse == 0.0
    assert asymptotic_single_photon_rate_per_pulse(detection_probability=0.5, qber=0.11) == 0.0
    assert (
        decoy_state_gllp_rate_per_pulse(
            eta_system=0.1,
            y0=0.0,
            misalignment_error=0.2,
            mean_photon_number=0.5,
        )
        == 0.0
    )


def test_decoy_rate_matches_the_infinite_decoy_formula() -> None:
    eta = 0.1
    mu = 0.5
    gain = -math.expm1(-eta * mu)
    q1 = eta * mu * math.exp(-mu)
    expected = 0.5 * q1
    assert gain == pytest.approx(1.0 - math.exp(-eta * mu))
    assert decoy_state_gllp_rate_per_pulse(
        eta_system=eta,
        y0=0.0,
        misalignment_error=0.0,
        mean_photon_number=mu,
    ) == pytest.approx(expected)
    assert asymptotic_single_photon_rate_per_pulse(
        detection_probability=eta, qber=0.0
    ) == pytest.approx(0.5 * eta)


def test_truncation_pointing_and_divergence_match_their_formulas() -> None:
    waist = 0.2
    assert truncation_transmittance(waist, 2.0 * waist) == pytest.approx(1.0 - math.exp(-2.0))
    assert pointing_transmittance(0.0) == 1.0
    assert pointing_transmittance(10.0) == pytest.approx(0.1)
    assert far_field_divergence_rad(800e-9, waist) == pytest.approx(800e-9 / (math.pi * waist))
    assert background_yield(0.0, 0.0, 1e-9) == 0.0
    assert background_yield(25.0, 0.0, 1e-9) == pytest.approx(2.0 * 25.0 * 1e-9, rel=1e-6)


def test_pass_is_deterministic_symmetric_and_wired_to_the_erasure_channel() -> None:
    first = simulate_pass(_demo_downlink(), _demo_sweep())
    second = simulate_pass(_demo_downlink(), _demo_sweep())
    assert len(first.samples) == 3
    zenith = first.samples[1]
    assert zenith.link.elevation_rad == pytest.approx(math.pi / 2.0, abs=1e-9)
    assert first.samples[0].link.elevation_rad == pytest.approx(math.radians(10.0), abs=1e-6)
    assert first.samples[0].link.slant_range_m == pytest.approx(first.samples[2].link.slant_range_m)
    assert first.samples[0].time_from_closest_approach_s == pytest.approx(
        -first.samples[2].time_from_closest_approach_s
    )
    assert zenith.link.slant_range_m < first.samples[0].link.slant_range_m
    assert zenith.link.eta_system > first.samples[0].link.eta_system
    assert zenith.link.qber_model < first.samples[0].link.qber_model
    period = 2.0 * math.pi / mean_motion_rad_s(_EARTH + 500_000.0, 3.986004418e14)
    assert 90.0 * 60.0 < period < 100.0 * 60.0
    for left, right in zip(first.samples, second.samples, strict=True):
        assert left.session.alice_final_key == right.session.alice_final_key
        assert left.session.to_dict() == right.session.to_dict()
        assert left.session.noise_model == "bit_flip"
        assert left.session.free_space_transmittance is None
        assert left.session.loss_probability == pytest.approx(1.0 - left.link.detection_probability)
        assert left.session.model_conditional_qber == pytest.approx(left.link.qber_model)
        assert "alice_final_key" not in left.session.to_dict()


def test_small_pass_aborts_at_low_elevation_and_emits_a_key_at_zenith() -> None:
    result = simulate_pass(_demo_downlink(), _demo_sweep())
    for sample in (result.samples[0], result.samples[2]):
        assert sample.link.qber_model > 0.11
        assert sample.link.asymptotic_rate_per_pulse == 0.0
        assert sample.session.abort_reason == ABORT_QBER
        assert sample.session.cascade_leaked_bits == 0
        assert sample.session.final_key_length == 0
        assert sample.session.final_keys_equal is None
    zenith = result.samples[1]
    assert zenith.link.qber_model < 0.11
    assert zenith.link.asymptotic_rate_per_pulse > 0.0
    assert zenith.session.abort_reason == "none"
    assert zenith.session.cascade_leaked_bits > 0
    assert zenith.session.final_key_length > 0
    assert zenith.session.final_keys_equal is True
    assert zenith.session.verification_passed is True


def test_cli_writes_csv_and_json_without_key_bits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "pass.csv"
    json_path = tmp_path / "pass.json"
    common = [
        "--seed",
        "1",
        "--samples",
        "3",
        "--pulses-per-sample",
        "1500",
        "--misalignment",
        "0.4",
        "--sample-fraction",
        "0.5",
        "--pa-margin",
        "8",
        "--verification-bits",
        "8",
        "--min-sifted-bits",
        "8",
    ]
    main(["satellite", "--output", str(csv_path), *common])
    main(["satellite", "--output", str(json_path), "--format", "json", *common])
    text = csv_path.read_text(encoding="utf-8")
    assert text.splitlines()[0] == ",".join(CSV_COLUMNS)
    assert "alice_final_key" not in text
    with csv_path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3
    assert rows[0]["abort_reason"] == ABORT_QBER
    assert int(rows[0]["cascade_leaked_bits"]) == 0
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["finite_key"] is False
    assert payload["decoy_pulses_simulated"] is False
    assert "no finite-key analysis" in payload["disclaimer"]
    assert len(payload["samples"]) == 3
    assert "alice_final_key" not in json_path.read_text(encoding="utf-8")
    captured = capsys.readouterr().out
    assert f"wrote {csv_path}" in captured
    assert f"wrote {json_path}" in captured


def test_cli_rejects_an_unknown_output_suffix() -> None:
    with pytest.raises(SystemExit):
        main(["satellite", "--output", "pass.txt"])


def test_configs_reject_unphysical_values() -> None:
    with pytest.raises(ValueError):
        DownlinkConfig(transmitter_waist_m=0.0)
    with pytest.raises(ValueError):
        DownlinkConfig(pointing_loss_db=-1.0)
    with pytest.raises(ValueError):
        DownlinkConfig(misalignment_error=0.6)
    with pytest.raises(ValueError):
        SweepConfig(error_correction_efficiency=0.5)
    with pytest.raises(ValueError):
        slant_range_m(500_000.0, 0.0, _EARTH)
    with pytest.raises(ValueError):
        link_budget(DownlinkConfig(), 0.0)
