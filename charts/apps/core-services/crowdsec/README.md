# CrowdSec

The chart is the source of truth for CrowdSec configuration. Keep only the operational checks that apply to future changes.

- Preserve the existing decision and bouncer data. Back it up and verify the copy before changing storage or chart versions.
- Avoid overlapping writers when migrating the local API database.
- Confirm log acquisition is active and test detection and enforcement with a controlled address before relying on a change.
- Review proxy trust and middleware placement together; test that trusted client identity reaches the bouncer correctly.
- Use placeholder addresses/CIDRs in committed values; keep live addresses, allowlists, credentials, and probe results in a restricted operator runbook, not this repository.
