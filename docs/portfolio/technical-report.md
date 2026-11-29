# ExperimentLens Technical Report

**Status:** Repository-based portfolio report  
**Scope:** implementation, validation, simulation, and documented limitations

## 1. Abstract

ExperimentLens is a local-first repository for analyzing two-arm binary
experiments and producing auditable analysis reports. Its authoritative
implementation is a typed Python core plus a FastAPI boundary. It implements
two-proportion testing, Fisher exact testing for sparse tables, Wilson and
Newcombe intervals, sample-ratio mismatch checks, data-quality and reliability
gates, power planning, explanations, and in-memory JSON/HTML reports. A legacy
JavaScript calculator remains available for offline educational use but is not
the authoritative interpretation surface.

## 2. Problem statement

The project addresses the risk that a significant-looking proportion comparison
is interpreted without enough evidence about assignment integrity, exclusions,
missingness, statistical method assumptions, multiple testing, stopping,
practical magnitude, or data quality. It presents these concerns through
structured outcomes and reason codes instead of silently discarding or
overwriting them.

## 3. Motivation

The repository separates descriptive estimates, statistical evidence, practical
significance, and experiment reliability. This distinction is intended to reduce
false confidence and make API/report behavior testable. No external user-study
or field-adoption evidence is claimed.

## 4. Related tools and prior work

Commercial and open-source experiment platforms commonly implement proportion
tests, confidence intervals, sample-size planning, dashboards, and reporting,
but a direct feature benchmark is not available from repository evidence.
Accordingly, this report makes no "first," "unique," or superiority claim.
Established references for Wilson intervals, difference intervals, exact
contingency testing, p-values, and web standards are listed in
[references.md](references.md).

## 5. Statistical methodology

The normative contract is
[docs/statistical-specification.md](../statistical-specification.md). It supports
binary outcomes with one result per randomization unit, a half-open experiment
window, two mutually exclusive arms, two-sided tests, Wilson intervals, Newcombe
intervals, and absolute minimum detectable effects.

The implementation uses Fisher's exact test for sparse 2x2 tables and the
two-proportion z-test otherwise. Individual proportions use Wilson intervals.
The difference uses Newcombe intervals. Relative lift is descriptive and cannot
be used alone for a confirmatory relative-MDE claim.

The default significance level is 0.05 and the default target power is 80%.
The implementation requires pre-registration fields for confirmatory decisions.
It reports p-values as incompatibility with the tested no-difference model,
not as probabilities that hypotheses are true.

## 6. System architecture

See [architecture.mmd](architecture.mmd). The architecture consists of:

- a legacy static browser frontend;
- FastAPI routes and ASGI middleware;
- strict Pydantic request models;
- typed statistical and data-ingestion modules;
- validation/SRM/reliability gates;
- stable API envelopes and in-memory JSON/HTML reports.

Operational routes include `/health`, `/ready`, `/version`, `/metrics`,
`/api/v1/analyses`, `/api/v1/reports/json`, and `/api/v1/reports/html`. API
request and report payloads remain in memory.

## 7. Data validation design

CSV ingestion requires canonical or mapped `user_id`, `group`, `converted`,
and timezone-aware `timestamp` columns. Unknown columns are reported but
preserved; duplicate users and cross-group users block confirmatory eligibility.
The half-open interval `[experiment_start, experiment_end)` governs inclusion.
Only literal `0`/`1` conversion values are accepted.

The API rejects extra fields, invalid types, domain violations, and malformed
JSON with HTTP 422. Oversized JSON bodies return HTTP 413 with
`request_too_large`. The middleware checks `Content-Length` early and also
consumes and counts the ASGI receive stream, covering chunked or headerless
bodies.

CSV limits apply consistently to text strings, paths, and seekable or
non-seekable streams, measured as UTF-8 bytes and enforced while reading.

## 8. Simulation methodology

The repository contains reproducible Monte Carlo tests in
`backend/tests/test_simulation_validation.py`. The notebook uses fixed NumPy
`default_rng` seeds and 2,000-replication null and 10-percentage-point effect
scenarios, plus 500 sparse replicates. The null scenario draws binomial outcomes
with 200 observations per arm and uses p < 0.05 false-positive and Wilson
coverage checks. The power scenario adds SRM detection checks. Sparse replicates
select Fisher exact testing.

Simulation is not an external benchmark and does not estimate real-world
adoption, causality, or a universal power guarantee.

## 9. Simulation results

The repository test suite fixes the scenario acceptance thresholds:

- null false-positive rate: 2%-8%;
- Wilson control interval coverage: 90%-99%;
- SRM false detections: zero;
- 200-vs-300 allocation power scenario: 45%-75%; SRM detection at least 95%;
- sparse 500-replicate method: Fisher exact for every replicate.

The Phase 14 notebook reproduces these calculations under the documented seed.
It reports counts and rates rather than representing the thresholds as a
guarantee for unseen applications.

The executed notebook produced: null false-positive rate `0.056`, Wilson
control coverage `0.957`, zero SRM false detections, known-effect statistical
detection `0.6355`, SRM detection `1.0`, and Fisher exact routing for all 500
sparse replicates. These values pass the repository's recorded acceptance
thresholds.

## 10. Case study

The only included example case is the synthetic
[valid_experiment.csv](../../data/examples/valid_experiment.csv). It has two
synthetic control and two synthetic treatment units. It demonstrates ingestion
and API/demo behavior only. It must not be interpreted as a real customer,
causal, or business-impact result.

## 11. Limitations

- Version 1 supports only binary two-arm experiments.
- Continuous metrics, Bayesian analysis, bandits, and sequential methods are
  deferred.
- CSV ingestion is currently in memory and has no HTTP upload route.
- Statistical validity depends on randomization, independent observations,
  treatment fidelity, pre-registration, and suitable sample quality.
- P-values do not measure effect importance or hypothesis truth.
- Confidence intervals describe estimation uncertainty under assumptions.
- Simulation outcomes are software checks, not real-world evidence.
- The static frontend is not authoritative for product interpretations.
- No live deployment or public test environment is available in this repository.

## 12. Ethical considerations

ExperimentLens should not receive secret identifiers or confidential datasets.
The API and CSV implementation retain payloads/data in memory and do not add
database persistence. Operators must configure trusted hosts, CORS, HTTPS
termination, retention, and access controls at their deployment boundary.

Users should avoid overstating significance, selectively stopping, repeated
testing, hidden metric changes, or treating review-recommended and blocked
results as successful outcomes. False confidence can lead to harmful product
or policy decisions. Multiple testing, optional stopping, missingness,
contamination, and subgroup misuse are therefore surfaced as audit findings.

## 13. Future work

Possible future work includes continuous metrics, sequential analysis,
native PDF, authenticated deployment, a real CSV upload contract, and
independent external validation. These are not claimed as implemented. Any
feature should preserve pre-registration, audit, compatibility, and
privacy boundaries.

## 14. References

See [references.md](references.md). Implementation locations and test evidence
are also linked from the repository source and the
[reviewer landing page](README.md).
