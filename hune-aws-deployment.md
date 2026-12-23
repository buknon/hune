# Hune on AWS

One Lambda function, started once a day by EventBridge Scheduler. It stores everything in one S3
bucket and sends the digest by mail through SNS. CodeBuild runs the checks on each push. The reasons
are in [ADR 0008](../docs/adr/0008-run-on-aws.md).

This stack is written in Terraform. It has never been applied: `terraform validate` accepts it, and
`terraform test` checks what it would create, with mocked providers.

| File | Holds |
|---|---|
| `main.tf` | bucket, topic, function and its role, schedule, alarms, optional budget |
| `checks.tf` | GitHub connection, CodeBuild project and its webhook |
| `variables.tf`, `outputs.tf`, `versions.tf` | settings, results, providers |
| `tests/stack.tftest.hcl` | what must stay true: rights, schedule, alarms, triggers |

## Before the first deployment

1. An AWS account, ideally dedicated to Hune, with credentials in your shell.
2. [Terraform](https://developer.hashicorp.com/terraform/install) 1.9 or later, and
   [uv](https://docs.astral.sh/uv/).
3. Only if you use the model: call Claude Haiku 5.5 once in the Bedrock console of us-east-1, with
   an administrator. The first call subscribes the account to the model, which the role of the
   function is not allowed to do.

## Deploy

```bash
scripts/build-lambda.sh                    # from the root of the repository
cd infra
terraform init
terraform apply -var contact=you@example.org -var email=you@example.org
```

| Variable | Role | Default |
|---|---|---|
| `contact` | address sent to the sources, so that they can reach you | required |
| `email` | receives the digest and the alarms | required |
| `pipeline` | `pipelines/live.yaml` (rules) or `pipelines/live-bedrock.yaml` (model) | `pipelines/live.yaml` |
| `budget_usd` | monthly budget of the whole account, with a mail at 80 % | none |
| `checks_enabled` | create the CodeBuild project (see below) | `false` |
| `repository` | GitHub repository checked by CodeBuild | `buknon/hune` |

Write them once in `infra/terraform.tfvars`, which is not committed.

Then confirm the subscription that SNS sends to `email`: without it, no digest and no alarm arrive.

The state is kept in `infra/terraform.tfstate`, on your machine. Do not lose it: it is how Terraform
knows what it created. For a lasting deployment, move it to an S3 backend.

## First run

Do not wait for 08:07 UTC:

```bash
aws lambda invoke --function-name hune-starship --region us-east-1 /dev/stdout
```

The answer is the summary of the run. Read `sources` first: a source with `"status": "failed"` or
`"seen": 0` did not answer as expected, and the digest says so too.

Start with `pipelines/live.yaml`. Once the sources answer, score the model on your laptop, then apply
again with `-var pipeline=pipelines/live-bedrock.yaml`:

```bash
cd packages/hune-starship
uv run hune eval pipelines/live-bedrock.yaml evaluation/golden_unseen.yaml
```

## Checks on each push

AWS must be authorised on GitHub by a person, so this takes two steps.

1. The first `apply` creates a connection named `hune-github`, in the state "pending".
2. In the AWS console, open Developer Tools, Settings, Connections, then `hune-github`, and choose
   "Update pending connection". Install the AWS connector on the repository `buknon/hune` only.
3. Apply again with `-var checks_enabled=true`.

From then on, each push to `main` starts `scripts/check.sh` in CodeBuild
([`buildspec.yml`](../buildspec.yml)). Pull requests do not start a build: on a public repository,
they would let anyone run code in your account. The role of the build can write its log and read the
repository, nothing else.

## What you get

| Where | What |
|---|---|
| your mailbox | the digest each day, "complet" or "partiel" in the subject. A mail when a run fails or does not happen |
| `s3://BUCKET/starship/digests/` | each digest, and the view it was written from |
| `s3://BUCKET/starship/runs/` | one report per collection |
| `s3://BUCKET/starship/raw/` | every revision of every document, FAA notices included |
| the log group `/aws/lambda/hune-starship` | one line of JSON per run, kept 90 days |

`terraform output` gives the name of the bucket.

## Try the function without AWS

```bash
scripts/build-lambda.sh --local
cd infra/build/lambda
HUNE_CONTACT=you@example.org HUNE_PIPELINE=pipelines/live.yaml HUNE_DATA_DIR=/tmp/hune-data \
  python -c "import hune.aws; print(hune.aws.handler({}, None)['result'])"
```

This calls the real sources. Run `scripts/build-lambda.sh` again before deploying: the local build
does not run on Lambda.

## Remove

`terraform destroy` stops at the bucket, on purpose: it holds evidence that cannot be collected again.
To leave the bucket in place and remove the rest, run `terraform state rm aws_s3_bucket.data` first.
