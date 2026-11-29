"""Text report for a finished session. The library itself does not print."""

from __future__ import annotations

from bb84sim.pipeline import ProtocolResult

_FOOTER = (
    "Simulation output only. These bits are not a secret key and must not be used "
    "for encryption. The run is not a quantum-channel experiment and not a security certificate."
)


def format_report(result: ProtocolResult) -> str:
    """Multi-line metrics report. Floats are printed to 6 digits after the decimal point."""

    rows = [
        ("pulses", str(result.pulses)),
        ("seed", str(result.seed)),
        ("noise model", result.noise_model),
        ("noise probability", _fmt(result.noise_probability)),
        ("loss probability", _fmt(result.loss_probability)),
        ("free-space transmittance", _fmt(result.free_space_transmittance)),
        ("eve intercept-resend", _yes_no(result.eve_intercept_resend)),
        ("model conditional QBER", _fmt(result.model_conditional_qber)),
        ("detected count", str(result.detected_count)),
        ("sifted length", str(result.sifted_length)),
        ("QBER sample size", str(result.qber_sample_size)),
        ("QBER sample errors", str(result.qber_sample_errors)),
        ("QBER estimate", _fmt(result.qber_estimate)),
        ("QBER actual (diagnostic)", _fmt(result.qber_actual)),
        ("aborted", _yes_no(result.aborted)),
        ("abort reason", result.abort_reason),
        ("post-sample length", str(result.post_sample_length)),
        ("reconciled length", str(result.reconciled_length)),
        ("Cascade corrections", str(result.cascade_corrections)),
        ("Cascade first block size", str(result.cascade_block_size)),
        ("Cascade leaked bits", str(result.cascade_leaked_bits)),
        ("verification leaked bits", str(result.verification_leaked_bits)),
        ("leaked bits", str(result.leaked_bits)),
        ("privacy sacrifice bits", str(result.privacy_sacrifice_bits)),
        ("privacy margin bits", str(result.privacy_margin_bits)),
        ("formula secret length", _fmt_int(result.formula_secret_length)),
        ("final key length", str(result.final_key_length)),
        ("alice == bob final keys", _yes_no_na(result.final_keys_equal)),
        ("reconciled keys equal (diagnostic)", _yes_no_na(result.reconciled_keys_equal)),
        ("verification passed", _yes_no_na(result.verification_passed)),
        ("secret key rate per pulse", _fmt(result.secret_key_rate_per_pulse)),
        ("secret key rate per sifted bit", _fmt(result.secret_key_rate_per_sifted_bit)),
        ("asymptotic rate per sifted bit", _fmt(result.asymptotic_rate_per_sifted_bit)),
    ]
    width = max(len(label) for label, _ in rows)
    lines = ["BB84 simulation", ""]
    lines.extend(f"{label:<{width}}  {value}" for label, value in rows)
    lines.extend(["", _FOOTER])
    return "\n".join(lines)


def _fmt(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.6f}"


def _fmt_int(value: int | None) -> str:
    if value is None:
        return "n/a"
    return str(value)


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def _yes_no_na(value: bool | None) -> str:
    if value is None:
        return "n/a"
    return _yes_no(value)
