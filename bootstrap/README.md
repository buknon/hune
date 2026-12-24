# Bootstrap: what lets CodeBuild deploy Hune

`infra/` is applied by a CodeBuild project, on each push to `main`
([ADR 0009](../docs/adr/0009-deploy-with-codebuild-on-main.md)). Something has to create that project, its
role and the bucket of the state first. That is this folder. A person applies it, once, with an
administrator profile. Nobody applies `infra/` by hand, and an agent applies nothing.

| File | Holds |
|---|---|
| `state.tf` | the bucket of the state: versioned, encrypted, private, TLS only, never destroyed |
| `build.tf` | the GitHub connection, the CodeBuild project, and its webhook (push to `main` only) |
| `iam.tf` | the role of the deployment, its rights, and the permissions boundary |
| `variables.tf`, `outputs.tf`, `versions.tf` | settings, results, providers |
| `backend.tf.example` | the backend block to copy once the state bucket exists |
| `tests/bootstrap.tftest.hcl` | what must stay true: one trigger, a private bucket, the boundary required, the list of IAM actions |

Names are `hune-*`. The contact, the e-mail address, the budget and the GitHub ids are typed at the
`apply`: they are in no file of the repository. They are kept in the Terraform state, in the settings of
the CodeBuild project and, for the contact and the e-mail address, in the log of each plan, all inside
your account. The e-mail address of a committer is still in the metadata of the commits, which
this folder cannot change.

## Step 0: protect `main` first

The deployment changes the AWS account on each push to `main`, and the repository is public. Before
anything else, on GitHub (Settings, Branches, a rule for `main`):

- require a pull request before merging, with at least one approval, and dismiss stale approvals;
- no direct push to `main`, for anyone, administrators included ("Do not allow bypassing");
- do not require status checks or an up-to-date branch: the repository has no CI on pull requests, so
  there is no check to require. `scripts/check.sh` runs in CodeBuild after the merge, and a failure stops
  the build before the plan: `main` can be left red, but nothing is deployed
  ([ADR 0009](../docs/adr/0009-deploy-with-codebuild-on-main.md), amendment). A read-only GitHub Actions
  workflow that runs `scripts/check.sh` would be a check and not a deployer. It is an open option, not
  decided;
- forbid force pushes and deletion of `main`;
- restrict who can approve to people who read Terraform and IAM changes (a change in `infra/` is a
  change of the account);
- `.github/CODEOWNERS` names the owner of `bootstrap/`, `infra/`, `buildspec.yml`, `scripts/` and `.kiro/`;
  turn on "Require review from Code Owners".

Without this, a push is a deployment. Do not go further until it is set. This cannot be checked from
the repository. As a second barrier, the webhook only reacts to the GitHub ids you list in
`github_actor_ids`: a push by anyone else starts nothing, even if the rule above is lost. It does not
help against the listed people themselves.

**With one maintainer**, "one approval" cannot be met: nobody else can approve. The choice is yours, and
neither choice solves the problem:

- keep the rule, with the pull request required, **no approval required**, and no bypass for
  administrators. Direct pushes are impossible, the checks run after the merge, and each merge is a
  decision of one person, with no second reader. The review of `bootstrap/iam.tf` by an independent worker
  (`.kiro/skills/review-terraform-pr`) is then the only second look, and it is not enforced by GitHub;
- or require one approval and add a second person, who may be a trusted account you control.

A single maintainer who can merge, and whose account is stolen, can deploy code to the account.
The actor filter and the boundary limit what that code can do, not whether it runs.

## Step 1: create the connection

You need Terraform 1.11 or later and an AWS profile with administrator rights on the account (a
dedicated account is best: the budget covers the whole account). Use it in your own terminal only.

Get the numeric GitHub id of each person whose push to `main` may deploy (not the login):

```bash
gh api users/<login> --jq .id
```

Write the values in `bootstrap/terraform.tfvars`, which git ignores. Never commit it:

```hcl
contact          = "you@example.org"
email            = "you@example.org"
github_actor_ids = ["<id>"]
# budget_usd     = 5 # monthly budget of the whole account, optional
```

This repository tracks `bootstrap/backend.tf`, identical to `backend.tf.example`: it names no bucket and
no account, and it points to the state bucket that step 3 creates. On a new account, that bucket does not
exist yet, so set the file aside until step 5: `mv backend.tf backend.tf.off`.

```bash
cd bootstrap
export AWS_PROFILE=<your administrator profile>
terraform init
terraform apply -target=aws_codeconnections_connection.github
```

The project cannot be created until the connection is authorised, which is why this first `apply`
makes only the connection. Keep `terraform.tfvars` on your machine: each later `apply` needs it.

## Step 2: authorise the connection, in the console

Developer Tools, Settings, Connections, `hune-github`, "Update pending connection". Install the AWS
connector on the repository `buknon/hune` only. The status must read "Available".

## Step 3: create everything else

```bash
terraform apply
```

Read the plan before you accept it. It creates the state bucket, the boundary, the role, the log
group, the project and the webhook. If it fails with "CodeBuild is not authorized to perform
sts:AssumeRole", the new role has not reached CodeBuild yet: wait a minute and run `terraform apply`
again. It carries on where it stopped.

## Step 4: have the rights checked by the IAM simulator, before any deployment

Terraform tests read the policy; they do not evaluate it. Before the first push to `main`, a person
who can read IAM runs the policy of the role through the simulator. These calls only read and simulate:
they change nothing. They use `simulate-principal-policy` on the role created in step 3, because
`simulate-custom-policy` refuses a policy longer than 2000 characters.

```bash
BOUNDARY=$(terraform output -raw boundary)
BUCKET=$(terraform output -raw state_bucket)
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
sim() { aws iam simulate-principal-policy --policy-source-arn "arn:aws:iam::$ACCOUNT:role/hune-deploy" \
  --query 'EvaluationResults[].[EvalActionName,EvalDecision]' --output text "$@"; }

# Allowed: a role of the stack, with the boundary
sim --action-names iam:CreateRole iam:PutRolePolicy iam:UpdateAssumeRolePolicy iam:DeleteRole \
  --resource-arns "arn:aws:iam::$ACCOUNT:role/hune-starship-run" \
  --context-entries "ContextKeyName=iam:PermissionsBoundary,ContextKeyValues=$BOUNDARY,ContextKeyType=string"

# Allowed: its tags, with no boundary to give (the key does not exist for TagRole)
sim --action-names iam:TagRole iam:UntagRole --resource-arns "arn:aws:iam::$ACCOUNT:role/hune-starship-run"

# Refused (implicitDeny): the same, without the boundary
sim --action-names iam:CreateRole iam:PutRolePolicy iam:UpdateAssumeRolePolicy iam:DeleteRole \
  --resource-arns "arn:aws:iam::$ACCOUNT:role/hune-starship-run"

# Refused: its own role, the boundary, any other role, the lifting of a boundary
sim --action-names iam:PutRolePolicy iam:DeleteRole iam:TagRole --resource-arns "arn:aws:iam::$ACCOUNT:role/hune-deploy" \
  --context-entries "ContextKeyName=iam:PermissionsBoundary,ContextKeyValues=$BOUNDARY,ContextKeyType=string"
sim --action-names iam:PutRolePermissionsBoundary iam:DeleteRolePermissionsBoundary \
  --resource-arns "arn:aws:iam::$ACCOUNT:role/hune-starship-run"

# Refused: the state of the bootstrap, and the deletion of the state of infra/
sim --action-names s3:GetObject s3:PutObject s3:DeleteObject --resource-arns "arn:aws:s3:::$BUCKET/bootstrap/terraform.tfstate"
sim --action-names s3:DeleteObject --resource-arns "arn:aws:s3:::$BUCKET/infra/terraform.tfstate"

# Allowed: the state and the lock file of infra/; refused: a role passed to another service
sim --action-names s3:GetObject s3:PutObject --resource-arns "arn:aws:s3:::$BUCKET/infra/terraform.tfstate"
sim --action-names s3:DeleteObject --resource-arns "arn:aws:s3:::$BUCKET/infra/terraform.tfstate.tflock"
sim --action-names iam:PassRole --resource-arns "arn:aws:iam::$ACCOUNT:role/hune-starship-run" \
  --context-entries "ContextKeyName=iam:PassedToService,ContextKeyValues=ec2.amazonaws.com,ContextKeyType=string"
```

Read each decision: `allowed` where the comment says allowed, `implicitDeny` or `explicitDeny`
where it says refused. What the simulator cannot say:
whether IAM fills `iam:PermissionsBoundary` at run time for `UpdateAssumeRolePolicy` and `DeleteRole`
(it uses the value you give it). If a build fails with `AccessDenied` on one of these actions, remove
its boundary condition in `iam.tf`, apply this folder again, and note it in the ADR.

`TagRole` and `UntagRole` carry no boundary condition, on purpose. `iam:PermissionsBoundary` is not a
request key of `TagRole`, so a condition on it refuses every call, and `CreateRole` with `tags` needs
`TagRole` on a role that does not exist yet. The first deployment failed on this. The rule is the scope
of `CreateRole` and nothing more: `role/hune-<subject>-*`, so not `hune-deploy`, not the boundary, not
a role of another name; the denial on `iam:*Role*` still covers `hune-deploy`. Tags give no right in
this account as long as no policy reads `aws:PrincipalTag` or `aws:ResourceTag`: check this again
before writing one.

## Step 5: move the state of the bootstrap to its bucket

The state is on your disk. It holds the contact and the e-mail address, so it must not stay there.

```bash
cp backend.tf.example backend.tf     # or `mv backend.tf.off backend.tf`; set `region` to the region of this folder (default us-east-1)
terraform init -migrate-state -backend-config="bucket=$(terraform output -raw state_bucket)"
```

Answer "yes" to the copy. Check that `terraform plan` shows no change, then delete the local
`terraform.tfstate` and `terraform.tfstate.backup`. `backend.tf` holds no account value. It is already committed
here; commit it in a pull request if you changed `region` or started from a new copy. (The header of
`backend.tf` and `backend.tf.example` calls this step "step 4": it is this step, 5.) The state of `infra/` will sit in the same bucket, under `infra/`, and CodeBuild may
only touch that part.

## Step 6: the first deployment

Merge a pull request into `main`. The push starts the build `hune-deploy`: checks, then plan, then
apply. Read its log (CloudWatch, `/aws/codebuild/hune-deploy`). The first builds may fail on a missing
right (see "Limits" below): add the right here, apply this folder again, and re-run the build from the
console.

Then follow [`infra/README.md`](../infra/README.md): confirm the SNS subscription, call the model once
in the Bedrock console, and invoke the function.

## Step 7: take the write rights away

From now on the account changes only by a merge to `main`. Remove the administrator profile from your
daily shell, and keep it for a change of this folder, which is rare and always by hand: a change to the
rights of the deployment, to its boundary, or to the connection. Nobody else needs a write right.

## What the role of the deployment may do

Everything is limited to the account, and to names that start with `hune-<subject>-` (`hune-starship-`
by default). Regional rights carry `aws:RequestedRegion` = the region (`us-east-1`).

| Service | Actions | Resource |
|---|---|---|
| S3, data bucket | `CreateBucket`, `ListBucket`, `GetBucketLocation`, `GetBucketAcl`, `GetBucketCORS`, `GetBucketWebsite`, `GetBucketVersioning`, `GetAccelerateConfiguration`, `GetBucketRequestPayment`, `GetBucketLogging`, `GetLifecycleConfiguration`, `GetReplicationConfiguration`, `GetEncryptionConfiguration`, `GetBucketObjectLockConfiguration`, `GetBucketTagging`, `GetBucketPolicy`, `GetBucketPublicAccessBlock`, `PutBucketVersioning`, `PutBucketPublicAccessBlock`, `PutBucketPolicy`, `DeleteBucketPolicy`, `PutBucketTagging` | `arn:aws:s3:::hune-<subject>-*`. No `DeleteBucket`, no object right |
| S3, state | `ListBucket` (prefix `infra/*`); `GetObject`, `PutObject` on `infra/*`; `DeleteObject` on `infra/*.tflock` (the lock file) only | the state bucket |
| SNS | `CreateTopic`, `DeleteTopic`, `Get/SetTopicAttributes`, `Subscribe`, `Unsubscribe`, `Get/SetSubscriptionAttributes`, `ListTagsForResource`, `Tag/UntagResource` | `hune-<subject>*` topics |
| Lambda | `CreateFunction`, `DeleteFunction`, `GetFunction`, `GetFunctionConfiguration`, `GetFunctionCodeSigningConfig`, `GetFunctionRecursionConfig`, `GetRuntimeManagementConfig`, `UpdateFunctionCode`, `UpdateFunctionConfiguration`, `ListVersionsByFunction`, `GetPolicy`, `Put/Update/Get/DeleteFunctionEventInvokeConfig`, `ListTags`, `Tag/UntagResource` | `hune-<subject>*` functions |
| SQS | `CreateQueue`, `DeleteQueue`, `GetQueueUrl`, `Get/SetQueueAttributes`, `ListQueueTags`, `TagQueue`, `UntagQueue` | `hune-<subject>*` queues |
| EventBridge Scheduler | `CreateSchedule`, `UpdateSchedule`, `DeleteSchedule`, `GetSchedule` | `schedule/default/hune-<subject>*` |
| CloudWatch Logs | `CreateLogGroup`, `DeleteLogGroup`, `Put/DeleteRetentionPolicy`, `ListTagsForResource`, `ListTagsLogGroup`, `Tag/UntagResource` | `/aws/lambda/hune-<subject>*` |
| CloudWatch Logs | `DescribeLogGroups` | every log group of the account in the region (see "Limits") |
| CloudWatch Logs | `CreateLogStream`, `PutLogEvents` | its own group, `/aws/codebuild/hune-deploy` |
| CloudWatch alarms | `PutMetricAlarm`, `DeleteAlarms`, `ListTagsForResource`, `Tag/UntagResource` | `alarm:hune-<subject>*` |
| CloudWatch alarms | `DescribeAlarms` | `*` (see "Limits") |
| Budgets | `ViewBudget`, `ModifyBudget`, `ListTagsForResource`, `Tag/UntagResource` | `budget/hune-<subject>*` |
| IAM | `CreateRole`, `PutRolePolicy`, `DeleteRolePolicy`, `UpdateAssumeRolePolicy`, `DeleteRole`, only if the role carries `hune-boundary` | `role/hune-<subject>-*` |
| IAM | `TagRole`, `UntagRole`, with no condition (see below) | `role/hune-<subject>-*` |
| IAM | `GetRole`, `GetRolePolicy`, `ListRolePolicies`, `ListAttachedRolePolicies`, `ListInstanceProfilesForRole`, `ListRoleTags` | `role/hune-<subject>-*` |
| IAM | `PassRole`, only to `lambda.amazonaws.com` and `scheduler.amazonaws.com` | `role/hune-<subject>-*` |
| CodeConnections | `GetConnection`, `GetConnectionToken`, `UseConnection` | the `hune-github` connection |

Denied whatever is allowed above:

| What | Where |
|---|---|
| Every action on IAM roles and policies, on CodeBuild, and `Update*` and `Delete*` on the connection | the role `hune-deploy`, the policy `hune-boundary`, the project `hune-deploy`, the connection `hune-github` |
| `PutRolePermissionsBoundary`, `DeleteRolePermissionsBoundary` | every role |
| every S3 action outside the listing and the objects of `infra/` | the state bucket, including `bootstrap/*` |

The boundary `hune-boundary` caps the roles of the stack: log writing on `/aws/lambda/hune-*`,
`s3:GetObject` and `s3:PutObject` on `hune-<subject>-*` buckets, `s3:ListBucket`, `sns:Publish` on
`hune-<subject>*`, `bedrock:InvokeModel` on the US inference profiles of the account (`us.*`) and on foundation models,
`lambda:InvokeFunction`, and `sqs:SendMessage`. No delete, no IAM, no wildcard action.

## Limits

What could not be bounded, and why:

- **`cloudwatch:DescribeAlarms` is on `*`.** Its API takes no resource: the Service Authorization
  Reference lists none. It only reads, and the region condition applies.
- **`logs:DescribeLogGroups` covers every log group of the account in the region.** The provider lists
  the groups to find its own, and the API cannot filter by ARN. It only reads.
- **IAM and Budgets are global services**: the region condition does not apply to them. They are
  limited by name.
- **The deployment can open the data bucket.** It may write the policy, the public-access block and
  the versioning of `hune-<subject>-*` buckets, because `infra/` needs them. A malicious merge could
  make the bucket public or stop versioning. The data are public summaries, and the objects cannot be
  deleted. Removing these rights would stop `infra/` from managing its own bucket; they were kept.
- **A role created under the boundary can still be given a permissive trust policy.** The boundary caps
  what a role can do, not who can assume it. A reviewer of `infra/` must read each `assume_role_policy`.
- **Anyone who can merge to `main` can deploy any code to the function**, within the boundary: the
  function can read and write the data bucket, publish to `hune-*` topics and call any Bedrock model
  of the account. The model restriction is in `infra/main.tf`, which a merge can change. Step 0 is the
  control.
- **The list of actions comes from the resources and from the documentation of the provider.** The first
  deployment, on 2026-12-24, needed one addition: `iam:TagRole` and `iam:UntagRole` (see below). A right
  that the provider needs and that is missing makes a build fail with an `AccessDenied`; a right that is
  too wide is unlikely but unchecked.
- **The build runs its checks with the credentials of the deployment.** `uv sync`, `pytest` and the
  providers run in the container that can reach the role. The Terraform binary is checked against
  a SHA256 file read from the same site, without the GPG signature of that file; `uv` is pinned to a
  version, without a hash; the providers are pinned by `.terraform.lock.hcl` for three platforms. The
  signature of the checksum file was not verified.
- **The workspace listing of the S3 backend** (`env:/`) is outside `infra/*` and refused to the role.
  The builds of 2026-12-24 completed their plan and apply with it, so Terraform carries on with the
  default workspace.
- **The role cannot delete the state of `infra/`**, only its lock file: the S3 backend is expected to
  delete nothing else. No build has deleted a state object yet. If one needs to, the fix is in `iam.tf`.
- **Not observed yet at run time**: whether IAM fills `iam:PermissionsBoundary` for
  `UpdateAssumeRolePolicy` and `DeleteRole`. The builds created and updated roles, and have changed no
  trust policy and deleted no role.
- **Recreating the data bucket is refused** (no `DeleteBucket`, and `prevent_destroy`): a change that
  replaces it fails, on purpose.

## Changing this folder later

Same procedure: administrator profile, your own terminal, `terraform.tfvars` with the same values as
before, `terraform plan` read in full, then `apply`. Never tear this folder down: the state bucket and
the data bucket are protected, and removing the role would leave the stack without a way to change.

The bucket has a random suffix, and `terraform init` needs its name, which is in the state it holds. Find
it in the S3 console (it starts with `hune-tfstate-`), or in the environment of the CodeBuild project
`hune-deploy` (`TF_STATE_BUCKET`), or with `aws s3 ls`:

```bash
terraform init -backend-config="bucket=<the bucket>"
```

## After an interrupted build

The S3 backend locks the state with a file, `infra/terraform.tfstate.tflock`. A build that is stopped
(the timeout is 30 minutes, or someone stops it) can leave it behind, and the next build fails with
"Error acquiring the state lock", which prints a lock ID. First make sure no build is running. Then,
from a person's terminal with a write right on the bucket:

```bash
terraform -chdir=infra init -backend-config="bucket=<the bucket>" \
  -backend-config="key=infra/terraform.tfstate" -backend-config="region=us-east-1"
terraform -chdir=infra force-unlock <lock ID>
```

or delete `infra/terraform.tfstate.tflock` in the S3 console. Then re-run the build from the console.
A build that failed during `apply` leaves a partial deployment: the next build plans from the state
and finishes it.
