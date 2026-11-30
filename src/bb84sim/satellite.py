"""Satellite-to-ground downlink budget and one zenith-crossing pass.

This module is a classical link budget plus the existing BB84 post-processing.
It is not a mission reconstruction, not a wave-optics propagation, and not a
finite-key security proof.

Geometry
    Slant range for a satellite at altitude ``h`` and elevation ``ε`` above a
    spherical Earth of radius ``R`` (Pirandola, Phys. Rev. Research 3, 023130,
    2021, Eq. (1), rewritten from zenith angle ``θ = π/2 - ε``):

    .. code-block:: text

        L = sqrt((R + h)^2 - R^2 cos^2 ε) - R sin ε

    The pass is a circular two-body orbit that crosses the zenith. Earth
    rotation, oblateness, and a non-overhead maximum elevation are omitted.
    Mean motion is ``sqrt(μ / a^3)`` with the WGS-84 standard gravitational
    parameter.

Diffraction
    Collimated Gaussian beam, waist at the transmitter (Pirandola 2021,
    Eqs. (4) and (7), which restate the standard Gaussian integral):

    .. code-block:: text

        w(L) = w_0 * sqrt(1 + (L / z_R)^2)
        z_R  = π w_0^2 / λ
        η_d  = 1 - exp(-2 a_R^2 / w(L)^2)

    ``a_R`` is the receiver aperture radius. Power clipped by the transmitter
    aperture of radius ``a_T`` is the same integral, ``1 - exp(-2 a_T^2 / w_0^2)``.
    Clipping is applied as a power factor only. The propagated mode is still
    the untruncated Gaussian, which is wrong once truncation is large.

Atmosphere
    One zenith transmittance, scaled by the Kasten–Young relative optical air
    mass (Kasten and Young, Appl. Opt. 28, 4735, 1989):

    .. code-block:: text

        X(ε) = 1 / (sin ε + 0.50572 (ε_deg + 6.07995)^(-1.6364))
        η_atm = T_zenith ^ X(ε)

    This is not a slant integral of a density profile, not MODTRAN, and not
    spectral. The default ``T_zenith`` is Pirandola's 800 nm exponential
    atmosphere, ``exp(-α_0 H)`` with ``α_0 = 5×10^{-6} m^{-1}`` and
    ``H = 6600 m``. It is not recomputed at other wavelengths.

Pointing and turbulence
    One configurable loss in dB, ``η_p = 10^(-L_dB / 10)``, constant along the
    pass. No ``C_n^2`` profile, no scintillation distribution, no pointing jitter.

Detection and QBER
    Active basis choice, two threshold detectors. Ma, Qi, Zhao, and Lo,
    Phys. Rev. A 72, 012326 (2005), Eqs. (6), (7), and (9); the rate structure
    is the infinite-decoy limit of Lo, Ma, and Chen, Phys. Rev. Lett. 94,
    230504 (2005), Eq. (11), which those authors identify with the GLLP
    rate (Gottesman, Lo, Lütkenhaus, and Preskill, Quantum Inf. Comput. 4,
    325, 2004):

    .. code-block:: text

        p_n  = 1 - exp(-(R_dark + R_background) τ)     # one detector
        Y_0  = 1 - (1 - p_n)^2                          # either detector
        η_1  = η
        Y_1  = Y_0 + η_1 - Y_0 η_1
        e_1  = (e_0 Y_0 + e_mis η_1) / Y_1              # e_0 = 1/2

    ``η`` is the product of truncation, diffraction, atmosphere, pointing,
    receiver optics, and detector efficiency. ``R_background`` is already a
    click rate per detector after whatever filtering the user assumes. This
    code does not convert sky radiance.

    The Monte Carlo source is still the package's perfect qubit. Each
    elevation is an i.i.d. erasure of probability ``1 - Y_1`` and a
    matched-basis bit flip of probability ``e_1``. Dark clicks are not drawn
    pulse by pulse; only the mean QBER is. There are no multi-photon pulses
    in that Monte Carlo.

Key rates
    ``asymptotic_rate_per_pulse`` is ``q Y_1 max(0, 1 - 2 h(e_1))`` for a
    single-photon source, with ``q = 1/2``. ``decoy_asymptotic_rate_per_pulse``
    is the infinite-key, infinite-decoy expression

    .. code-block:: text

        Q_μ     = Y_0 + (1 - Y_0) (1 - exp(-η μ))
        E_μ Q_μ = e_0 Y_0 + e_mis (1 - Y_0) (1 - exp(-η μ))
        Q_1     = Y_1 μ exp(-μ)
        R       = q {-Q_μ f h(E_μ) + Q_1 [1 - h(e_1)]}

    with the exact Poisson sum of Ma et al. Eqs. (6)–(7), not their subsequent
    ``Y_0 ≪ 1`` simplification. ``f = 1`` is the Shannon limit they state.
    Neither rate is a finite-key bound. Both are forced to 0 at or above the
    session abort threshold (default 11%), including the high-QBER side of
    ``h(Q) = h(1-Q)``, because this simulator does not flip the string.

The pass calls :func:`bb84sim.pipeline.run_bb84`. Abort, Cascade leakage, and
the finite-block length are that function's, unchanged. This module does not
call :func:`bb84sim.channel.free_space_transmittance`.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path

from bb84sim.channel import NoiseModel
from bb84sim.pipeline import ProtocolConfig, ProtocolResult, run_bb84
from bb84sim.privacy import asymptotic_secret_fraction, binary_entropy

# Conventional mean Earth radius used by Pirandola, Phys. Rev. Research 3, 023130 (2021).
EARTH_RADIUS_M = 6_371_000.0

# WGS-84 standard gravitational parameter (NIMA TR8350.2).
WGS84_GRAVITATIONAL_PARAMETER_M3_S2 = 3.986004418e14

# Pirandola 2021, sea-level extinction at 800 nm times the 6600 m scale height.
PIRANDOLA_800NM_ZENITH_TRANSMITTANCE = math.exp(-5.0e-6 * 6600.0)

# Liao et al., Nature 549, 43 (2017): signal mean photon number at the telescope.
LIAO_SIGNAL_MEAN_PHOTON_NUMBER = 0.8

DISCLAIMER = (
    "Simulation output only. These bits are not a secret key and must not be used "
    "for encryption. The downlink model is not a mission link budget and not a "
    "security certificate. The decoy-state value is an infinite-key, infinite-decoy "
    "analytical bound: decoy pulses are not simulated, and there is no finite-key analysis."
)

PARAMETER_NOTES: dict[str, str] = {
    "altitude_m": (
        "Default 500 km is the Micius altitude quoted by Liao et al. 2017 (~500 km). "
        "The pass is not a Micius ephemeris."
    ),
    "wavelength_m": (
        "Default 800 nm matches the extinction coefficient used for zenith_transmittance "
        "(Pirandola 2021). It is not the 848.6 nm Micius downlink wavelength."
    ),
    "transmitter_waist_m": (
        "Default 0.20 m is the collimated-beam waist in Pirandola 2021, Fig. 1. "
        "Far-field 1/e^2 half-angle is λ/(π w_0), about 1.27 μrad at 800 nm. "
        "Liao et al. 2017 report a ~10 μrad divergence from a 300 mm aperture; "
        "that mode is a smaller waist and is not the default."
    ),
    "transmitter_aperture_diameter_m": (
        "Default 0.70 m is illustrative, not from a specific mission. It is large "
        "enough that Pirandola's 0.20 m waist is clipped by under 1 percent."
    ),
    "receiver_aperture_diameter_m": (
        "Default 0.80 m is twice the 40 cm receiver radius in Pirandola 2021, Fig. 1."
    ),
    "receiver_optical_efficiency": (
        "Default 1. Pirandola's η_eff = 0.4 folds detector efficiency and other "
        "receiver optics together; that factor is placed entirely in detector_efficiency "
        "so it is not counted twice."
    ),
    "detector_efficiency": (
        "Default 0.4 is η_eff from Pirandola 2021, Fig. 1, placed entirely here."
    ),
    "dark_count_rate_hz": (
        "Default 25 Hz is the upper bound Liao et al. 2017 state for the Xinglong "
        "detectors ('dark counts < 25 Hz'), not a measured operating point."
    ),
    "background_rate_hz": (
        "Default 0. Illustrative night case with no sky counts beyond dark counts. "
        "Not a measured radiance. Any positive value is the caller's, in clicks per "
        "second per detector after filtering."
    ),
    "gate_width_s": (
        "Default 1 ns is illustrative, not from a specific mission. Liao et al. 2017 "
        "give a 0.2 ns pulse width and 350 ps jitter, not this window."
    ),
    "misalignment_error": (
        "Default 0: no optical misalignment. This is e_detector in Ma et al., "
        "Phys. Rev. A 72, 012326 (2005). Not a Micius measurement."
    ),
    "pointing_loss_db": (
        "Default 0 dB. A positive value is a lumped, elevation-independent factor "
        "10^(-dB/10) for pointing and turbulence together. It is not a C_n^2 integral. "
        "Liao et al. 2017 estimate pointing loss under 3 dB and atmospheric absorption "
        "plus turbulence of 3–8 dB at 1200 km; those ranges are not this default."
    ),
    "zenith_transmittance": (
        "Default exp(-5e-6 * 6600) ≈ 0.967 is Pirandola 2021 at 800 nm "
        "(α_0 = 5×10^{-6} m^{-1}, scale height 6600 m). Not valid at other wavelengths "
        "and not a path integral along the slant ray."
    ),
    "earth_radius_m": (
        "Default 6371 km, the mean Earth radius used by Pirandola 2021. Spherical Earth."
    ),
    "gravitational_parameter_m3_s2": (
        "WGS-84 standard gravitational parameter, 3.986004418×10^14 m^3/s^2."
    ),
    "signal_mean_photon_number": (
        "Default 0.8 is μ_s at the telescope in Liao et al. 2017. Used only by the "
        "analytical decoy bound. The Monte Carlo remains a perfect single-qubit source. "
        "The default wavelength is 800 nm, not the 848.6 nm of that experiment."
    ),
    "error_correction_efficiency": (
        "Default 1 is the Shannon limit f(x) = 1 stated by Ma et al. 2005. "
        "Practical Cascade is worse; the pass reports the parity count separately "
        "and does not insert it into f."
    ),
}

CSV_COLUMNS: tuple[str, ...] = (
    "sample_index",
    "time_from_closest_approach_s",
    "elevation_deg",
    "slant_range_m",
    "earth_central_angle_rad",
    "airmass",
    "eta_truncation",
    "eta_diffraction",
    "eta_atmosphere",
    "eta_pointing",
    "eta_receiver_optics",
    "eta_detector",
    "eta_system",
    "background_yield",
    "detection_probability",
    "qber_model",
    "asymptotic_rate_per_pulse",
    "decoy_asymptotic_rate_per_pulse",
    "pulses",
    "detected_count",
    "sifted_length",
    "qber_estimate",
    "qber_actual_diagnostic",
    "cascade_leaked_bits",
    "verification_leaked_bits",
    "leaked_bits",
    "formula_secret_length",
    "final_key_length",
    "abort_reason",
    "secret_key_rate_per_pulse",
)


@dataclass(frozen=True)
class DownlinkConfig:
    """Physical inputs for one downlink. Defaults are documented in ``PARAMETER_NOTES``.

    ``transmitter_waist_m`` is the 1/e² beam radius at the transmitter, not the
    aperture diameter. ``misalignment_error`` is the probability that a detected
    signal photon hits the wrong detector.
    """

    altitude_m: float = 500_000.0
    wavelength_m: float = 800e-9
    transmitter_waist_m: float = 0.20
    transmitter_aperture_diameter_m: float = 0.70
    receiver_aperture_diameter_m: float = 0.80
    receiver_optical_efficiency: float = 1.0
    detector_efficiency: float = 0.4
    dark_count_rate_hz: float = 25.0
    background_rate_hz: float = 0.0
    gate_width_s: float = 1e-9
    misalignment_error: float = 0.0
    pointing_loss_db: float = 0.0
    zenith_transmittance: float = PIRANDOLA_800NM_ZENITH_TRANSMITTANCE
    earth_radius_m: float = EARTH_RADIUS_M

    def __post_init__(self) -> None:
        _positive("altitude_m", self.altitude_m)
        _positive("wavelength_m", self.wavelength_m)
        _positive("transmitter_waist_m", self.transmitter_waist_m)
        _positive("transmitter_aperture_diameter_m", self.transmitter_aperture_diameter_m)
        _positive("receiver_aperture_diameter_m", self.receiver_aperture_diameter_m)
        _unit_interval("receiver_optical_efficiency", self.receiver_optical_efficiency)
        _unit_interval("detector_efficiency", self.detector_efficiency)
        _non_negative("dark_count_rate_hz", self.dark_count_rate_hz)
        _non_negative("background_rate_hz", self.background_rate_hz)
        _positive("gate_width_s", self.gate_width_s)
        if not 0.0 <= self.misalignment_error <= 0.5:
            raise ValueError("misalignment_error must be in [0, 0.5]")
        _non_negative("pointing_loss_db", self.pointing_loss_db)
        if not 0.0 < self.zenith_transmittance <= 1.0:
            raise ValueError("zenith_transmittance must be in (0, 1]")
        _positive("earth_radius_m", self.earth_radius_m)


@dataclass(frozen=True)
class SweepConfig:
    """One zenith-crossing pass and the post-processing used at every sample.

    Sample ``i`` is simulated with ``random.Random(seed + i)``. With
    ``samples >= 2`` the endpoints sit at ``min_elevation_rad`` and the middle
    sample is the zenith when ``samples`` is odd. ``samples == 1`` evaluates
    the zenith only.
    """

    seed: int = 1
    samples: int = 5
    min_elevation_rad: float = math.radians(20.0)
    pulses_per_sample: int = 4_000
    sample_fraction: float = 0.1
    abort_threshold: float = 0.11
    verification_bits: int = 32
    privacy_margin_bits: int = 64
    cascade_passes: int = 4
    min_sifted_bits: int = 32
    error_correction_efficiency: float = 1.0
    signal_mean_photon_number: float = LIAO_SIGNAL_MEAN_PHOTON_NUMBER
    sifting_factor: float = 0.5
    gravitational_parameter_m3_s2: float = WGS84_GRAVITATIONAL_PARAMETER_M3_S2

    def __post_init__(self) -> None:
        if self.samples < 1:
            raise ValueError("samples must be >= 1")
        if not 0.0 < self.min_elevation_rad < math.pi / 2:
            raise ValueError("min_elevation_rad must be in (0, π/2)")
        if self.error_correction_efficiency < 1.0:
            raise ValueError("error_correction_efficiency must be >= 1")
        _positive("signal_mean_photon_number", self.signal_mean_photon_number)
        if not 0.0 < self.sifting_factor <= 1.0:
            raise ValueError("sifting_factor must be in (0, 1]")
        _positive("gravitational_parameter_m3_s2", self.gravitational_parameter_m3_s2)


@dataclass(frozen=True)
class LinkBudget:
    """Expected channel at one elevation. Rates are per transmitted pulse."""

    elevation_rad: float
    slant_range_m: float
    airmass: float
    eta_truncation: float
    eta_diffraction: float
    eta_atmosphere: float
    eta_pointing: float
    eta_receiver_optics: float
    eta_detector: float
    eta_system: float
    background_yield: float
    detection_probability: float
    qber_model: float
    asymptotic_rate_per_pulse: float
    decoy_asymptotic_rate_per_pulse: float

    def __post_init__(self) -> None:
        for name in (
            "eta_truncation",
            "eta_diffraction",
            "eta_atmosphere",
            "eta_pointing",
            "eta_receiver_optics",
            "eta_detector",
            "eta_system",
            "background_yield",
            "detection_probability",
            "qber_model",
        ):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [0, 1], got {value}")


@dataclass(frozen=True)
class PassSample:
    """Geometry, link budget, and one BB84 session at a single epoch."""

    sample_index: int
    time_from_closest_approach_s: float
    earth_central_angle_rad: float
    link: LinkBudget
    session: ProtocolResult


@dataclass(frozen=True)
class PassResult:
    """A full pass. Key bits stay on ``session`` and are omitted from exports."""

    downlink: DownlinkConfig
    sweep: SweepConfig
    samples: tuple[PassSample, ...]

    def to_dict(self) -> dict[str, object]:
        from bb84sim import __version__

        return {
            "bb84sim_version": __version__,
            "model": "satellite-downlink",
            "finite_key": False,
            "decoy_pulses_simulated": False,
            "monte_carlo_source": (
                "perfect single qubit; erasure probability 1 - detection_probability; "
                "matched-basis bit flip equal to qber_model"
            ),
            "orbit": "circular, zenith-crossing, non-rotating spherical Earth",
            "disclaimer": DISCLAIMER,
            "parameter_notes": PARAMETER_NOTES,
            "downlink": _downlink_dict(self.downlink),
            "sweep": _sweep_dict(self.sweep),
            "samples": [sample_row(sample) for sample in self.samples],
        }


def kasten_young_airmass(elevation_rad: float) -> float:
    """Relative optical air mass of Kasten and Young, Appl. Opt. 28, 4735 (1989).

    ``X = 1 / (sin ε + 0.50572 (ε_deg + 6.07995)^{-1.6364})``. The sine takes
    radians. The empirical term takes degrees. At the zenith this fit is about
    0.9997, not exactly 1. Elevation must lie in ``[0, π/2]``.
    """

    if elevation_rad < 0.0 or elevation_rad > math.pi / 2.0:
        raise ValueError("elevation_rad must be in [0, π/2]")
    elevation_deg = math.degrees(elevation_rad)
    denominator = math.sin(elevation_rad) + 0.50572 * (elevation_deg + 6.07995) ** (-1.6364)
    return 1.0 / denominator


def slant_range_m(altitude_m: float, elevation_rad: float, earth_radius_m: float) -> float:
    """Slant range. See the module docstring for the geometry and the citation."""

    _positive("altitude_m", altitude_m)
    _positive("earth_radius_m", earth_radius_m)
    if not 0.0 < elevation_rad <= math.pi / 2.0:
        raise ValueError("elevation_rad must be in (0, π/2]")
    orbital_radius = earth_radius_m + altitude_m
    cos_elevation = math.cos(elevation_rad)
    inside = orbital_radius**2 - earth_radius_m**2 * cos_elevation**2
    return math.sqrt(inside) - earth_radius_m * math.sin(elevation_rad)


def earth_central_angle_rad(
    altitude_m: float, elevation_rad: float, earth_radius_m: float
) -> float:
    """Angle at the Earth's center between the station and the satellite."""

    slant = slant_range_m(altitude_m, elevation_rad, earth_radius_m)
    orbital_radius = earth_radius_m + altitude_m
    cos_phi = (orbital_radius**2 + earth_radius_m**2 - slant**2) / (
        2.0 * orbital_radius * earth_radius_m
    )
    return math.acos(min(1.0, max(-1.0, cos_phi)))


def elevation_from_central_angle_rad(
    phi_rad: float, altitude_m: float, earth_radius_m: float
) -> float:
    """Elevation of a satellite at Earth-central angle ``phi_rad``."""

    _positive("altitude_m", altitude_m)
    _positive("earth_radius_m", earth_radius_m)
    orbital_radius = earth_radius_m + altitude_m
    slant = math.sqrt(
        earth_radius_m**2
        + orbital_radius**2
        - 2.0 * earth_radius_m * orbital_radius * math.cos(phi_rad)
    )
    sin_elevation = (orbital_radius * math.cos(phi_rad) - earth_radius_m) / slant
    return math.asin(min(1.0, max(-1.0, sin_elevation)))


def mean_motion_rad_s(orbital_radius_m: float, gravitational_parameter_m3_s2: float) -> float:
    """Circular-orbit mean motion ``sqrt(μ / a^3)``. Earth rotation is not included."""

    _positive("orbital_radius_m", orbital_radius_m)
    _positive("gravitational_parameter_m3_s2", gravitational_parameter_m3_s2)
    return math.sqrt(gravitational_parameter_m3_s2 / orbital_radius_m**3)


def far_field_divergence_rad(wavelength_m: float, waist_m: float) -> float:
    """Far-field 1/e² half-angle ``λ / (π w_0)`` of a collimated Gaussian beam."""

    _positive("wavelength_m", wavelength_m)
    _positive("waist_m", waist_m)
    return wavelength_m / (math.pi * waist_m)


def truncation_transmittance(waist_m: float, aperture_diameter_m: float) -> float:
    """Power of a centered Gaussian that passes a circular aperture of this diameter.

    ``1 - exp(-2 a_T^2 / w_0^2)``. This does not change the propagated waist.
    """

    _positive("waist_m", waist_m)
    _positive("aperture_diameter_m", aperture_diameter_m)
    radius = aperture_diameter_m / 2.0
    return 1.0 - math.exp(-2.0 * radius * radius / (waist_m * waist_m))


def diffraction_transmittance(
    *,
    wavelength_m: float,
    waist_m: float,
    receiver_aperture_diameter_m: float,
    range_m: float,
) -> float:
    """Fraction of a collimated Gaussian collected by a circular receiver.

    ``w(L) = w_0 sqrt(1 + (L/z_R)^2)``, ``z_R = π w_0^2 / λ``,
    ``η = 1 - exp(-2 a_R^2 / w(L)^2)``. ``range_m`` is the distance from the
    waist. The result decreases as ``range_m`` increases.
    """

    _positive("wavelength_m", wavelength_m)
    _positive("waist_m", waist_m)
    _positive("receiver_aperture_diameter_m", receiver_aperture_diameter_m)
    _non_negative("range_m", range_m)
    rayleigh = math.pi * waist_m * waist_m / wavelength_m
    span = range_m / rayleigh
    beam_radius = waist_m * math.sqrt(1.0 + span * span)
    receiver_radius = receiver_aperture_diameter_m / 2.0
    return 1.0 - math.exp(-2.0 * receiver_radius * receiver_radius / (beam_radius * beam_radius))


def pointing_transmittance(pointing_loss_db: float) -> float:
    """``10^(-L_dB / 10)``. ``L_dB`` must be >= 0, so the factor is in ``(0, 1]``."""

    _non_negative("pointing_loss_db", pointing_loss_db)
    return 10.0 ** (-pointing_loss_db / 10.0)


def background_yield(
    dark_count_rate_hz: float, background_rate_hz: float, gate_width_s: float
) -> float:
    """Vacuum click probability for two independent detectors.

    Each detector clicks with ``1 - exp(-(R_dark + R_background) τ)``. ``Y_0``
    is the probability that at least one clicks. Rates are per detector.
    """

    _non_negative("dark_count_rate_hz", dark_count_rate_hz)
    _non_negative("background_rate_hz", background_rate_hz)
    _positive("gate_width_s", gate_width_s)
    exponent = (dark_count_rate_hz + background_rate_hz) * gate_width_s
    one_detector = -math.expm1(-exponent)
    return 1.0 - (1.0 - one_detector) ** 2


def single_photon_detection_probability(eta_system: float, y0: float) -> float:
    """``Y_1 = 1 - (1 - Y_0) (1 - η)``, Ma et al. Eq. (7) at ``n = 1``."""

    _unit_interval("eta_system", eta_system)
    _unit_interval("y0", y0)
    return 1.0 - (1.0 - y0) * (1.0 - eta_system)


def single_photon_qber(eta_system: float, y0: float, misalignment_error: float) -> float:
    """``e_1 = (Y_0 / 2 + e_mis η) / Y_1``. Returns 1/2 when nothing is detected."""

    y1 = single_photon_detection_probability(eta_system, y0)
    if y1 == 0.0:
        return 0.5
    if not 0.0 <= misalignment_error <= 0.5:
        raise ValueError("misalignment_error must be in [0, 0.5]")
    return (0.5 * y0 + misalignment_error * eta_system) / y1


def asymptotic_single_photon_rate_per_pulse(
    *,
    detection_probability: float,
    qber: float,
    sifting_factor: float = 0.5,
    abort_threshold: float = 0.11,
) -> float:
    """``q Y_1 max(0, 1 - 2 h(e_1))``, or 0 at or above ``abort_threshold``.

    Infinite block length, perfect single photons, no finite-key penalty.
    """

    _unit_interval("detection_probability", detection_probability)
    _unit_interval("qber", qber)
    if not 0.0 < sifting_factor <= 1.0:
        raise ValueError("sifting_factor must be in (0, 1]")
    if qber >= abort_threshold:
        return 0.0
    return sifting_factor * detection_probability * asymptotic_secret_fraction(qber)


def decoy_state_gllp_rate_per_pulse(
    *,
    eta_system: float,
    y0: float,
    misalignment_error: float,
    mean_photon_number: float,
    error_correction_efficiency: float = 1.0,
    sifting_factor: float = 0.5,
    abort_threshold: float = 0.11,
) -> float:
    """Infinite-key, infinite-decoy GLLP rate per pulse. Decoy pulses are not simulated.

    The single-photon yield and error are the channel-model values, which is
    the infinite-decoy limit of Lo, Ma, and Chen, Phys. Rev. Lett. 94, 230504
    (2005). ``error_correction_efficiency`` is ``f`` in that formula. The rate
    is 0 when the model QBER or the overall signal QBER is at least
    ``abort_threshold``. There is no finite-key correction.
    """

    _positive("mean_photon_number", mean_photon_number)
    if error_correction_efficiency < 1.0:
        raise ValueError("error_correction_efficiency must be >= 1")
    if not 0.0 < sifting_factor <= 1.0:
        raise ValueError("sifting_factor must be in (0, 1]")
    y1 = single_photon_detection_probability(eta_system, y0)
    e1 = single_photon_qber(eta_system, y0, misalignment_error)
    signal = -math.expm1(-eta_system * mean_photon_number)
    gain = y0 + (1.0 - y0) * signal
    if gain == 0.0:
        return 0.0
    error_gain = 0.5 * y0 + misalignment_error * (1.0 - y0) * signal
    overall_qber = error_gain / gain
    if e1 >= abort_threshold or overall_qber >= abort_threshold:
        return 0.0
    q1 = y1 * mean_photon_number * math.exp(-mean_photon_number)
    raw = -gain * error_correction_efficiency * binary_entropy(overall_qber) + q1 * (
        1.0 - binary_entropy(e1)
    )
    if raw <= 0.0:
        return 0.0
    return sifting_factor * raw


def link_budget(
    config: DownlinkConfig,
    elevation_rad: float,
    *,
    error_correction_efficiency: float = 1.0,
    signal_mean_photon_number: float = LIAO_SIGNAL_MEAN_PHOTON_NUMBER,
    sifting_factor: float = 0.5,
    abort_threshold: float = 0.11,
) -> LinkBudget:
    """Expected transmittance, detection probability, QBER, and both key rates."""

    if not 0.0 < elevation_rad <= math.pi / 2.0:
        raise ValueError("elevation_rad must be in (0, π/2]")
    slant = slant_range_m(config.altitude_m, elevation_rad, config.earth_radius_m)
    airmass = kasten_young_airmass(elevation_rad)
    eta_truncation = truncation_transmittance(
        config.transmitter_waist_m, config.transmitter_aperture_diameter_m
    )
    eta_diffraction = diffraction_transmittance(
        wavelength_m=config.wavelength_m,
        waist_m=config.transmitter_waist_m,
        receiver_aperture_diameter_m=config.receiver_aperture_diameter_m,
        range_m=slant,
    )
    eta_atmosphere = config.zenith_transmittance**airmass
    eta_pointing = pointing_transmittance(config.pointing_loss_db)
    eta_system = (
        eta_truncation
        * eta_diffraction
        * eta_atmosphere
        * eta_pointing
        * config.receiver_optical_efficiency
        * config.detector_efficiency
    )
    y0 = background_yield(config.dark_count_rate_hz, config.background_rate_hz, config.gate_width_s)
    detection = single_photon_detection_probability(eta_system, y0)
    qber = single_photon_qber(eta_system, y0, config.misalignment_error)
    return LinkBudget(
        elevation_rad=elevation_rad,
        slant_range_m=slant,
        airmass=airmass,
        eta_truncation=eta_truncation,
        eta_diffraction=eta_diffraction,
        eta_atmosphere=eta_atmosphere,
        eta_pointing=eta_pointing,
        eta_receiver_optics=config.receiver_optical_efficiency,
        eta_detector=config.detector_efficiency,
        eta_system=eta_system,
        background_yield=y0,
        detection_probability=detection,
        qber_model=qber,
        asymptotic_rate_per_pulse=asymptotic_single_photon_rate_per_pulse(
            detection_probability=detection,
            qber=qber,
            sifting_factor=sifting_factor,
            abort_threshold=abort_threshold,
        ),
        decoy_asymptotic_rate_per_pulse=decoy_state_gllp_rate_per_pulse(
            eta_system=eta_system,
            y0=y0,
            misalignment_error=config.misalignment_error,
            mean_photon_number=signal_mean_photon_number,
            error_correction_efficiency=error_correction_efficiency,
            sifting_factor=sifting_factor,
            abort_threshold=abort_threshold,
        ),
    )


def protocol_config_for_budget(
    budget: LinkBudget,
    sweep: SweepConfig,
    seed: int,
) -> ProtocolConfig:
    """Map one link budget onto the existing erasure-and-bit-flip session.

    ``loss_probability = 1 - Y_1`` and the bit-flip probability is ``e_1``.
    The simplified :class:`~bb84sim.channel.FreeSpaceParams` model is not used.
    """

    loss = 1.0 - budget.detection_probability
    if loss < 0.0:
        loss = 0.0
    elif loss > 1.0:
        loss = 1.0
    return ProtocolConfig(
        pulses=sweep.pulses_per_sample,
        seed=seed,
        noise_model=NoiseModel.BIT_FLIP,
        noise_probability=budget.qber_model,
        loss_probability=loss,
        free_space=None,
        eve_intercept_resend=False,
        sample_fraction=sweep.sample_fraction,
        abort_threshold=sweep.abort_threshold,
        verification_bits=sweep.verification_bits,
        privacy_margin_bits=sweep.privacy_margin_bits,
        cascade_passes=sweep.cascade_passes,
        min_sifted_bits=sweep.min_sifted_bits,
    )


def simulate_pass(downlink: DownlinkConfig, sweep: SweepConfig) -> PassResult:
    """Sample one overhead pass and run BB84, Cascade, and privacy amplification.

    Each sample is its own session. A sample whose estimated QBER is at least
    the abort threshold aborts inside :func:`run_bb84` with
    ``qber_above_abort_threshold`` and contributes no Cascade leakage. Later
    samples are still run: the pass is a sweep, not one key.
    """

    orbital_radius = downlink.earth_radius_m + downlink.altitude_m
    motion = mean_motion_rad_s(orbital_radius, sweep.gravitational_parameter_m3_s2)
    half_angle = earth_central_angle_rad(
        downlink.altitude_m, sweep.min_elevation_rad, downlink.earth_radius_m
    )
    if sweep.samples == 1:
        angles = (0.0,)
    else:
        step = (2.0 * half_angle) / (sweep.samples - 1)
        angles = tuple(-half_angle + index * step for index in range(sweep.samples))

    samples: list[PassSample] = []
    for index, angle in enumerate(angles):
        elevation = elevation_from_central_angle_rad(
            angle, downlink.altitude_m, downlink.earth_radius_m
        )
        budget = link_budget(
            downlink,
            elevation,
            error_correction_efficiency=sweep.error_correction_efficiency,
            signal_mean_photon_number=sweep.signal_mean_photon_number,
            sifting_factor=sweep.sifting_factor,
            abort_threshold=sweep.abort_threshold,
        )
        session = run_bb84(protocol_config_for_budget(budget, sweep, sweep.seed + index))
        samples.append(
            PassSample(
                sample_index=index,
                time_from_closest_approach_s=angle / motion,
                earth_central_angle_rad=angle,
                link=budget,
                session=session,
            )
        )
    return PassResult(downlink=downlink, sweep=sweep, samples=tuple(samples))


def sample_row(sample: PassSample) -> dict[str, object]:
    """One flat record. Final key bits are not included."""

    link = sample.link
    session = sample.session
    return {
        "sample_index": sample.sample_index,
        "time_from_closest_approach_s": sample.time_from_closest_approach_s,
        "elevation_deg": math.degrees(link.elevation_rad),
        "slant_range_m": link.slant_range_m,
        "earth_central_angle_rad": sample.earth_central_angle_rad,
        "airmass": link.airmass,
        "eta_truncation": link.eta_truncation,
        "eta_diffraction": link.eta_diffraction,
        "eta_atmosphere": link.eta_atmosphere,
        "eta_pointing": link.eta_pointing,
        "eta_receiver_optics": link.eta_receiver_optics,
        "eta_detector": link.eta_detector,
        "eta_system": link.eta_system,
        "background_yield": link.background_yield,
        "detection_probability": link.detection_probability,
        "qber_model": link.qber_model,
        "asymptotic_rate_per_pulse": link.asymptotic_rate_per_pulse,
        "decoy_asymptotic_rate_per_pulse": link.decoy_asymptotic_rate_per_pulse,
        "pulses": session.pulses,
        "detected_count": session.detected_count,
        "sifted_length": session.sifted_length,
        "qber_estimate": session.qber_estimate,
        "qber_actual_diagnostic": session.qber_actual,
        "cascade_leaked_bits": session.cascade_leaked_bits,
        "verification_leaked_bits": session.verification_leaked_bits,
        "leaked_bits": session.leaked_bits,
        "formula_secret_length": session.formula_secret_length,
        "final_key_length": session.final_key_length,
        "abort_reason": session.abort_reason,
        "secret_key_rate_per_pulse": session.secret_key_rate_per_pulse,
    }


def write_pass_csv(path: Path, result: PassResult) -> None:
    """Write one row per elevation. Parent directories are created."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for sample in result.samples:
            row = sample_row(sample)
            writer.writerow({column: _csv_cell(row[column]) for column in CSV_COLUMNS})


def write_pass_json(path: Path, result: PassResult) -> None:
    """Write the pass, the config, and the parameter notes. Parent directories are created."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return format(value, ".12g")
    return str(value)


def _downlink_dict(config: DownlinkConfig) -> dict[str, float]:
    return {
        "altitude_m": config.altitude_m,
        "wavelength_m": config.wavelength_m,
        "transmitter_waist_m": config.transmitter_waist_m,
        "transmitter_aperture_diameter_m": config.transmitter_aperture_diameter_m,
        "receiver_aperture_diameter_m": config.receiver_aperture_diameter_m,
        "receiver_optical_efficiency": config.receiver_optical_efficiency,
        "detector_efficiency": config.detector_efficiency,
        "dark_count_rate_hz": config.dark_count_rate_hz,
        "background_rate_hz": config.background_rate_hz,
        "gate_width_s": config.gate_width_s,
        "misalignment_error": config.misalignment_error,
        "pointing_loss_db": config.pointing_loss_db,
        "zenith_transmittance": config.zenith_transmittance,
        "earth_radius_m": config.earth_radius_m,
    }


def _sweep_dict(config: SweepConfig) -> dict[str, float | int]:
    return {
        "seed": config.seed,
        "samples": config.samples,
        "min_elevation_deg": math.degrees(config.min_elevation_rad),
        "pulses_per_sample": config.pulses_per_sample,
        "sample_fraction": config.sample_fraction,
        "abort_threshold": config.abort_threshold,
        "verification_bits": config.verification_bits,
        "privacy_margin_bits": config.privacy_margin_bits,
        "cascade_passes": config.cascade_passes,
        "min_sifted_bits": config.min_sifted_bits,
        "error_correction_efficiency": config.error_correction_efficiency,
        "signal_mean_photon_number": config.signal_mean_photon_number,
        "sifting_factor": config.sifting_factor,
        "gravitational_parameter_m3_s2": config.gravitational_parameter_m3_s2,
    }


def _positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {value}")


def _non_negative(name: str, value: float) -> None:
    if not math.isfinite(value) or value < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {value}")


def _unit_interval(name: str, value: float) -> None:
    if not math.isfinite(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{name} must be in [0, 1], got {value}")
