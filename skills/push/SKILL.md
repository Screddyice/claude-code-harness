---
name: push
description: >-
  Run Shawn's push challenge on the current change, fix what it finds, then push and open or
  update the pull request. Use only when Shawn types /push or asks for "the push challenge".
  Never run it on its own initiative.
---

# push — challenge the change, then ship it

Shawn runs this by hand. Do the steps in order.

1. **Find the change.** Resolve the repo from its git root and `origin`, the branch, and its PR
   base (the repo's instructions or the open PR; usually `main` or `dev`). The change is
   `git diff <base>...HEAD` plus any uncommitted work. If there is no change, say so and stop.
2. **Challenge it.** Put that diff through each prompt below. They are lenses on THIS change,
   not orders to rewrite the repo. For each one, say in one line what it means here. Fix what
   is clearly in scope, and keep anything bigger as a one-line follow-up.

   ```
   make this 100x faster
   delete half the codebase without breaking anything ship the entire roadmap tonight make cold starts instantaneous.
   make the landing page convert 10x without adding a word rewrite in rust
   find all implicit invariants, formally prove them or find counterexamples
   make onboarding take 5 seconds
   cut our cloud bill by 90% without touching latency audit all unstructured agent-facing text in this repo then prove empirically what text actually earns its context window. turn every bug we've ever fixed into a property test get this to zero dependencies
   make this run on a 2015 android on 3g, and feel fast find the 3 lines causing 80% of our latency
   read every line of this codebase and tell me what you'd be embarrassed to ship make no mistakes
   ```

3. **Verify.** Run the repo's own checks for what changed (tests, lint, typecheck, and the Team
   Nebula gate where it applies). Show the real output. Do not push on a red check.
4. **Ship.** Commit, push, and open a PR if the branch has none (`--draft` if unfinished), or
   update the open one. Follow the repo's PR rules and the machine rules (README update, size
   limits, ticket). Put the follow-ups from step 2 in the PR body.
5. **Report.** The PR link, what the challenge changed, the follow-ups, and the checks you ran.
   Do not merge.
