# ADR 0009: Deploy with CodeBuild on each push to main

Status: accepted, 2026-12-23. Never deployed: the bootstrap and the stack are validated and tested
with mocked providers, no more. Supersedes point 8 of [ADR 0008](0008-run-on-aws.md) and its "remote
Terraform state" line.

## Context

ADR 0008 had CodeBuild run the checks, and a person apply the stack from a laptop with a local state.
The owner wants one way to change the AWS account: merge to `main`, and the account follows. Nobody
applies by hand, and no agent holds a credential that can write to AWS.

The repository is public. Whoever can push to `main` can then change the account, so the rights of
the deployment, and the protection of `main`, are the whole security of the project.

## Decision

**1. A CodeBuild project applies `infra/` on each push to `main`, and on nothing else.** It runs
`scripts/check.sh`, builds the function, runs `terraform plan -out`, then applies that plan
([`buildspec.yml`](../../buildspec.yml)). A failed check stops the build before any change. The plan
stays in the build log. The webhook has one group of filters, the event `PUSH` and the branch
`^refs/heads/main$`: no pull request, no other branch, no tag.

**2. A small second Terraform folder, `bootstrap/`, holds what the deployment cannot create for
itself.** It is applied once, by a person with an administrator profile, with a local state that is
then moved to its own bucket. It creates:

- the S3 bucket of the state of both folders (versioned, encrypted, private, TLS only,
  `prevent_destroy`, native locking with `use_lockfile`, no DynamoDB table);
- the GitHub connection, authorised by a person in the console;
- the CodeBuild project, its role, its log group (90 days) and its webhook;
- a permissions boundary policy, `hune-boundary`.

The contact, the e-mail address and the budget are typed at that `apply`, kept in its state, and
handed to the project as `TF_VAR_*` variables. They are never committed.

**3. The role of the deployment has the rights of `infra/` and no more.** Each action is named, each
resource is limited to `hune-<subject>-*`, regional rights carry a region condition, and nothing can
delete the data bucket or its objects. The full table is in
[`bootstrap/README.md`](../../bootstrap/README.md).

**4. Roles created by the deployment are capped by a boundary.** `iam:CreateRole` and
`iam:PutRolePolicy` are allowed only on roles that carry `hune-boundary`, and lifting a boundary is
denied everywhere. The boundary holds what the function and the schedule need and nothing else, so a
change on `main` cannot give a role of the stack more than that.

**5. The deployment cannot change its own rights.** Its own role, the boundary, the project and the
connection are explicitly denied, and the role is only allowed the `infra/` part of the state bucket.
A change to them is a second manual `apply` of `bootstrap/` by a person.

**6. The protection of `main` is a condition of this decision**, not an option: direct pushes
forbidden, a pull request with at least one review, and the checks required. It is set on GitHub, which
no file of this repository can enforce; `bootstrap/README.md` lists it as step 0.

## Consequences

- One path to the account. After the bootstrap, the operator needs no write right on it, and an agent
  never has one.
- A merge is a deployment. Reviewers of a pull request read a change of the account, and its rights.
- The bootstrap is a manual step, and so are the changes of the rights of the deployment. This is the
  point: the part that grants the rights is not the part that uses them.
- A right missing from the list shows up as a failed build, not as a silent success. Adding it is a
  `bootstrap/` change. The list was derived from the resources, not run against AWS, so the first
  builds may need a few additions.
- Two things cannot be bounded: `logs:DescribeLogGroups` and `cloudwatch:DescribeAlarms` read the
  account (the second names no resource at all), and the deployment may write any Lambda code and any
  inline policy within the boundary. Anyone who can merge to `main` can run code with the rights of
  the function.
- The state holds the contact and the e-mail address, in a private bucket of the account.

## Alternatives considered

| Option | Why not |
|---|---|
| Apply from a laptop (ADR 0008) | Needs a write credential on a machine, depends on one person, leaves no record of what was applied |
| CodePipeline with a manual approval before the apply | The pull request is already the review and the approval. A second approval in the console adds a service, a cost and a step nobody reads, and does not change who can reach the account: whoever can approve there is an administrator already. Rejected for this size; it comes back with several maintainers |
| GitHub Actions with an OIDC role | Not AWS only (ADR 0008), and the workflow file runs from the pull request branch unless carefully set |
| Build on pull requests, apply on merge | A build on a pull request of a public repository runs anyone's code in the account |
| One folder, with the CodeBuild project inside `infra/` | The deployment would hold the right to rewrite itself and its own boundary |
| An administrator role for CodeBuild | Simple, and it makes every merge a root-level change |
| A DynamoDB table for the lock | `use_lockfile` locks in S3 itself, with one resource less |
| A KMS key for the state | No secret in it. S3 encryption is enough |
