# Protecting the M.A.R.S. main branch

The repository currently reports branch protection disabled for `main`. The connected
GitHub integration can read protection settings but does not expose a write operation for
branch protection or repository rulesets. Do not treat this document as an applied policy.

Apply the following rules in GitHub:

1. Open **Settings → Rules → Rulesets** (or **Settings → Branches**).
2. Create an active branch ruleset named `protect-main`.
3. Target the branch name pattern `main`.
4. Require a pull request before merging.
5. Require these status checks:
   - `test`
   - `frontend-build`
   - `dependency-audit`
   - `Build third-party licence inventory` (the displayed job name)
   - `Security and secret scan`
6. Require branches to be up to date before merging.
7. Block force pushes and branch deletion.
8. Do not require an approval count if this repository has only one maintainer; GitHub
   does not allow the pull-request author to approve their own PR.

The CI workflow runs the security scan on pull requests and checks the complete Git history.
Keep the required check names synchronized with the job names in `.github/workflows/ci.yml`.

After saving, verify that the ruleset is active and that a pull request targeting `main`
shows all required checks as required.
