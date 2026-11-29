# bb84sim

[![CI](https://github.com/xavtos123/bb84-qkd-simulator/actions/workflows/ci.yml/badge.svg)](https://github.com/xavtos123/bb84-qkd-simulator/actions/workflows/ci.yml)

Classical simulation of the BB84 quantum key distribution pipeline: sifting, QBER estimation, Cascade information reconciliation, error verification, and Toeplitz privacy amplification.

This is a portfolio project by Xavier Frederick, a Doctor of Computer Science (Big Data Analytics) candidate working on post-quantum cryptography and QKD. It is a teaching and engineering model of the *classical* post-processing, aimed at someone who needs to reason about QKD failure modes (noise, loss, intercept-resend, finite blocks) in a space and aerospace cybersecurity setting. It is not a quantum-optical link budget and it does not produce keys.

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
* **Loss.** Each pulse is erased independently with the configured probability and produces no detection. Erasure does not, by itself, change the conditional QBER. Real receivers are not like that: dark counts dominate when the signal is weak, and the QBER rises. This model omits dark counts on purpose.
* **Intercept-resend.** Eve sits at the transmitter, measures in a random basis, and resends the BB84 state she found. Loss and noise then act on what she resent. Conditional on detection and on Bob matching Alice, the QBER is `0.25 + 0.5 q`, where `q` is the channel's matched-basis error probability. With `q = 0` that is exactly 1/4. The implementation follows that expression; the runs above land near it, not on it, because the sample and the sifted string are finite.

An optional free-space switch replaces the erasure probability with a simplified far-field collection fraction. With range `L`, receiver radius `r`, and far-field 1/e² beam radius `w(L) = θ L`:

```text
eta_geo = 1 - exp(-2 r^2 / w(L)^2)
eta_atm = 10^(-α L_km / 10)
eta     = clip(η_opt * eta_atm * eta_geo, 0, 1)
```

`θ` is `--divergence-urad` in radians. This is a centered Gaussian integral plus a lumped Beer–Lambert term and a constant optical efficiency. It is not a satellite link budget. It ignores beam waist, pointing jitter, turbulence, background light, and detector effects. The channel then treats `1 - η` as an i.i.d. erasure.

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

## Scope and limitations

This repository is a simulation of BB84 measurement records and of the classical messages that follow them. It is not a quantum channel, a photon source, a detector, or a security proof, and it is not certified for any operational system.

In particular:

* Signals are perfect single qubits in the model. There are no multi-photon pulses, no decoy states, no basis-dependent detector efficiency, and no Trojan-horse or detector-control attacks.
* Loss is an independent erasure. Dark counts, afterpulsing, background photons, and time-tagging are absent, so high loss does not raise the QBER here. A real free-space or satellite downlink is often dark-count limited. The far-field transmittance is a closed-form Gaussian aperture model with optional lumped attenuation. It is not a link budget and it must not be used to design a terminal.
* The public classical channel is assumed to be authenticated. The code does not authenticate it. Unauthenticated Cascade and privacy-amplification messages are not a QKD protocol; an on-path attacker can substitute them.
* Randomness is `random.Random` from a seed, for reproducibility. It is not an extractor and not a quantum random-number generator.
* QBER estimation uses the raw sample mean and a fixed 11% threshold. It does not compute a confidence interval, a phase-error bound, or a smooth min-entropy.
* The secret-length formula is the simplification written above. It is not a finite-key proof, it does not report an ε, and it does not justify the two-way Cascade transcript from the one-way Shor–Preskill theorem. The constant margin is a stand-in, not a derived penalty. When the sample underestimates the QBER, the formula overstates the key length.
* Cascade can leave residual errors. Verification is a truncated hash, not an information-theoretic identity test. LDPC reconciliation is not implemented.
* Final bits are printed only as a length and a match bit. They are simulation output. They must not be used to encrypt anything.

Nothing in the results section is a secret-key rate of a physical system.

## Development

Continuous integration is [`.github/workflows/ci.yml`](.github/workflows/ci.yml). On Ubuntu it installs the package with the `dev` extra and runs Ruff and pytest on Python 3.11 and 3.12.

Layout: `src/bb84sim/` (channel, Cascade, privacy amplification, pipeline, CLI), `examples/run_bb84.py`, `examples/generate_results.py`, and `tests/`.

## References

* C. H. Bennett and G. Brassard, "Quantum cryptography: Public key distribution and coin tossing," *Proc. IEEE International Conference on Computers, Systems and Signal Processing*, Bangalore, 1984, pp. 175–179. Reprinted in *Theoretical Computer Science* 560, 7–11, 2014.
* G. Brassard and L. Salvail, "Secret-Key Reconciliation by Public Discussion," *EUROCRYPT 1993*, LNCS 765, Springer, pp. 410–423, 1994.
* P. W. Shor and J. Preskill, "Simple Proof of Security of the BB84 Quantum Key Distribution Protocol," *Physical Review Letters* 85, 441–444, 2000. Source of the asymptotic rate `1 - 2 h(Q)` used here as a reference.
* V. Scarani, H. Bechmann-Pasquinucci, N. J. Cerf, M. Dušek, N. Lütkenhaus, and M. Peev, "The security of practical quantum key distribution," *Reviews of Modern Physics* 81, 1301–1350, 2009. Review of practical QBER, intercept-resend, and post-processing.
* J. Martinez-Mateo, D. Elkouss, and V. Martin, "Demystifying the Information Reconciliation Protocol Cascade," *Quantum Information and Computation* 15, 453–477, 2015. arXiv:1407.3257. Source of the `ceil(0.73 / Q)` block size used for the original schedule.
* M. Hayashi and T. Tsurumaru, "Concise and tight security analysis of the Bennett–Brassard 1984 protocol with finite key lengths," *New Journal of Physics* 14, 093014, 2012. arXiv:1107.0589. Toeplitz hashing for privacy amplification. This simulator uses the matrix, not their finite-key bound.
* M. Tomamichel, C. C. W. Lim, N. Gisin, and R. Renner, "Tight finite-key analysis for quantum cryptography," *Nature Communications* 3, 634, 2012. The finite-key analysis this project does not implement.

## License

MIT. See [LICENSE](LICENSE).
