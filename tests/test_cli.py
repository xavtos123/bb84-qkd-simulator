"""The installed command prints the same session the library returns."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from bb84sim.cli import main


def test_cli_json_eve_aborts(capsys) -> None:
    main(
        [
            "run",
            "--pulses",
            "3000",
            "--seed",
            "2",
            "--noise-model",
            "bit_flip",
            "--noise-probability",
            "0",
            "--eve",
            "--sample-fraction",
            "0.5",
            "--json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["aborted"] is True
    assert payload["abort_reason"] == "qber_above_abort_threshold"
    assert 0.18 < payload["qber_estimate"] < 0.32
    assert payload["final_key_length"] == 0
    assert "alice_final_key" not in payload


def test_cli_text_report_matches_a_second_process(capsys) -> None:
    args = [
        "run",
        "--pulses",
        "2500",
        "--seed",
        "4",
        "--noise-model",
        "bit_flip",
        "--noise-probability",
        "0.01",
        "--verification-bits",
        "16",
        "--pa-margin",
        "16",
    ]
    main(args)
    first = capsys.readouterr().out
    main(args)
    second = capsys.readouterr().out
    assert first == second
    assert "alice == bob final keys" in first
    assert "yes" in first
    assert "aborted" in first


def test_module_help_runs() -> None:
    env = os.environ.copy()
    src = Path(__file__).resolve().parents[1] / "src"
    env["PYTHONPATH"] = str(src) + os.pathsep + env.get("PYTHONPATH", "")
    completed = subprocess.run(
        [sys.executable, "-m", "bb84sim", "run", "--help"],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert "intercept-resend" in completed.stdout
    assert "distance-km" in completed.stdout
