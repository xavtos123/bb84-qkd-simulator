"""Run two fixed BB84 sessions and print their metrics.

The first session is a bit-flip channel with no eavesdropper. The second is
noiseless intercept-resend. Both use the library API rather than shelling out
to the CLI. Numbers in the report come from ``run_bb84``.

    python examples/run_bb84.py
"""

from __future__ import annotations

from bb84sim.channel import NoiseModel
from bb84sim.pipeline import ProtocolConfig, run_bb84
from bb84sim.report import format_report


def main() -> None:
    scenarios = [
        (
            "Bit-flip channel, no eavesdropper",
            ProtocolConfig(
                pulses=20_000,
                seed=1,
                noise_model=NoiseModel.BIT_FLIP,
                noise_probability=0.02,
                loss_probability=0.0,
                eve_intercept_resend=False,
            ),
        ),
        (
            "Intercept-resend, noiseless channel",
            ProtocolConfig(
                pulses=20_000,
                seed=1,
                noise_model=NoiseModel.BIT_FLIP,
                noise_probability=0.0,
                loss_probability=0.0,
                eve_intercept_resend=True,
            ),
        ),
    ]
    for title, config in scenarios:
        print("=" * 72)
        print(title)
        print("=" * 72)
        print(format_report(run_bb84(config)))
        print()


if __name__ == "__main__":
    main()
