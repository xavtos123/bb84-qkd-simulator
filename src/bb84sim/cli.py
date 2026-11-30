"""Command-line entry point: ``bb84sim run`` and ``bb84sim satellite``."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from bb84sim.channel import FreeSpaceParams, NoiseModel
from bb84sim.pipeline import ProtocolConfig, run_bb84
from bb84sim.report import format_report
from bb84sim.satellite import (
    PIRANDOLA_800NM_ZENITH_TRANSMITTANCE,
    DownlinkConfig,
    SweepConfig,
    simulate_pass,
    write_pass_csv,
    write_pass_json,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bb84sim",
        description=(
            "Classical simulation of BB84 sifting, Cascade reconciliation, "
            "and Toeplitz privacy amplification. Not a quantum channel."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="simulate one BB84 session and print metrics")
    run.add_argument("--pulses", type=int, default=10_000)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument(
        "--noise-model",
        choices=[model.value for model in NoiseModel],
        default=NoiseModel.DEPOLARIZING.value,
    )
    run.add_argument(
        "--noise-probability",
        type=float,
        default=0.02,
        help=(
            "Bit-flip probability p. For the depolarizing model this is lambda, "
            "and the matched-basis error rate is lambda/2."
        ),
    )
    run.add_argument(
        "--loss",
        type=float,
        default=0.0,
        help="independent erasure probability; do not combine with --distance-km",
    )
    run.add_argument("--distance-km", type=float, default=None)
    run.add_argument("--receiver-diameter-m", type=float, default=None)
    run.add_argument("--divergence-urad", type=float, default=None)
    run.add_argument("--atmospheric-db-per-km", type=float, default=0.0)
    run.add_argument("--optical-efficiency", type=float, default=1.0)
    run.add_argument(
        "--eve",
        action="store_true",
        help="intercept-resend on every pulse before loss",
    )
    run.add_argument("--sample-fraction", type=float, default=0.1)
    run.add_argument("--abort-threshold", type=float, default=0.11)
    run.add_argument("--verification-bits", type=int, default=32)
    run.add_argument("--pa-margin", type=int, default=64)
    run.add_argument("--passes", type=int, default=4)
    run.add_argument("--min-sifted-bits", type=int, default=32)
    run.add_argument("--json", action="store_true", help="print metrics as JSON")
    _add_satellite_parser(sub)
    return parser


def _add_satellite_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    satellite = sub.add_parser(
        "satellite",
        help="downlink pass: link budget plus BB84, Cascade, and privacy amplification",
        description=(
            "Simplified satellite-to-ground downlink. Writes one row per elevation "
            "to CSV or JSON. Does not draw charts. Not a mission link budget and "
            "not a finite-key analysis. Defaults are documented in the README and "
            "in bb84sim.satellite.PARAMETER_NOTES."
        ),
    )
    satellite.add_argument("--output", type=Path, required=True, help="CSV or JSON path")
    satellite.add_argument(
        "--format",
        choices=("csv", "json"),
        default=None,
        help="output format; default is the --output suffix",
    )
    satellite.add_argument("--altitude-km", type=float, default=500.0)
    satellite.add_argument("--wavelength-nm", type=float, default=800.0)
    satellite.add_argument("--transmitter-waist-m", type=float, default=0.20)
    satellite.add_argument("--transmitter-aperture-m", type=float, default=0.70)
    satellite.add_argument("--receiver-aperture-m", type=float, default=0.80)
    satellite.add_argument("--receiver-optical-efficiency", type=float, default=1.0)
    satellite.add_argument("--detector-efficiency", type=float, default=0.4)
    satellite.add_argument("--dark-count-rate-hz", type=float, default=25.0)
    satellite.add_argument("--background-rate-hz", type=float, default=0.0)
    satellite.add_argument("--gate-width-s", type=float, default=1e-9)
    satellite.add_argument("--misalignment", type=float, default=0.0)
    satellite.add_argument("--pointing-loss-db", type=float, default=0.0)
    satellite.add_argument(
        "--zenith-transmittance",
        type=float,
        default=PIRANDOLA_800NM_ZENITH_TRANSMITTANCE,
    )
    satellite.add_argument("--earth-radius-km", type=float, default=6371.0)
    satellite.add_argument("--seed", type=int, default=1)
    satellite.add_argument("--samples", type=int, default=5)
    satellite.add_argument("--min-elevation-deg", type=float, default=20.0)
    satellite.add_argument("--pulses-per-sample", type=int, default=4_000)
    satellite.add_argument("--sample-fraction", type=float, default=0.1)
    satellite.add_argument("--abort-threshold", type=float, default=0.11)
    satellite.add_argument("--verification-bits", type=int, default=32)
    satellite.add_argument("--pa-margin", type=int, default=64)
    satellite.add_argument("--passes", type=int, default=4)
    satellite.add_argument("--min-sifted-bits", type=int, default=32)
    satellite.add_argument("--decoy-mu", type=float, default=0.8)
    satellite.add_argument("--error-correction-efficiency", type=float, default=1.0)
    satellite.add_argument("--sifting-factor", type=float, default=0.5)


def config_from_args(args: argparse.Namespace) -> ProtocolConfig:
    free_space = _free_space_from_args(args)
    return ProtocolConfig(
        pulses=args.pulses,
        seed=args.seed,
        noise_model=NoiseModel(args.noise_model),
        noise_probability=args.noise_probability,
        loss_probability=args.loss,
        free_space=free_space,
        eve_intercept_resend=args.eve,
        sample_fraction=args.sample_fraction,
        abort_threshold=args.abort_threshold,
        verification_bits=args.verification_bits,
        privacy_margin_bits=args.pa_margin,
        cascade_passes=args.passes,
        min_sifted_bits=args.min_sifted_bits,
    )


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            _run_session(args)
        elif args.command == "satellite":
            _run_satellite(args)
        else:
            parser.error(f"unknown command {args.command}")
    except ValueError as exc:
        parser.error(str(exc))


def _run_session(args: argparse.Namespace) -> None:
    config = config_from_args(args)
    result = run_bb84(config)
    if args.json:
        json.dump(result.to_dict(), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(format_report(result))


def _run_satellite(args: argparse.Namespace) -> None:
    fmt = _output_format(args)
    downlink = DownlinkConfig(
        altitude_m=args.altitude_km * 1000.0,
        wavelength_m=args.wavelength_nm * 1e-9,
        transmitter_waist_m=args.transmitter_waist_m,
        transmitter_aperture_diameter_m=args.transmitter_aperture_m,
        receiver_aperture_diameter_m=args.receiver_aperture_m,
        receiver_optical_efficiency=args.receiver_optical_efficiency,
        detector_efficiency=args.detector_efficiency,
        dark_count_rate_hz=args.dark_count_rate_hz,
        background_rate_hz=args.background_rate_hz,
        gate_width_s=args.gate_width_s,
        misalignment_error=args.misalignment,
        pointing_loss_db=args.pointing_loss_db,
        zenith_transmittance=args.zenith_transmittance,
        earth_radius_m=args.earth_radius_km * 1000.0,
    )
    sweep = SweepConfig(
        seed=args.seed,
        samples=args.samples,
        min_elevation_rad=math.radians(args.min_elevation_deg),
        pulses_per_sample=args.pulses_per_sample,
        sample_fraction=args.sample_fraction,
        abort_threshold=args.abort_threshold,
        verification_bits=args.verification_bits,
        privacy_margin_bits=args.pa_margin,
        cascade_passes=args.passes,
        min_sifted_bits=args.min_sifted_bits,
        error_correction_efficiency=args.error_correction_efficiency,
        signal_mean_photon_number=args.decoy_mu,
        sifting_factor=args.sifting_factor,
    )
    result = simulate_pass(downlink, sweep)
    if fmt == "csv":
        write_pass_csv(args.output, result)
    else:
        write_pass_json(args.output, result)
    print(f"wrote {args.output}")
    print(f"samples {len(result.samples)} seed {sweep.seed}")


def _output_format(args: argparse.Namespace) -> str:
    if args.format is not None:
        return str(args.format)
    suffix = args.output.suffix.lower()
    if suffix == ".csv":
        return "csv"
    if suffix == ".json":
        return "json"
    raise ValueError("pass --format csv or json, or use a .csv or .json output path")


def _free_space_from_args(args: argparse.Namespace) -> FreeSpaceParams | None:
    specified = [
        args.distance_km is not None,
        args.receiver_diameter_m is not None,
        args.divergence_urad is not None,
    ]
    if not any(specified):
        return None
    if not all(specified):
        raise ValueError(
            "--distance-km, --receiver-diameter-m, and --divergence-urad must be set together"
        )
    return FreeSpaceParams(
        distance_km=args.distance_km,
        receiver_diameter_m=args.receiver_diameter_m,
        divergence_urad=args.divergence_urad,
        atmospheric_db_per_km=args.atmospheric_db_per_km,
        optical_efficiency=args.optical_efficiency,
    )
