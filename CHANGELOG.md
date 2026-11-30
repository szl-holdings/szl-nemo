# Changelog

## 0.5.0 (unreleased)

### Added

- Add labelled negation regression vectors to the doctrine corpus: ordinary
  negations that correctly ALLOW, plus conservative fail-closed pins for
  honest negated phrasings the regex ground truth still BLOCKs (#41).
- Extend the labelled negation regression corpus to the CLI and receipt
  surfaces: repeated CLI runs must produce identical typed decisions and a
  valid byte-deterministic receipt chain for every negation vector
  (frontier R01 follow-up, 2026-11-30).
- Add the unsigned triad interface that binds a proposal, energy evidence, and
  Lambda disposition (#27).

### Fixed

- Block overflowing numeric inputs and redact rejected metadata from triad
  decision records (#28, #29).
- Reject malformed inference-envelope containers (#30).
- Match complete numeric claim tokens, including claims split across token
  boundaries (#21).
- Check installed distributions with isolated Python and verify dependency
  consistency in the canonical release gate.

### Changed

- Declare the canonical JSON receipt profile while preserving its encoded bytes
  (#18).

Earlier releases are documented in GitHub Releases.
