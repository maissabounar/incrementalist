---
tags: [incrementality-testing, review]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Bash]
---

A vendor ran a geo incrementality test for us comparing Columbus (test, campaign turned on) vs. Louisville (control) over 10 weeks, treatment starting 2026-02-16, and told us "we saw a statistically significant 6% lift, you should scale this up." Here's their raw data (unit, date, group, metric = weekly conversions): vendor_readout_data.csv. Can you check whether this result actually holds up?

Input files: vendor_readout_data.csv
