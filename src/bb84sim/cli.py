"""Command-line entry point: ``bb84sim run``."""

from __future__ import annotations

import argparse
import json
import sys

from bb84sim.channel import FreeSpaceParams, NoiseModel
from bb84sim.pipeline import ProtocolConfig, run_bb84
from bb84sim.report import format_report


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
    return parser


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
    if args.command != "run":
        parser.error(f"unknown command {args.command}")
    try:
        config = config_from_args(args)
        result = run_bb84(config)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        json.dump(result.to_dict(), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(format_report(result))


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
