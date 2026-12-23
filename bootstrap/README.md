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
| `tests/bootstrap.tftest.hcl` | what must stay true: one trigger, a private bucket, the boundary required |

Names are `hune-*`. Nothing personal is committed: the contact, the e-mail address and the budget are
typed at the `apply`.

## Step 0: protect `main` first

The deployment changes the AWS account on each push to `main`, and the repository is public. Before
anything else, on GitHub (Settings, Branches, a rule for `main`):

- require a pull request before merging, with at least one approval, and dismiss stale approvals;
- no direct push to `main`, for anyone, administrators included ("Do not allow bypassing");
- require the status checks of the repository, and a branch that is up to date;
- forbid force pushes and deletion of `main`;
- restrict who can approve to people who read Terraform and IAM changes (a change in `infra/` is a
  change of the account).

Without this, a push is a deployment. Do not go further until it is set. This cannot be checked from
the repository.

## Step 1: create the connection

You need Terraform 1.11 or later and an AWS profile with administrator rights on the account (a
dedicated account is best: the budget covers the whole account). Use it in your own terminal only.

```bash
cd bootstrap
export AWS_PROFILE=<your administrator profile>
terraform init
terraform apply -target=aws_codeconnections_connection.github \
  -var contact=you@example.org -var email=you@example.org
```

Add `-var budget_usd=5` for a monthly budget. The project cannot be created until the connection is
authorised, which is why this first `apply` makes only the connection.

## Step 2: authorise the connection, in the console

Developer Tools, Settings, Connections, `hune-github`, "Update pending connection". Install the AWS
connector on the repository `buknon/hune` only. The status must read "Available".

## Step 3: create everything else

```bash
terraform apply -var contact=you@example.org -var email=you@example.org   # same values as step 1
```

Read the plan before you accept it. It creates the state bucket, the boundary, the role, the log
group, the project and the webhook. Write the variables you used somewhere safe, not in the
repository: a later `apply` needs them again (`*.tfvars` is ignored by git).

## Step 4: move the state of the bootstrap to its bucket

The state is on your disk. It holds the contact and the e-mail address, so it must not stay there.

```bash
cp backend.tf.example backend.tf
terraform init -migrate-state -backend-config="bucket=$(terraform output -raw state_bucket)"
```

Answer "yes" to the copy. Check that `terraform plan` shows no change, then delete the local
`terraform.tfstate` and `terraform.tfstate.backup`. Commit `backend.tf` in a pull request: it holds no
account value. The state of `infra/` will sit in the same bucket, under `infra/`, and CodeBuild may
only touch that part.

## Step 5: the first deployment

Merge a pull request into `main`. The push starts the build `hune-deploy`: checks, then plan, then
apply. Read its log (CloudWatch, `/aws/codebuild/hune-deploy`). The first builds may fail on a missing
right (see "Limits" below): add the right here, apply this folder again, and re-run the build from the
console.

Then follow [`infra/README.md`](../infra/README.md): confirm the SNS subscription, call the model once
in the Bedrock console, and invoke the function.

## Step 6: take the write rights away

From now on the account changes only by a merge to `main`. Remove the administrator profile from your
daily shell, and keep it for a change of this folder, which is rare and always by hand: a change to the
rights of the deployment, to its boundary, or to the connection. Nobody else needs a write right.

## What the role of the deployment may do

Everything is limited to the account, and to names that start with `hune-<subject>-` (`hune-starship-`
by default). Regional rights carry `aws:RequestedRegion` = the region (`us-east-1`).

| Service | Actions | Resource |
|---|---|---|
| S3, data bucket | `CreateBucket`, `ListBucket`, `GetBucketLocation`, `GetBucketAcl`, `GetBucketCORS`, `GetBucketWebsite`, `GetBucketVersioning`, `GetAccelerateConfiguration`, `GetBucketRequestPayment`, `GetBucketLogging`, `GetLifecycleConfiguration`, `GetReplicationConfiguration`, `GetEncryptionConfiguration`, `GetBucketObjectLockConfiguration`, `GetBucketTagging`, `GetBucketPolicy`, `GetBucketPublicAccessBlock`, `PutBucketVersioning`, `PutBucketPublicAccessBlock`, `PutBucketPolicy`, `DeleteBucketPolicy`, `PutBucketTagging` | `arn:aws:s3:::hune-<subject>-*`. No `DeleteBucket`, no object right |
| S3, state | `ListBucket` (prefix `infra/*`); `GetObject`, `PutObject`, `DeleteObject` (the lock file) | the state bucket, `infra/*` only |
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
| IAM | `CreateRole`, `PutRolePolicy`, `DeleteRolePolicy`, only if the role carries `hune-boundary` | `role/hune-<subject>-*` |
| IAM | `GetRole`, `DeleteRole`, `UpdateAssumeRolePolicy`, `GetRolePolicy`, `ListRolePolicies`, `ListAttachedRolePolicies`, `ListInstanceProfilesForRole`, `TagRole`, `UntagRole`, `ListRoleTags` | `role/hune-<subject>-*` |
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
`hune-<subject>*`, `bedrock:InvokeModel` on inference profiles of the account and on foundation models,
`lambda:InvokeFunction`, and `sqs:SendMessage`. No delete, no IAM, no wildcard action.

## Limits

What could not be bounded, and why:

- **`cloudwatch:DescribeAlarms` is on `*`.** Its API takes no resource: the Service Authorization
  Reference lists none. It only reads, and the region condition applies.
- **`logs:DescribeLogGroups` covers every log group of the account in the region.** The provider lists
  the groups to find its own, and the API cannot filter by ARN. It only reads.
- **IAM and Budgets are global services**: the region condition does not apply to them. They are
  limited by name.
- **A role created under the boundary can still be given a permissive trust policy.** The boundary caps
  what a role can do, not who can assume it. A reviewer of `infra/` must read each `assume_role_policy`.
- **Anyone who can merge to `main` can deploy any code to the function**, within the boundary: the
  function can read and write the data bucket, publish to `hune-*` topics and call any Bedrock model
  of the account. The model restriction is in `infra/main.tf`, which a merge can change. Step 0 is the
  control.
- **The list of actions comes from the resources and from the documentation of the provider, not from a
  run.** Nothing was applied. A right that the provider needs and that is missing makes a build fail
  with an `AccessDenied`; a right that is too wide is unlikely but unchecked. Review it against the
  first builds.
- **Recreating the data bucket is refused** (no `DeleteBucket`, and `prevent_destroy`): a change that
  replaces it fails, on purpose.

## Changing this folder later

Same procedure: administrator profile, your own terminal, `terraform plan` read in full, then `apply`
with the same `-var` values as before. Never run `destroy`: the state bucket and the data bucket are
protected, and removing the role would leave the stack without a way to change.
