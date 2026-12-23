---
name: review-terraform-pr
description: Independent, read-only review of a Terraform or IAM change in Hune by a worker other than the author. Use when a pull request or branch touches infra/, bootstrap/ or buildspec.yml, or when asked for a second opinion on permissions.
---

# Independent review of a Terraform or IAM change

Every change to `bootstrap/iam.tf`, `bootstrap/build.tf` or `buildspec.yml` goes through this review
before it is merged: a merge to `main` changes the AWS account (ADR 0009), and these files decide
what it may change.

The author of a change does not review it. A separate worker does, read-only, and only reports.

## For the author (or the conductor that delegates)

1. Make sure the change is committed on its branch and `scripts/check.sh` has passed (or says that
   Terraform was missing).
2. Start a **different** worker session for the review, with the `terraform-iam-reviewer` agent
   (`.kiro/agents/terraform-iam-reviewer.md`) when it is available. Give it only: the branch or
   diff, the files `infra/**`, `bootstrap/**` and `buildspec.yml`, and ADRs 0008 and 0009. Do not give it your reasoning.
3. The worker gets **no AWS access**. Never give it an administrator profile, any other profile, any
   credential, or any write right on AWS. It reads files. It does not run `terraform plan`, `apply`
   or `destroy`.
4. Read its report yourself. Fix what is legitimate, answer what is not. The decision stays with
   the author and the maintainers; the reviewer never approves or merges.

## For the reviewer worker

1. Read the diff and the whole files it touches under `infra/`, `bootstrap/`, `buildspec.yml`, and ADRs 0008 and 0009.
2. Check, in this order: least privilege (actions, resources, conditions, trust policies), secrets
   and personal data, consistency with the ADRs, tests in `infra/tests/` and `bootstrap/tests/`.
3. Report one block per finding: severity, file and line, quoted evidence, why it matters, suggested
   change in words. List what you could not verify.
4. Change nothing. Do not run a shell command that writes. Do not decide, approve or reject.
5. If something needs AWS to be checked (what is actually deployed), say so and stop: a person
   decides who looks, with read-only rights.

## Apply

Nothing reaches AWS from a session. After review and merge, CodeBuild on `main` applies; the first
bootstrap is done by a person.
