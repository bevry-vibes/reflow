# AGENTS.md

This project conforms to Bevry's skills.
Reference their remote URLs only — do not pull their contents into this file.
When a referenced skill applies with this project's tweaks, the local `<name>.md` file at this repo root references the remote URL and lists the tweaks underneath;
this process is documented in the upstream repo's [local tweaks pattern](https://github.com/bevry-vibes/skills#local-tweaks-pattern).

- https://github.com/bevry-vibes/skills/blob/main/policy.md — **applies.** Bevry's AI policy, mandating which AIs are permitted
- https://github.com/bevry-vibes/skills/blob/main/secrets.md — **applies.** Secrets come only from their documented locations; never probe for them, print them, or commit them
- https://github.com/bevry-vibes/skills/blob/main/commits.md — **applies.** Commit hygiene and the release flow
- https://github.com/bevry-vibes/skills/blob/main/conventions.md — **applies.** The bevry/base config files, the wrapping rule this tooling enforces, and splat naming
- https://github.com/bevry-vibes/skills/blob/main/plans.md — **applies.** Cross-harness plan recording in `.plans/`
- https://github.com/bevry-vibes/skills/blob/main/minimax.md — **applies** when the running agent is a MiniMax M3 model (its rules gate themselves on model and harness)
