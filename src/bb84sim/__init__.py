"""Classical BB84 simulation: sifting, Cascade, verification, and privacy amplification.

This package simulates BB84 measurement records and the classical post-processing
that follows them. It does not simulate a quantum channel, and it does not produce
keys that should be used for encryption.
"""

from bb84sim.cascade import CascadeResult, reconcile
from bb84sim.channel import FreeSpaceParams, NoiseModel, free_space_transmittance
from bb84sim.pipeline import ProtocolConfig, ProtocolResult, run_bb84
from bb84sim.privacy import asymptotic_secret_fraction, binary_entropy, secret_length_bits

__version__ = "0.1.0"

__all__ = [
    "CascadeResult",
    "FreeSpaceParams",
    "NoiseModel",
    "ProtocolConfig",
    "ProtocolResult",
    "asymptotic_secret_fraction",
    "binary_entropy",
    "free_space_transmittance",
    "reconcile",
    "run_bb84",
    "secret_length_bits",
]
