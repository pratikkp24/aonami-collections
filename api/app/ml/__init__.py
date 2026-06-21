"""ML risk & next-best-action (Phase 3).

Drives the PROPENSITY / strategy layer only — prioritisation, channel/time, PTP-trust — strictly
within the regulatory delinquency floors (2A) and the compliance gate (2B). It NEVER ML-classifies
the regulatory SMA/NPA bucket, NEVER authorises a contact compliance would block, and NEVER
escalates before the regulatory DPD threshold. Scores carry reason codes written to the audit log.

The rule-based `engine.assign_bucket` remains the documented fallback and the permanent
champion/challenger baseline.
"""
