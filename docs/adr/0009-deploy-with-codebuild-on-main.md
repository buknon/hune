# ADR 0009: Deploy with CodeBuild on each push to main

Status: accepted, 2026-12-23. Applied and used on 2026-12-24: `bootstrap/` was applied by a person,
and the CodeBuild builds that followed deployed `infra/`. Revised on 2026-12-24: the checks of point 6 are run after the merge,
not before, and `iam:TagRole` and `iam:UntagRole` are the one exception to point 4 (see the
amendments at the end). Supersedes point 8 of [ADR 0008](0008-run-on-aws.md) and its
"remote Terraform state" line.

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
`^refs/heads/main$`, and the actor must be one of the GitHub ids listed at the `apply` of the bootstrap:
no pull request, no other branch, no tag, no other person.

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

**4. Roles created by the deployment are capped by a boundary.** `iam:CreateRole` and the actions
that change or delete a role are allowed only on roles that carry `hune-boundary` (except tagging, see the second amendment), and lifting a
boundary is denied everywhere. The boundary holds the kinds of right that the function and the
schedule use, with no delete and no IAM. It is wider than they are on one point: it allows
`bedrock:InvokeModel` on any foundation model and on any US inference profile of the account. The
one model is fixed by the inline policy in `infra/main.tf`, which a merge can change. So a change on
`main` cannot give a role of the stack more kinds of right than these, but it can point the function
at another model.

**5. The deployment cannot change its own rights.** Its own role, the boundary, the project and the
connection are explicitly denied, and the role is only allowed the `infra/` part of the state bucket.
A change to them is a second manual `apply` of `bootstrap/` by a person.

**6. The protection of `main` is a condition of this decision**, not an option: direct pushes
forbidden, a pull request, and the checks required (but see the amendment at the end: no check runs on
a pull request), with a review by a code owner
(`.github/CODEOWNERS`) when a second person can give it. It is set on GitHub, which no file of this
repository can enforce; `bootstrap/README.md` lists it as step 0 and says what a single maintainer can
and cannot do. The filter on GitHub ids (point 1) is a second barrier that holds if this one is lost.
It does not protect against the listed people.

## Consequences

- One path to the account. After the bootstrap, the operator needs no write right on it, and an agent
  never has one.
- A merge is a deployment. Reviewers of a pull request read a change of the account, and its rights.
- The bootstrap is a manual step, and so are the changes of the rights of the deployment. This is the
  point: the part that grants the rights is not the part that uses them.
- A right missing from the list shows up as a failed build, not as a silent success. Adding it is a
  `bootstrap/` change. The list was derived from the resources. The first deployment needed one addition (the
  tagging of roles, second amendment); no other right has been found missing since. Not observed yet: the key
  `iam:PermissionsBoundary` at run time for `UpdateAssumeRolePolicy` and `DeleteRole`, and the deletion
  of state objects by the role.
- The rights over the data bucket include its policy, its public-access block and its versioning,
  which `infra/` needs. A malicious merge could expose the bucket. The data are public summaries, and
  the objects cannot be deleted.
- The independent review of a change to `bootstrap/iam.tf` or `buildspec.yml`
  (`.kiro/skills/review-terraform-pr`) is a procedure, not a control that GitHub enforces.
- Two things cannot be bounded: `logs:DescribeLogGroups` and `cloudwatch:DescribeAlarms` read the
  account (the second names no resource at all), and the deployment may write any Lambda code and any
  inline policy within the boundary. Anyone who can merge to `main` can run code with the rights of
  the function.
- The state holds the contact and the e-mail address, in a private bucket of the account. Its old
  versions are removed after 90 days. The role of the deployment cannot delete the state, only its
  lock file.
- The checks run in the same container, with the same credentials, as the deployment. Terraform is
  verified by a checksum file from the same site, without its signature; `uv` is pinned without a
  hash; providers are fixed by the committed lock files.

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

## Amendment (2026-12-24): the checks of point 6 run after the merge

Point 6 asks for the checks to be required on `main`. The repository has no CI on pull requests: no
workflow exists under `.github/`, and the CodeBuild webhook reacts to a push to `main` only
(point 1). So GitHub has no status check to require, and "branch up to date" has nothing to compare
with. Both are not applicable. The ruleset of `main` requires a pull request, forbids bypass, force
push and deletion, and does not require a status check.

`scripts/check.sh` runs in CodeBuild, after the merge, before the plan. A failed check stops the build
before the plan, so nothing is deployed. `main` can be left red, and the review of the pull request is
the only gate before the merge. The other parts of point 6 stand: a pull request, no bypass, no force
push, and a review by a code owner when a second person can give it.

Open, not decided: a GitHub Actions workflow with read-only rights (`contents: read`) and no secret,
which runs `scripts/check.sh` on pull requests. It would be a check and not a deployer, so it does not
go against the rejection of GitHub Actions in the table above. If it is added, the status check can be
required and this amendment is replaced.

## Amendment (2026-12-24, second): tagging a role needs no boundary

Point 4 says that every action that changes a role needs the boundary. One pair does not:
`iam:TagRole` and `iam:UntagRole` are allowed with no condition ([PR #4](https://github.com/buknon/hune/pull/4)).

- Why: the key `iam:PermissionsBoundary` does not exist for these two actions in the Service
  Authorization Reference. A condition on a key that the request lacks never matches, so it refused every
  call. The first deployment failed on this: `iam:CreateRole` with `tags` calls `TagRole` on a role that
  does not exist yet.
- Scope: `role/hune-<subject>-*`, the same as `CreateRole`. The role `hune-deploy` is not reachable:
  `NeverChangeItsOwnRights` denies every `iam:*Role*` action on it, and that deny wins.
- Rule: no policy of the account may read `aws:PrincipalTag` or `aws:ResourceTag`. Tags give no right
  as long as none does. Check this again before anyone writes such a policy, and the service control
  policies of the organisation, which this repository cannot see.

The reasoning and the simulator checks are in [`bootstrap/README.md`](../../bootstrap/README.md), step 4.
