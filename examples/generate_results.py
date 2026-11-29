"""Sweep the simulator and write the table and plot cited by the README.

    python examples/generate_results.py --pulses 20000 --seed 7 --out-dir results

Every figure and table this script writes is computed by ``run_bb84``.
Re-running it with the same arguments reproduces the artifacts.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from bb84sim.channel import FreeSpaceParams, NoiseModel
from bb84sim.pipeline import ProtocolConfig, ProtocolResult, run_bb84
from bb84sim.privacy import asymptotic_qber_threshold, asymptotic_secret_fraction

# Bit-flip probabilities for the comparable sweep. 0.12 is above the abort threshold.
SWEEP_NOISE = (0.0, 0.01, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pulses", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out-dir", type=Path, default=Path("results"))
    parser.add_argument("--free-space-pulses", type=int, default=100_000)
    args = parser.parse_args()

    os.environ.setdefault("MPLBACKEND", "Agg")

    base = dict(
        seed=args.seed,
        sample_fraction=0.1,
        abort_threshold=0.11,
        verification_bits=32,
        privacy_margin_bits=64,
        cascade_passes=4,
        min_sifted_bits=32,
    )
    sweep = [
        run_bb84(
            ProtocolConfig(
                pulses=args.pulses,
                noise_model=NoiseModel.BIT_FLIP,
                noise_probability=noise,
                loss_probability=0.0,
                eve_intercept_resend=False,
                **base,
            )
        )
        for noise in SWEEP_NOISE
    ]
    extras = [
        (
            "depolarizing lambda=0.04 (matched-basis QBER = lambda/2)",
            run_bb84(
                ProtocolConfig(
                    pulses=args.pulses,
                    noise_model=NoiseModel.DEPOLARIZING,
                    noise_probability=0.04,
                    loss_probability=0.0,
                    eve_intercept_resend=False,
                    **base,
                )
            ),
        ),
        (
            "bit-flip p=0 with intercept-resend",
            run_bb84(
                ProtocolConfig(
                    pulses=args.pulses,
                    noise_model=NoiseModel.BIT_FLIP,
                    noise_probability=0.0,
                    loss_probability=0.0,
                    eve_intercept_resend=True,
                    **base,
                )
            ),
        ),
        (
            "bit-flip p=0.02 with erasure probability 0.5",
            run_bb84(
                ProtocolConfig(
                    pulses=args.pulses,
                    noise_model=NoiseModel.BIT_FLIP,
                    noise_probability=0.02,
                    loss_probability=0.5,
                    eve_intercept_resend=False,
                    **base,
                )
            ),
        ),
        (
            "simplified far-field downlink, bit-flip p=0.01",
            run_bb84(
                ProtocolConfig(
                    pulses=args.free_space_pulses,
                    noise_model=NoiseModel.BIT_FLIP,
                    noise_probability=0.01,
                    loss_probability=0.0,
                    free_space=FreeSpaceParams(
                        distance_km=500.0,
                        receiver_diameter_m=1.0,
                        divergence_urad=10.0,
                        atmospheric_db_per_km=0.0,
                        optical_efficiency=0.5,
                    ),
                    eve_intercept_resend=False,
                    **base,
                )
            ),
        ),
    ]

    payload = {
        "pulses": args.pulses,
        "seed": args.seed,
        "free_space_pulses": args.free_space_pulses,
        "asymptotic_qber_threshold": asymptotic_qber_threshold(),
        "post_processing": {
            "sample_fraction": base["sample_fraction"],
            "abort_threshold": base["abort_threshold"],
            "verification_bits": base["verification_bits"],
            "privacy_margin_bits": base["privacy_margin_bits"],
            "cascade_passes": base["cascade_passes"],
            "min_sifted_bits": base["min_sifted_bits"],
        },
        "bit_flip_sweep": [row.to_dict() for row in sweep],
        "extra_scenarios": [{"label": label, "result": row.to_dict()} for label, row in extras],
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "sweep.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    markdown = _markdown(args, payload["asymptotic_qber_threshold"], sweep, extras)
    (args.out_dir / "sweep.md").write_text(markdown, encoding="utf-8")
    _plot(sweep, args.out_dir / "key_rate_vs_qber.png", args.pulses, args.seed)
    print(markdown, end="")


def _markdown(
    args: argparse.Namespace,
    threshold: float,
    sweep: list[ProtocolResult],
    extras: list[tuple[str, ProtocolResult]],
) -> str:
    command = (
        "python3 examples/generate_results.py "
        f"--pulses {args.pulses} --seed {args.seed} "
        f"--free-space-pulses {args.free_space_pulses} --out-dir {args.out_dir}"
    )
    lines = [
        f"Command: `{command}`",
        "",
        "Post-processing for every row: sample fraction 0.1, abort if the sample "
        "QBER is at least 0.11, 4 Cascade passes, 32-bit verification tag, "
        "privacy margin 64 bits. The length formula is "
        "`n - leak_EC - leak_EV - ceil(n h(Q_hat)) - 64`.",
        "",
        "QBER where `1 - 2 h(Q)` crosses zero, from `asymptotic_qber_threshold()`: "
        f"`{threshold:.12f}`.",
        "",
        "### Bit-flip sweep, no eavesdropper, no loss",
        "",
        _table(sweep),
        "",
    ]
    for row in sweep:
        if row.formula_secret_length is not None and row.formula_secret_length <= 0:
            lines.append(
                f"Noise probability {row.noise_probability:.2f}: the length formula returned "
                f"{row.formula_secret_length}, so the session aborted with "
                f"`{row.abort_reason}` and emitted no key."
            )
    lines.extend(["", "### Other scenarios", ""])
    for label, result in extras:
        lines.append(f"#### {label}")
        lines.append("")
        lines.append(_table([result]))
        if result.free_space_transmittance is not None:
            lines.append("")
            lines.append(
                "Simplified far-field transmittance recorded by this run "
                f"(`free_space_transmittance`): `{result.free_space_transmittance:.12f}`."
            )
            lines.append(
                "Geometry passed to FreeSpaceParams: distance_km=500, "
                "receiver_diameter_m=1, divergence_urad=10, atmospheric_db_per_km=0, "
                f"optical_efficiency=0.5, pulses={args.free_space_pulses}, "
                "noise model bit_flip, noise_probability=0.01."
            )
        lines.append("")
    lines.append(
        "`qber_actual` compares the two sifted strings inside the simulator. "
        "The protocol does not use it. `keys_equal` is the final privacy-amplified "
        "strings, or `n/a` when no final key is produced. "
        "`rate_sifted` is final key length divided by sifted length. "
        "`rate_pulse` is final key length divided by transmitted pulses."
    )
    lines.append("")
    return "\n".join(lines)


def _table(rows: list[ProtocolResult]) -> str:
    header = (
        "| noise_p | model | model_qber | loss | eve | sifted | qber_hat | qber_actual "
        "| leaked | final_len | keys_equal | rate_sifted | rate_pulse | abort |"
    )
    rule = "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
    body = [header, rule]
    for row in rows:
        body.append(
            "| {noise} | {model} | {mq} | {loss} | {eve} | {sifted} | {hat} | {actual} "
            "| {leaked} | {final} | {equal} | {rs} | {rp} | {abort} |".format(
                noise=f"{row.noise_probability:.2f}",
                model=row.noise_model,
                mq=f"{row.model_conditional_qber:.6f}",
                loss=f"{row.loss_probability:.6f}",
                eve="yes" if row.eve_intercept_resend else "no",
                sifted=row.sifted_length,
                hat=_num(row.qber_estimate),
                actual=_num(row.qber_actual),
                leaked=row.leaked_bits,
                final=row.final_key_length,
                equal=_equal(row.final_keys_equal),
                rs=f"{row.secret_key_rate_per_sifted_bit:.6f}",
                rp=f"{row.secret_key_rate_per_pulse:.6f}",
                abort=row.abort_reason,
            )
        )
    return "\n".join(body)


def _plot(rows: list[ProtocolResult], path: Path, pulses: int, seed: int) -> None:
    import matplotlib.pyplot as plt

    kept_x: list[float] = []
    kept_y: list[float] = []
    abort_x: list[float] = []
    abort_y: list[float] = []
    for row in rows:
        if row.qber_estimate is None:
            continue
        if row.aborted:
            abort_x.append(row.qber_estimate)
            abort_y.append(row.secret_key_rate_per_sifted_bit)
        else:
            kept_x.append(row.qber_estimate)
            kept_y.append(row.secret_key_rate_per_sifted_bit)

    grid = [index / 1000 for index in range(0, 161)]
    curve = [asymptotic_secret_fraction(q) for q in grid]

    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    ax.plot(
        grid,
        curve,
        linestyle="--",
        color="0.45",
        linewidth=1.2,
        label="asymptotic max(0, 1-2h(Q))",
    )
    ax.plot(
        kept_x,
        kept_y,
        linestyle="none",
        marker="o",
        color="#1f4e79",
        label="simulated, key produced",
    )
    if abort_x:
        ax.plot(
            abort_x,
            abort_y,
            linestyle="none",
            marker="x",
            color="#9a3412",
            label="simulated, aborted",
        )
    ax.set_xlabel("Estimated QBER from the public sample")
    ax.set_ylabel("Secret bits per sifted bit")
    ax.set_xlim(0.0, 0.16)
    ax.set_ylim(-0.02, 1.02)
    ax.set_title(f"BB84 bit-flip sweep, {pulses} pulses, seed {seed}")
    ax.grid(True, linewidth=0.4, alpha=0.6)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


def _num(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.6f}"


def _equal(value: bool | None) -> str:
    if value is None:
        return "n/a"
    return "yes" if value else "no"


if __name__ == "__main__":
    main()
