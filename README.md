# bb84sim

[![CI](https://github.com/xavtos123/bb84-qkd-simulator/actions/workflows/ci.yml/badge.svg)](https://github.com/xavtos123/bb84-qkd-simulator/actions/workflows/ci.yml)

Classical simulation of the BB84 quantum key distribution pipeline: sifting, QBER estimation, Cascade information reconciliation, error verification, and Toeplitz privacy amplification.

This is a portfolio project by Xavier Frederick, a Doctor of Computer Science (Big Data Analytics) candidate working on post-quantum cryptography and QKD. It is a teaching and engineering model of the *classical* post-processing, aimed at someone who needs to reason about QKD failure modes (noise, loss, intercept-resend, finite blocks) in a space and aerospace cybersecurity setting. The `run` command is not a quantum-optical link budget. The satellite command below is a simplified one, and the package does not produce keys.

The reconciler never receives the other party's string. It only asks for parities. A sampled QBER estimate, not an oracle comparison of the two keys, decides whether the session aborts.

## Overview

One session does the following.

1. Alice draws random bits and random bases. Bob draws random bases.
2. A stochastic channel applies loss, bit-flip or depolarizing noise, and an optional intercept-resend eavesdropper.
3. Sifting keeps detections where the bases match.
4. A random sample of the sifted bits is compared in public and then removed. If the sample QBER is at least 11%, the session aborts.
5. Cascade (Brassard–Salvail) reconciles the remainder. Every parity Alice publishes counts as one leaked bit.
6. A truncated SHA-256 tag checks that the strings match. A mismatch aborts. The tag length counts as leakage.
7. A Toeplitz hash compresses the reconciled string. The output length is the finite-block simplification below. A non-positive length aborts.

Reported rates are whatever that formula returns on the block that was actually processed. They are not the asymptotic Shor–Preskill rate, and the figure below plots both so the gap is visible.

## Installation

Python 3.11 or newer. The core package is standard-library only. Matplotlib is used by the results script.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

One benign session and one intercept-resend session, through the library API:

```bash
python3 examples/run_bb84.py
```

The CLI accepts the same knobs (`bb84sim run --help`). For the benign configuration:

```bash
bb84sim run --pulses 20000 --seed 1 --noise-model bit_flip --noise-probability 0.02
```

Add `--eve` for intercept-resend, `--loss 0.3` for erasures, or `--distance-km`, `--receiver-diameter-m`, and `--divergence-urad` together for the simplified free-space erasure. `--json` prints the same metrics without the final key bits.

`bb84sim satellite` evaluates one overhead pass and writes CSV or JSON. The parameter sources and a sample of that output are in [Satellite downlink](#satellite-downlink).

Output of `python3 examples/run_bb84.py` on Python 3.12:

```text
========================================================================
Bit-flip channel, no eavesdropper
========================================================================
BB84 simulation

pulses                              20000
seed                                1
noise model                         bit_flip
noise probability                   0.020000
loss probability                    0.000000
free-space transmittance            n/a
eve intercept-resend                no
model conditional QBER              0.020000
detected count                      20000
sifted length                       10105
QBER sample size                    1010
QBER sample errors                  19
QBER estimate                       0.018812
QBER actual (diagnostic)            0.017813
aborted                             no
abort reason                        none
post-sample length                  9095
reconciled length                   9095
Cascade corrections                 161
Cascade first block size            39
Cascade leaked bits                 1334
verification leaked bits            32
leaked bits                         1366
privacy sacrifice bits              1226
privacy margin bits                 64
formula secret length               6439
final key length                    6439
alice == bob final keys             yes
reconciled keys equal (diagnostic)  yes
verification passed                 yes
secret key rate per pulse           0.321950
secret key rate per sifted bit      0.637209
asymptotic rate per sifted bit      0.730567

Simulation output only. These bits are not a secret key and must not be used for encryption. The run is not a quantum-channel experiment and not a security certificate.

========================================================================
Intercept-resend, noiseless channel
========================================================================
BB84 simulation

pulses                              20000
seed                                1
noise model                         bit_flip
noise probability                   0.000000
loss probability                    0.000000
free-space transmittance            n/a
eve intercept-resend                yes
model conditional QBER              0.250000
detected count                      20000
sifted length                       9922
QBER sample size                    992
QBER sample errors                  228
QBER estimate                       0.229839
QBER actual (diagnostic)            0.256501
aborted                             yes
abort reason                        qber_above_abort_threshold
post-sample length                  8930
reconciled length                   0
Cascade corrections                 0
Cascade first block size            0
Cascade leaked bits                 0
verification leaked bits            0
leaked bits                         0
privacy sacrifice bits              0
privacy margin bits                 64
formula secret length               n/a
final key length                    0
alice == bob final keys             n/a
reconciled keys equal (diagnostic)  n/a
verification passed                 n/a
secret key rate per pulse           0.000000
secret key rate per sifted bit      0.000000
asymptotic rate per sifted bit      0.000000

Simulation output only. These bits are not a secret key and must not be used for encryption. The run is not a quantum-channel experiment and not a security certificate.
```

On the benign run the length formula is visible in the fields: `9095 - 1334 - 32 - 1226 - 64 = 6439`. The intercept-resend run estimates QBER `0.229839` (model value `0.250000`, diagnostic on the full sifted string `0.256501`) and aborts before Cascade, so leaked bits stay 0. The sample (992 bits, 228 errors) moved the estimate, and the estimate is what the protocol uses.

`QBER actual (diagnostic)` and `reconciled keys equal (diagnostic)` compare the two strings inside the simulator after the decisions have been made. Abort, reconciliation, and the key length do not read them.

## Design

### Preparation, noise, loss, eavesdropping

Each pulse is a classical pair `(bit, basis)`. Bases are uniform and independent. There is no qubit state vector.

* **Bit-flip.** If Bob measures in the preparation basis, his bit flips with probability `p` (`--noise-probability`). The conditional QBER is `p`.
* **Depolarizing.** With probability `λ` the received state is replaced by the completely mixed state, so a matched-basis measurement is uniformly random and the conditional QBER is `λ/2`. `--noise-probability` stores `λ`, not the QBER.
* **Loss.** Each pulse is erased independently with the configured probability and produces no detection. Erasure does not, by itself, change the conditional QBER. Real receivers are not like that: dark counts dominate when the signal is weak, and the QBER rises. The `run` path omits dark counts on purpose. The satellite downlink puts a two-detector yield into both the erasure probability and the QBER.
* **Intercept-resend.** Eve sits at the transmitter, measures in a random basis, and resends the BB84 state she found. Loss and noise then act on what she resent. Conditional on detection and on Bob matching Alice, the QBER is `0.25 + 0.5 q`, where `q` is the channel's matched-basis error probability. With `q = 0` that is exactly 1/4. The implementation follows that expression; the runs above land near it, not on it, because the sample and the sifted string are finite.

An optional free-space switch replaces the erasure probability with a simplified far-field collection fraction. With range `L`, receiver radius `r`, and far-field 1/e² beam radius `w(L) = θ L`:

```text
eta_geo = 1 - exp(-2 r^2 / w(L)^2)
eta_atm = 10^(-α L_km / 10)
eta     = clip(η_opt * eta_atm * eta_geo, 0, 1)
```

`θ` is `--divergence-urad` in radians. This is a centered Gaussian integral plus a lumped Beer–Lambert term and a constant optical efficiency. It applies the atmospheric factor to the whole slant range, including the vacuum above the atmosphere. It ignores beam waist, pointing jitter, turbulence, background light, and detector effects. The channel then treats `1 - η` as an i.i.d. erasure. The satellite command does not call this function.

### Sifting and QBER estimation

Sifting keeps detections whose bases match. Basis announcements are treated as public and are not counted as secret-key leakage. A fraction of the sifted positions (default 10%) is compared and removed. The estimate is `errors / sample_size`. The session aborts when that estimate is **greater than or equal to 0.11**.

The abort threshold is the conventional one-way figure of about 11%. The QBER at which `1 - 2 h(Q)` is zero, computed by `asymptotic_qber_threshold()`, is `0.110027864439` on this code (see the results section). `h` is the binary entropy

```text
h(Q) = -Q log2(Q) - (1-Q) log2(1-Q)
```

with `h(0) = h(1) = 0`. The threshold used by the session is the round value 0.11, not that root. At a sample QBER of 0.11 the asymptotic expression is already about zero, and the finite-block penalties below would remove the rest.

The estimate is the raw sample mean. There is no confidence interval and no phase-error inflation. A low sample can understate the error rate and the formula will then overstate the key length. One row in the results does this.

### Cascade

The implementation is the original Brassard–Salvail schedule, as used with `k1 = ceil(0.73 / Q_hat)` by Martinez-Mateo, Elkouss, and Martin (arXiv:1407.3257):

* four passes by default
* pass 1 in natural order, later passes shuffled with public randomness
* block size doubles each pass and is capped at the string length
* a parity mismatch triggers binary search, which asks for the parity of one half and infers the other
* a correction on a later pass flips the error parity of the earlier block that contains that bit, and binary search runs on the smallest newly odd block until every tracked block is even again

`Q_hat = 0` selects a single block, the limit of `0.73 / Q`. Even-sized error patterns are then invisible to parity, and verification is what rejects them. That case is a test, not a fallback that peeks at Alice's key.

Leakage is one bit for each parity Alice publishes. The shuffle is public randomness and is not counted. Bob's match/mismatch replies are not added on top: given Alice's parity they are the parity of the error pattern, and the quantity subtracted here is the number of linear equations Alice discloses about her string (Brassard and Salvail; the discussion in arXiv:1407.3257). This is not a composable leakage bound. There is no BICONF round, no sub-block reuse, and no LDPC code. Cascade does not promise that every error is gone.

### Verification and privacy amplification

Verification publishes the leading bits of SHA-256 of the raw 0/1 byte string (default 32 bits) and counts that full width as leakage. It is an error-detection tag, not the privacy-amplification hash. A mismatch aborts. A collision could in principle accept two different strings; the tag width is the only control on that, and it is not a security proof.

Privacy amplification multiplies the reconciled string by a public random binary Toeplitz matrix over GF(2) (Hayashi and Tsurumaru, arXiv:1107.0589). The seed length is `n + ℓ - 1`. The seed is public and is not subtracted as leakage. This is the plain Toeplitz family, not the modified `[I | T]` matrix.

The output length is

```text
ℓ = n - leak_EC - leak_EV - ceil(n * h(Q_hat)) - s
```

* `n` is the reconciled length, after the QBER sample has been removed
* `leak_EC` is the number of Cascade parity bits Alice published
* `leak_EV` is the verification-tag width
* `ceil(n * h(Q_hat))` is the privacy-amplification sacrifice standing in for one copy of `h(Q)` in the asymptotic rate `1 - 2 h(Q)` (Shor and Preskill, 2000)
* `s` is a constant margin, default 64 bits

The other copy of `h(Q)` in the asymptotic rate is replaced by the observed classical leakage `leak_EC + leak_EV`, which for Cascade is larger than `n h(Q)`. The sample bits are not subtracted again; they were revealed in full and deleted. If `ℓ` is not positive the session aborts and emits nothing. `s` is not an ε-security term.

That expression is a finite-block simplification. It is not the composable finite-key analysis of Tomamichel, Lim, Gisin, and Renner (Nature Communications 3, 634, 2012). Two further caveats belong next to the formula. Cascade is two-way interactive post-processing, while the Shor–Preskill rate is a one-way result, so counting Cascade's leak and then subtracting `n h(Q_hat)` is an engineering estimate, not a theorem that covers this transcript. And `Q_hat` is the raw sample mean, not an upper bound.

### Metrics

| Field | Definition |
| --- | --- |
| sifted length | detections with matching bases, before the sample is removed |
| QBER estimate | errors in the public sample, divided by the sample size |
| leaked bits | Cascade parity bits plus the verification-tag width |
| final key length | `ℓ` when a key is emitted, otherwise 0 |
| alice == bob final keys | whether the two Toeplitz outputs match; `n/a` if no key is emitted |
| secret key rate per pulse | final key length divided by transmitted pulses |
| secret key rate per sifted bit | final key length divided by sifted length |
| asymptotic rate per sifted bit | `max(0, 1 - 2 h(Q_hat))`, a reference, not the length achieved |

`random.Random` supplies every coin flip from the session seed. It is deterministic and it is not a cryptographic generator. Do not use the output as a key.

## Results

Regenerate the table, `results/sweep.json`, and the figure with:

```bash
python3 examples/generate_results.py --pulses 20000 --seed 7 --free-space-pulses 100000 --out-dir results
```

The block below is the stdout of that command. The same text is stored in `results/sweep.md`.

```text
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
```

![Simulated secret fraction against estimated QBER](results/key_rate_vs_qber.png)

*The dashed curve is `max(0, 1 - 2 h(Q))` evaluated by `asymptotic_secret_fraction`. It is not a fit. Circles are sessions that emitted a key. Crosses aborted. Same command as the table.*

Every bit-flip row sifts 9901 bits. For that noise model each pulse consumes the same number of random draws regardless of `p`, and the basis and loss draws happen before the noise coin, so this seed keeps the same sifted positions while the bit errors change.

Reading the rows, without treating them as a security result:

* At zero noise the only classical leak is 4 Cascade parities (one per pass, on a single block) plus the 32-bit tag, and the margin takes 64 more bits. Final length 8811 from 9901 sifted bits, rate per sifted bit 0.889910, against an asymptotic reference of 1.
* The fraction falls as the bit-flip probability rises. Where a key is produced, the two final strings match (`keys_equal = yes`).
* At noise probability 0.10 the sample QBER is 0.101010, which is under the 0.11 abort, and the diagnostic QBER is 0.101808. Cascade still publishes 5072 parity bits. The length formula returns -433, so the session emits no key. Being under 11% is not, on a block of this size with this margin, enough.
* At noise probability 0.12 the sample QBER is 0.126263 and the session aborts before Cascade. Leaked bits are 0 because nothing was published except the sample, and the sample is removed rather than counted in `leaked`.
* Depolarizing `λ = 0.04` has model QBER 0.020000. That run sifted 9951 bits, estimated QBER 0.017085, and emitted 6197 bits (`keys_equal = yes`). The bit-flip row at `p = 0.02` emitted 6177. Same order of magnitude, different random stream.
* Intercept-resend with `p = 0` has model QBER 0.250000. The sample estimate was 0.248503 and the diagnostic QBER was 0.238452. The session aborted. No final key.
* An erasure probability of 0.5, with bit-flip `p = 0.02`, sifted 5036 bits and emitted 3369 (rate per pulse 0.168450, about half the no-loss row's 0.308850). The sample QBER on that row is 0.007937 while the diagnostic QBER is 0.019658. The formula used the lower number. That is an optimistic length, and it is why a confidence bound is not optional in a real post-processing stack. This simulator does not apply one.
* The simplified downlink (500 km, 1 m receiver, 10 µrad far-field divergence, no atmosphere term, optical efficiency 0.5, 100000 pulses, bit-flip 0.01) recorded transmittance `0.009900663347` and loss `0.990099`. It sifted 503 bits and emitted 256. The rate per pulse is 0.002560. The diagnostic QBER is 0.005964, not higher than the low-loss runs: the model has no dark counts, so loss does not punish the error rate. Do not use 0.002560, or this transmittance, to size a flight terminal.

## Satellite downlink

`bb84sim satellite` is a separate model of one satellite-to-ground pass. Bedington, Arrazola, and Ling (npj Quantum Information 3, 30, 2017) review the regime this is aimed at: on a downlink, diffraction dominates the loss, and the QBER rises once detector dark counts and sky background compete with the collected signal. Their review also records the practical fact this repository already uses, that BB84-type post-processing yields no key once the QBER is above about 11%. The code does not reproduce their Table 1.

Each sample computes a link budget, then calls the same `run_bb84` path as `bb84sim run`. The click probability `Y_1` becomes an erasure probability `1 - Y_1`. The model QBER `e_1` becomes a homogeneous bit-flip probability. Cascade, the verification tag, the finite-block length, and the 11% abort are unchanged. A sample that aborts does not stop the rest of the pass.

### Link budget

Slant range at altitude `h` and elevation `ε`, for a spherical Earth of radius `R` (Pirandola, Phys. Rev. Research 3, 023130, 2021, Eq. (1), with zenith angle `π/2 - ε`):

```text
L = sqrt((R + h)^2 - R^2 cos^2 ε) - R sin ε
```

The pass is a circular two-body orbit that flies through the zenith. Mean motion is `sqrt(μ / a^3)` with the WGS-84 gravitational parameter `μ = 3.986004418×10^14 m^3/s^2`. Samples are uniform in time between the two epochs at `--min-elevation-deg`. Earth rotation, oblateness, and a pass whose highest elevation is below 90° are not in the model. The ground station is at sea level.

Diffraction is a collimated Gaussian with the waist at the transmitter (Pirandola 2021, Eqs. (4) and (7)):

```text
w(L) = w_0 * sqrt(1 + (L / z_R)^2)
z_R  = π w_0^2 / λ
η_d  = 1 - exp(-2 a_R^2 / w(L)^2)
```

`a_R` is the receiver aperture radius. The transmitter aperture clips a centered Gaussian by the same integral, `1 - exp(-2 a_T^2 / w_0^2)`, and that factor multiplies the power. The beam that then propagates is still the unclipped Gaussian. A secondary-mirror obstruction is not included.

Atmospheric transmittance is one zenith value raised to the Kasten–Young air mass (Appl. Opt. 28, 4735, 1989):

```text
X(ε) = 1 / (sin ε + 0.50572 (ε_deg + 6.07995)^(-1.6364))
η_atm = T_zenith ^ X(ε)
```

That is a fit to sea-level solar air mass, used here as a relative path length. It is not a slant integral of density, not MODTRAN, and not spectral. The default `T_zenith` is Pirandola's 800 nm exponential atmosphere, `exp(-5×10^{-6} × 6600) ≈ 0.967`. It is the wrong number at any other wavelength.

Pointing and turbulence are one non-negative dB term, `10^(-L_dB / 10)`, constant for the whole pass. There is no `C_n^2` profile and no fading distribution. The default is 0 dB. Liao et al. (Nature 549, 43, 2017) estimate pointing loss under 3 dB and atmospheric absorption plus turbulence of 3–8 dB at 1200 km. Those are single-range ranges, not this constant, and they are not the default.

Detection follows Ma, Qi, Zhao, and Lo, Phys. Rev. A 72, 012326 (2005), Eqs. (6), (7), and (9). Bob measures in one basis with two threshold detectors. Each detector's noise click probability is `1 - exp(-(R_dark + R_background) τ)`, and `Y_0` is the probability that either detector clicks. Background is already a click rate per detector after filtering; the code does not convert radiance. With system transmittance `η` (truncation, diffraction, atmosphere, pointing, receiver optics, and detector efficiency):

```text
Y_1 = 1 - (1 - Y_0) (1 - η)
e_1 = (Y_0 / 2 + e_mis η) / Y_1
```

`e_mis` is `--misalignment`. The Monte Carlo does not draw signal clicks and dark clicks pulse by pulse. Every kept pulse is erased with probability `1 - Y_1` and, on a basis match, flipped with probability `e_1`.

Two analytical rates are written beside the session. Both are infinite-block expressions, and both are set to 0 when `e_1` or, for the decoy rate, the overall signal QBER is at least the abort threshold. The high-QBER side of `h(Q) = h(1 - Q)` is included in that cutoff: this simulator does not flip the string.

The single-photon rate, per pulse, is `q Y_1 max(0, 1 - 2 h(e_1))` with `q = 1/2`.

The decoy column is the infinite-key, infinite-decoy limit of Lo, Ma, and Chen, Phys. Rev. Lett. 94, 230504 (2005), Eq. (11), which they identify with the GLLP rate (Gottesman, Lo, Lütkenhaus, and Preskill, Quantum Inf. Comput. 4, 325, 2004). Gains use the Poisson sum of Ma et al. Eqs. (6)–(7), before their `Y_0 ≪ 1` simplification:

```text
Q_μ     = Y_0 + (1 - Y_0) (1 - exp(-η μ))
E_μ Q_μ = (Y_0 / 2) + e_mis (1 - Y_0) (1 - exp(-η μ))
Q_1     = Y_1 μ exp(-μ)
R       = q {-Q_μ f h(E_μ) + Q_1 [1 - h(e_1)]}
```

`f` defaults to 1, the Shannon limit stated by Ma et al. Decoy intensities are not simulated, `Y_1` and `e_1` are taken from the channel model rather than estimated, and there is no finite-key term. The Cascade parity count is not substituted for `f`. It is reported on its own, from the session.

### Defaults

Every default is also in `PARAMETER_NOTES`, which the JSON file copies. Overrides in the sample command below are marked there.

| Input | Default | Where the number comes from |
| --- | --- | --- |
| altitude | 500 km | Liao et al. 2017 quote a Micius altitude of about 500 km. This is not their ephemeris. |
| wavelength | 800 nm | Chosen so it matches the extinction below. It is not the 848.6 nm Micius downlink. |
| transmitter waist | 0.20 m | Collimated waist in Pirandola 2021, Fig. 1. Far-field half-angle `λ/(π w_0)` is about 1.27 μrad. Liao et al. report about 10 μrad from a 300 mm aperture; that is a smaller waist and is not this default. |
| transmitter aperture | 0.70 m | Illustrative, not from a specific mission. Large enough that the 0.20 m waist is clipped by under 1%. |
| receiver aperture | 0.80 m | Twice the 40 cm receiver radius in Pirandola 2021, Fig. 1. |
| receiver optics | 1 | Pirandola's `η_eff = 0.4` already folds detector efficiency and other receiver optics together. It is placed entirely in the next row. |
| detector efficiency | 0.4 | That `η_eff`. |
| dark-count rate | 25 Hz | Liao et al. 2017 write "dark counts < 25 Hz". The value used is that upper bound, not a measured operating point. |
| background rate | 0 | Illustrative night case. Not a measured sky. |
| gate width | 1 ns | Illustrative, not from a specific mission. Liao et al. give a 0.2 ns pulse and 350 ps jitter, not this window. |
| misalignment | 0 | No optical error unless the flag is set. |
| pointing loss | 0 dB | The lumped term is off. |
| zenith transmittance | `exp(-5e-6 × 6600)` | Pirandola 2021 at 800 nm. |
| Earth radius | 6371 km | The mean radius Pirandola 2021 uses. |
| decoy `μ` | 0.8 | Liao et al. 2017, `μ_s` at the telescope. Used only in the analytical column. The wavelength default is still 800 nm. |
| error-correction `f` | 1 | Shannon limit in Ma et al. 2005. |

With the default 25 Hz dark-count rate and the default 1 ns gate, `Y_0` is about `5×10^{-8}`. On the default 0.20 m waist that is far below the zenith signal, so a default night pass is not dark-count limited. Raising `--background-rate-hz`, or shrinking the waist, is what moves the low-elevation samples into the noise.

### Limits

* Finite-key analysis is not implemented. The JSON field `finite_key` is false. The session length remains the finite-block simplification already documented, which is not a composable finite-key bound and does not report an ε.
* The Monte Carlo source is one perfect qubit per pulse. Photon-number splitting, decoy intensities, and a weak coherent state are not simulated. `decoy_pulses_simulated` is false.
* Nothing here has been validated against a flight, a tracking pass, or the Micius link loss. Liao et al. estimate about 22 dB of diffraction at 1200 km for their ~10 μrad beam. This default waist is tighter than that, and the sample below uses yet another waist. Do not compare either number with 22 dB.
* The orbit is the zenith-crossing circle above. A real LEO pass has Earth rotation, a maximum elevation set by the ground track, and a station that is usually not at sea level. Xinglong, in the Liao paper, is at about 890 m. That height is not modeled.
* Turbulence is not a random channel. One dB number cannot represent scintillation, beam wander, or an outage probability.
* The Kasten–Young factor scales a single zenith transmittance. It is a poor description of aerosols, of a mountain site, and of a wavelength other than the 800 nm used to pick `T_zenith`.
* On a short block the abort uses the sample QBER, which can sit above or below `e_1`. One row of the sample below is a sample of zero that leaves residual errors for the verification tag.

### Running it

The sample below is the command that wrote `results/satellite_pass.csv` and `results/satellite_pass.json`. It is not the default configuration. Relative to the table above it sets a 5 cm waist, a 30 cm transmitter aperture, detector efficiency 0.5, dark counts off, misalignment 0.01, and a background of `3×10^5` clicks per second per detector. Those six values are illustrative, not from a specific mission. They exist so that a 20 000-pulse block still reaches Cascade at zenith and still crosses the abort threshold at 10°. Altitude, wavelength, receiver aperture, zenith transmittance, Earth radius, `μ`, and `f` stay at the defaults. Pointing loss stays 0 dB. The margin is 16 bits and the verification tag is 8 bits so the length formula can come out positive on a few hundred sifted bits; that choice is not a security parameter.

```bash
bb84sim satellite \
  --output results/satellite_pass.csv \
  --seed 1 \
  --samples 5 \
  --min-elevation-deg 10 \
  --pulses-per-sample 20000 \
  --sample-fraction 0.2 \
  --verification-bits 8 \
  --pa-margin 16 \
  --min-sifted-bits 16 \
  --transmitter-waist-m 0.05 \
  --transmitter-aperture-m 0.30 \
  --receiver-aperture-m 0.80 \
  --detector-efficiency 0.5 \
  --dark-count-rate-hz 0 \
  --background-rate-hz 300000 \
  --misalignment 0.01
```

Stdout of that command:

```text
wrote results/satellite_pass.csv
samples 5 seed 1
```

The same arguments with `--output results/satellite_pass.json --format json` print:

```text
wrote results/satellite_pass.json
samples 5 seed 1
```

The CSV file, exactly as written:

```text
sample_index,time_from_closest_approach_s,elevation_deg,slant_range_m,earth_central_angle_rad,airmass,eta_truncation,eta_diffraction,eta_atmosphere,eta_pointing,eta_receiver_optics,eta_detector,eta_system,background_yield,detection_probability,qber_model,asymptotic_rate_per_pulse,decoy_asymptotic_rate_per_pulse,pulses,detected_count,sifted_length,qber_estimate,qber_actual_diagnostic,cascade_leaked_bits,verification_leaked_bits,leaked_bits,formula_secret_length,final_key_length,abort_reason,secret_key_rate_per_pulse
0,-221.317974783,10,1694567.22115,-0.245332820907,5.58603587985,0.99999998477,0.0042869164539,0.831653672334,1,1,0.5,0.00178261487879,0.000599820035995,0.00238136566666,0.13342602996,0,0,20000,45,22,0.5,0.272727272727,0,0,0,,0,qber_above_abort_threshold,0
1,-110.658987392,28.0715302076,952817.470589,-0.122666410454,2.11802055261,0.99999998477,0.0134957508434,0.932492026439,1,1,0.5,0.0062923399303,0.000599820035995,0.00688838569473,0.0526732145063,0.00139389349409,0,20000,145,79,0.0625,0.0253164556962,15,8,23,2,2,none,0.0001
2,0,90,500000,0,0.999711991856,0.99999998477,0.0481320902921,0.967547755379,1,1,0.5,0.0232850476073,0.000599820035995,0.0238709008052,0.0223184076051,0.00825295835953,0.00200073476144,20000,514,261,0.0384615384615,0.0191570881226,35,8,43,100,100,none,0.005
3,110.658987392,28.0715302076,952817.470589,0.122666410454,2.11802055261,0.99999998477,0.0134957508434,0.932492026439,1,1,0.5,0.0062923399303,0.000599820035995,0.00688838569473,0.0526732145063,0.00139389349409,0,20000,134,69,0,0.0289855072464,4,8,12,,0,reconciliation_verification_failed,0
4,221.317974783,10,1694567.22115,0.245332820907,5.58603587985,0.99999998477,0.0042869164539,0.831653672334,1,1,0.5,0.00178261487879,0.000599820035995,0.00238136566666,0.13342602996,0,0,20000,45,20,0.25,0.1,0,0,0,,0,qber_above_abort_threshold,0
```

Reading those five rows, as output of this command and not as a link budget for a terminal:

* At 10° on the way up, slant range is 1694567.22115 m, system transmittance is `0.00178261487879`, and the model QBER is `0.13342602996`. The analytical rates are 0. The session sifted 22 bits, estimated QBER 0.5, and aborted with `qber_above_abort_threshold` before Cascade, so the parity count is 0. The matching row on the way down estimated 0.25 and aborted the same way.
* At zenith the range is 500000 m, transmittance is `0.0232850476073`, and the model QBER is `0.0223184076051`. The session sifted 261 bits and estimated `0.0384615384615`. Cascade published 35 parity bits and the 8-bit tag was accepted. The length formula on the 209 bits left after the sample is `209 - 35 - 8 - 50 - 16 = 100`, where 50 is `ceil(209 h(Q_hat))` and 16 is the margin. Final key length 100. The single-photon analytical rate is `0.00825295835953` per pulse. The decoy analytical rate is `0.00200073476144` per pulse. The simulated rate, 100/20000, is 0.005.
* At 28.07° on the way up the model QBER is `0.0526732145063` and the decoy column is already 0: with `μ = 0.8` the infinite-decoy expression does not clear the error-correction term, while the single-photon expression is still `0.00139389349409`. The session estimated 0.0625, leaked 15 Cascade bits plus the 8-bit tag, and emitted 2 bits. Same check as the zenith row: 63 bits remained after the sample, and `63 - 15 - 8 - 22 - 16 = 2`.
* At 28.07° on the way down the geometry matches, and the sample QBER is 0. The diagnostic QBER on the sifted string is `0.0289855072464`. Cascade, given an estimate of 0, published 4 parity bits and left errors. Verification failed, the formula length is empty, and the final length is 0. The abort reason is `reconciliation_verification_failed`. A short sample can understate the error rate; the length formula is then not even reached.

The JSON twin carries the same rows, the config that produced them, `parameter_notes`, `finite_key: false`, and `decoy_pulses_simulated: false`. `bb84sim satellite` writes no chart. Key bits are not written.

### Figures

Figures by Xavier Frederick, drawn from `results/satellite_pass.csv` by the scripts in `tools/visuals/`.

![Satellite-pass simulation by Xavier Frederick](docs/img/bb84_satellite_pass.gif)

*Simulated, single illustrative pass; infinite-key bounds; not mission data. Generated from results/satellite_pass.csv (commit 9004c4a).*

Satellite motion between the 5 real samples is interpolated for display. HUD values come only from the real samples.

![Satellite-pass chart by Xavier Frederick](docs/img/bb84_satellite_pass.png)

*Simulated, single illustrative pass; infinite-key bounds; not mission data. Generated from results/satellite_pass.csv (commit 9004c4a).*

Of the 5 samples, 3 abort. Both 10° samples exceed the 11% QBER threshold, and the descending 28° sample fails reconciliation verification at 5.27% model QBER. The zenith sample yields 100 bits, and the ascending 28° sample yields 2 bits.

## Tests

```bash
pytest
ruff check src tests examples
ruff format --check src tests examples
```

The suite locks the behavior that is easy to fake:

* a single known error is corrected from parity queries, with a fixed leak count, and the input list is not modified
* an even pair of errors that hides in pass 1 is corrected only after a later pass splits the block, which is the cascade step
* one pass leaves that even pair untouched
* a parity oracle that always agrees with Bob flips nothing
* random errors at a few percent are corrected through an object that exposes `parity` and no key attribute
* a clean public sample hiding six even-parity errors does not repair them; verification fails and no key is emitted
* an all-error string aborts on the QBER threshold before Cascade runs
* intercept-resend on a noiseless channel aborts with a sample QBER near 1/4
* the secret length matches `n - leak_EC - leak_EV - ceil(n h(Q)) - s`, including a negative result
* Toeplitz output matches a direct matrix product, is linear over GF(2), and has the requested length
* two sessions with the same seed return the same final bits
* bit-flip, depolarizing, erasure, and free-space transmittance match the formulas above within a wide statistical band
* diffraction transmittance falls as range grows, and every satellite transmittance factor stays inside [0, 1]
* the model QBER rises when the background rises or the signal transmittance falls, and both analytical rates are 0 at or above the 0.11 abort
* one fixed seed repeats a pass, including the final bits
* a three-sample pass aborts at 10° with `qber_above_abort_threshold` and emits a key at zenith

## Scope and limitations

This repository is a simulation of BB84 measurement records and of the classical messages that follow them. It is not a quantum channel, a photon source, a detector, or a security proof, and it is not certified for any operational system.

In particular:

* The Monte Carlo source is a perfect single qubit. It does not emit a weak coherent pulse, does not simulate decoy intensities, and does not include basis-dependent detector efficiency or Trojan-horse and detector-control attacks. `bb84sim satellite` also writes an infinite-key, infinite-decoy formula for a hypothetical Poisson source. That number is not a result of the pulse simulation, and finite-key analysis is absent from both paths.
* On `bb84sim run`, loss is an independent erasure. Dark counts, afterpulsing, background photons, and time-tagging are absent there, so high loss does not raise the QBER. The far-field switch on that command is a closed-form Gaussian aperture model with optional lumped attenuation along the whole slant range. The satellite command adds a two-detector yield, an air-mass atmosphere, and an elevation sweep; its limits are in that section. Neither model is a tool for sizing a flight terminal.
* The public classical channel is assumed to be authenticated. The code does not authenticate it. Unauthenticated Cascade and privacy-amplification messages are not a QKD protocol; an on-path attacker can substitute them.
* Randomness is `random.Random` from a seed, for reproducibility. It is not an extractor and not a quantum random-number generator.
* QBER estimation uses the raw sample mean and a fixed 11% threshold. It does not compute a confidence interval, a phase-error bound, or a smooth min-entropy.
* The secret-length formula is the simplification written above. It is not a finite-key proof, it does not report an ε, and it does not justify the two-way Cascade transcript from the one-way Shor–Preskill theorem. The constant margin is a stand-in, not a derived penalty. When the sample underestimates the QBER, the formula overstates the key length.
* Cascade can leave residual errors. Verification is a truncated hash, not an information-theoretic identity test. LDPC reconciliation is not implemented.
* Final bits are printed only as a length and a match bit. They are simulation output. They must not be used to encrypt anything.

Nothing in the results section is a secret-key rate of a physical system.

## Development

Continuous integration is [`.github/workflows/ci.yml`](.github/workflows/ci.yml). On Ubuntu it installs the package with the `dev` extra and runs Ruff and pytest on Python 3.11 and 3.12.

Layout: `src/bb84sim/` (channel, satellite downlink, Cascade, privacy amplification, pipeline, CLI), `examples/run_bb84.py`, `examples/generate_results.py`, `tests/`, and `tools/visuals/` (scripts that regenerate the satellite-pass figures; not part of the package or the tests).

## References

* C. H. Bennett and G. Brassard, "Quantum cryptography: Public key distribution and coin tossing," *Proc. IEEE International Conference on Computers, Systems and Signal Processing*, Bangalore, 1984, pp. 175–179. Reprinted in *Theoretical Computer Science* 560, 7–11, 2014.
* G. Brassard and L. Salvail, "Secret-Key Reconciliation by Public Discussion," *EUROCRYPT 1993*, LNCS 765, Springer, pp. 410–423, 1994.
* P. W. Shor and J. Preskill, "Simple Proof of Security of the BB84 Quantum Key Distribution Protocol," *Physical Review Letters* 85, 441–444, 2000. Source of the asymptotic rate `1 - 2 h(Q)` used here as a reference.
* V. Scarani, H. Bechmann-Pasquinucci, N. J. Cerf, M. Dušek, N. Lütkenhaus, and M. Peev, "The security of practical quantum key distribution," *Reviews of Modern Physics* 81, 1301–1350, 2009. Review of practical QBER, intercept-resend, and post-processing.
* J. Martinez-Mateo, D. Elkouss, and V. Martin, "Demystifying the Information Reconciliation Protocol Cascade," *Quantum Information and Computation* 15, 453–477, 2015. arXiv:1407.3257. Source of the `ceil(0.73 / Q)` block size used for the original schedule.
* M. Hayashi and T. Tsurumaru, "Concise and tight security analysis of the Bennett–Brassard 1984 protocol with finite key lengths," *New Journal of Physics* 14, 093014, 2012. arXiv:1107.0589. Toeplitz hashing for privacy amplification. This simulator uses the matrix, not their finite-key bound.
* M. Tomamichel, C. C. W. Lim, N. Gisin, and R. Renner, "Tight finite-key analysis for quantum cryptography," *Nature Communications* 3, 634, 2012. The finite-key analysis this project does not implement.
* R. Bedington, J. M. Arrazola, and A. Ling, "Progress in satellite quantum key distribution," *npj Quantum Information* 3, 30, 2017. Review of downlink diffraction and of the QBER rising into the noise. This repository does not reproduce their link table.
* S.-K. Liao et al., "Satellite-to-ground quantum key distribution," *Nature* 549, 43–47, 2017. arXiv:1707.00542. Source of the 500 km altitude scale, the 25 Hz dark-count upper bound, and `μ_s = 0.8`. Not a reconstructed pass.
* H.-K. Lo, X. Ma, and K. Chen, "Decoy State Quantum Key Distribution," *Physical Review Letters* 94, 230504, 2005. Infinite-decoy key-rate expression used for the analytical column.
* X. Ma, B. Qi, Y. Zhao, and H.-K. Lo, "Practical decoy state for quantum key distribution," *Physical Review A* 72, 012326, 2005. Yield, gain, and QBER formulas. `f = 1` is their Shannon limit.
* D. Gottesman, H.-K. Lo, N. Lütkenhaus, and J. Preskill, "Security of quantum key distribution with imperfect devices," *Quantum Information and Computation* 4, 325–360, 2004. The GLLP rate that the decoy analysis builds on. The finite-data statistical bounds in that paper are not implemented.
* F. Kasten and A. T. Young, "Revised optical air mass tables and approximation formula," *Applied Optics* 28, 4735–4738, 1989. Elevation scaling of the zenith transmittance.
* S. Pirandola, "Satellite quantum communications: Fundamental bounds and practical security," *Physical Review Research* 3, 023130, 2021. Slant range, collimated-Gaussian collection, and the 800 nm zenith transmittance used as a default. The PLOB and finite-key rates in that paper are not implemented.

## License

MIT. See [LICENSE](LICENSE).
