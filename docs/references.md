# References

Primary references to review against the exact installed hardware revision:

- [Eastron SDM230 Modbus protocol](https://eastroneurope.com/images/uploads/products/protocol/Correct_SDM230_Protocol.pdf)
- [Waveshare USB TO RS485/422 documentation](https://www.waveshare.com/wiki/USB_TO_RS485/422)
- [eastron-modbus-wiretap](https://github.com/LubosD/eastron-modbus-wiretap) — historical wiretap reference for Deye and SDM630; not evidence of SDM230 compatibility. Audit before reuse.
- [MBMD](https://github.com/volkszaehler/mbmd) — active acquisition tool, not the planned passive collector.
- [Home Assistant Solarman integration](https://github.com/StephanJoubert/home_assistant_solarman) — historical local telemetry reference; upstream repository archived on 20 October 2026. The installed integration revision remains unverified.

Repository landing pages were checked on 14 December 2026. The three software references were reachable; the wiretap scope and archived Solarman status were confirmed. The manufacturer documents could not be verified in the earlier review. Exact upstream revisions used in the original experiments and applicable hardware revisions remain unverified. These references are background, not independent experimental evidence.

## Evidence custody

The 14 December 2026 custody inventory (038E.6c) recorded 48 explicit filename/hash references: seven scripts and five priority reports matched their recorded SHA-256 values; 36 reports were not located in the inspected roots. Two search errors limit completeness. Missing files are not proof of loss.

Use the following review levels for individual claims: A, original report with matching hash and reviewed supporting content; B, versioned technical record; C, documented decision or contract; D, unresolved or unqualified claim. Integrity alone does not establish semantic correctness. The paired-window energy metrics and selected field-history counts were contrasted with the recovered reports; other claims require their own review.

Keep original reports and experiment scripts in private persistent storage outside Git, with checksums and revision metadata. Publication requires separate privacy and semantic review. Do not publish raw household traces, credentials or recovery material merely because an artifact matches its hash.
