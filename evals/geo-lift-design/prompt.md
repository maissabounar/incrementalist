---
tags: [incrementality-testing, design]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Bash, Write]
---

We're the marketing analytics team and we want to know if our YouTube spend is actually driving incremental sign-ups, or if those sign-ups would have happened anyway. We can't do a platform-level holdout test on YouTube. We operate in about 15 mid-size metro markets in the US and could turn YouTube spend off in some of them for a few months if that's the right approach. Our weekly sign-ups per market average around 400, with a standard deviation of about 80. What should our test look like?
