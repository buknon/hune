---
name: pre-pr-checks
description: Checks to run before committing or opening a pull request on Hune. Use when asked to prepare a commit or PR, to check a branch, or to review that a change follows the repository rules.
---

# Before a commit or a pull request

1. `git status`: you are on a `feature/...` or `fix/...` branch, never on `main`. The tree holds
   only the files of this change.
2. `scripts/check.sh` passes (ruff, format, pyright, pytest, pip-audit, and Terraform when it is
   installed). If Terraform is missing, say in the PR that `infra/` was not checked locally.
3. Scan the diff (`git diff main...HEAD`) for: secrets, keys, account IDs, e-mail addresses,
   `/home/...` paths, `*.tfvars`, `terraform.tfstate*`, `.env`.
4. Dependency direction: no import of `hune_starship` (or any subject) from `packages/hune`.
5. A decision was taken or changed: there is an ADR for it, and `docs/glossary.md` follows.
6. Docs and code say the same thing: READMEs, ADR "Not implemented" notes, command examples.
7. `infra/` changed: read `.kiro/steering/terraform.md`, and have the change reviewed by a separate
   read-only reviewer (skill `review-terraform-pr`).
8. Commits are small, one change each, English Conventional Commits subjects.
9. Do not push or open the PR without being asked. The PR text names what changed, what was
   checked, and what was not.
