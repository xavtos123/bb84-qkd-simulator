Command: `python3 examples/generate_results.py --pulses 20000 --seed 7 --free-space-pulses 100000 --out-dir results`

Post-processing for every row: sample fraction 0.1, abort if the sample QBER is at least 0.11, 4 Cascade passes, 32-bit verification tag, privacy margin 64 bits. The length formula is `n - leak_EC - leak_EV - ceil(n h(Q_hat)) - 64`.

QBER where `1 - 2 h(Q)` crosses zero, from `asymptotic_qber_threshold()`: `0.110027864439`.

### Bit-flip sweep, no eavesdropper, no loss

| noise_p | model | model_qber | loss | eve | sifted | qber_hat | qber_actual | leaked | final_len | keys_equal | rate_sifted | rate_pulse | abort |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.00 | bit_flip | 0.000000 | 0.000000 | no | 9901 | 0.000000 | 0.000000 | 36 | 8811 | yes | 0.889910 | 0.440550 | none |
| 0.01 | bit_flip | 0.010000 | 0.000000 | no | 9901 | 0.007071 | 0.010706 | 889 | 7417 | yes | 0.749116 | 0.370850 | none |
| 0.02 | bit_flip | 0.020000 | 0.000000 | no | 9901 | 0.018182 | 0.020604 | 1501 | 6177 | yes | 0.623876 | 0.308850 | none |
| 0.04 | bit_flip | 0.040000 | 0.000000 | no | 9901 | 0.035354 | 0.042521 | 2660 | 4221 | yes | 0.426321 | 0.211050 | none |
| 0.06 | bit_flip | 0.060000 | 0.000000 | no | 9901 | 0.056566 | 0.060802 | 3501 | 2550 | yes | 0.257550 | 0.127500 | none |
| 0.08 | bit_flip | 0.080000 | 0.000000 | no | 9901 | 0.075758 | 0.080800 | 4371 | 1026 | yes | 0.103626 | 0.051300 | none |
| 0.10 | bit_flip | 0.100000 | 0.000000 | no | 9901 | 0.101010 | 0.101808 | 5072 | 0 | n/a | 0.000000 | 0.000000 | non_positive_secret_length |
| 0.12 | bit_flip | 0.120000 | 0.000000 | no | 9901 | 0.126263 | 0.122008 | 0 | 0 | n/a | 0.000000 | 0.000000 | qber_above_abort_threshold |

Noise probability 0.10: the length formula returned -433, so the session aborted with `non_positive_secret_length` and emitted no key.

### Other scenarios

#### depolarizing lambda=0.04 (matched-basis QBER = lambda/2)

| noise_p | model | model_qber | loss | eve | sifted | qber_hat | qber_actual | leaked | final_len | keys_equal | rate_sifted | rate_pulse | abort |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.04 | depolarizing | 0.020000 | 0.000000 | no | 9951 | 0.017085 | 0.021807 | 1577 | 6197 | yes | 0.622751 | 0.309850 | none |

#### bit-flip p=0 with intercept-resend

| noise_p | model | model_qber | loss | eve | sifted | qber_hat | qber_actual | leaked | final_len | keys_equal | rate_sifted | rate_pulse | abort |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.00 | bit_flip | 0.250000 | 0.000000 | yes | 10023 | 0.248503 | 0.238452 | 0 | 0 | n/a | 0.000000 | 0.000000 | qber_above_abort_threshold |

#### bit-flip p=0.02 with erasure probability 0.5

| noise_p | model | model_qber | loss | eve | sifted | qber_hat | qber_actual | leaked | final_len | keys_equal | rate_sifted | rate_pulse | abort |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.02 | bit_flip | 0.020000 | 0.500000 | no | 5036 | 0.007937 | 0.019658 | 796 | 3369 | yes | 0.668983 | 0.168450 | none |

#### simplified far-field downlink, bit-flip p=0.01

| noise_p | model | model_qber | loss | eve | sifted | qber_hat | qber_actual | leaked | final_len | keys_equal | rate_sifted | rate_pulse | abort |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.01 | bit_flip | 0.010000 | 0.990099 | no | 503 | 0.020000 | 0.005964 | 68 | 256 | yes | 0.508946 | 0.002560 | none |

Simplified far-field transmittance recorded by this run (`free_space_transmittance`): `0.009900663347`.
Geometry passed to FreeSpaceParams: distance_km=500, receiver_diameter_m=1, divergence_urad=10, atmospheric_db_per_km=0, optical_efficiency=0.5, pulses=100000, noise model bit_flip, noise_probability=0.01.

`qber_actual` compares the two sifted strings inside the simulator. The protocol does not use it. `keys_equal` is the final privacy-amplified strings, or `n/a` when no final key is produced. `rate_sifted` is final key length divided by sifted length. `rate_pulse` is final key length divided by transmitted pulses.
