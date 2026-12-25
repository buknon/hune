# Hune on AWS

One Lambda function, started once a day by EventBridge Scheduler. It stores everything in one S3
bucket and sends the digest by mail through SNS. CodeBuild checks and deploys it on each push to
`main`. The reasons are in [ADR 0008](../docs/adr/0008-run-on-aws.md) and
[ADR 0009](../docs/adr/0009-deploy-with-codebuild-on-main.md).

This stack is written in Terraform. It was first applied on 2026-12-24, by CodeBuild: the first two
builds failed (the checks saw the `TF_VAR_*` of the build, then `iam:TagRole` was refused), and the
builds after the two fixes succeeded. `terraform test` checks what it creates, with mocked providers.
**Nobody applies it by hand.**
The state bucket, the CodeBuild project and its rights are created once by
[`bootstrap/`](../bootstrap/README.md).

| File | Holds |
|---|---|
| `main.tf` | bucket, topic, function and its role, schedule, alarms, optional budget |
| `variables.tf`, `outputs.tf`, `versions.tf` | settings, results, providers, S3 backend |
| `tests/stack.tftest.hcl` | what must stay true: rights, schedule, alarms, boundary |

## Before the first deployment

1. An AWS account, ideally dedicated to Hune.
2. The steps of [`bootstrap/README.md`](../bootstrap/README.md), in order: protection of `main`, the
   state bucket, the GitHub connection, the CodeBuild project. They are done once, by a person.
3. Only if you use the model: it is Amazon Ergo-1.0, called through its US inference profile
   (`us.amazon.ergo-1.0`, which routes to us-east-1, us-east-2, us-west-1 and us-west-2, the
   `model_regions` variable; the global profile is denied by the region-deny SCP of the organisation,
   ADR 0008). The measurement of ADR 0010 called it from us-east-1 with no prior subscription step.
   If a first call is refused, make one in the Bedrock console with an administrator: the role of the
   function is not allowed to subscribe.

## Deploy

Merge a pull request into `main`. CodeBuild then runs `scripts/check.sh`, builds the function
(`scripts/build-lambda.sh`), prints `terraform plan`, and applies that plan
([`buildspec.yml`](../buildspec.yml)). Read the build in CloudWatch, log group
`/aws/codebuild/hune-deploy`.

| Variable | Role | Where it comes from |
|---|---|---|
| `contact` | address sent to the sources, so that they can reach you | `bootstrap/`, typed at its `apply` |
| `email` | receives the digest and the alarms | `bootstrap/`, typed at its `apply` |
| `budget_usd` | monthly budget of the whole account, with a mail at 80 % of the actual spend, and a second when the forecast passes 100 % | `bootstrap/`, none by default |
| `subject`, `region` | name the resources, and where they run | `bootstrap/`, same values as its own |
| `permissions_boundary_arn` | policy that caps every role created here | `bootstrap/` |
| `model` | the model id, `amazon.ergo-1.0` by default, without the `us.` prefix (ADR 0010) | `variables.tf` |
| `model_regions` | the regions of its US profile, where the function may call it | `variables.tf` |
| `pipeline` | `pipelines/live-bedrock.yaml` (model, the default since ADR 0010) or `pipelines/live.yaml` (rules, the fallback) | the default in `variables.tf`: change it in a pull request |

Then confirm the subscription that SNS sends to `email`: without it, no digest and no alarm arrive.

The state is in the bucket of `bootstrap/`, under `infra/terraform.tfstate`. The deployment is its
only writer.

## First run

Do not wait for 08:07 UTC:

```bash
aws lambda invoke --function-name hune-starship --region us-east-1 /dev/stdout
```

The answer is the summary of the run. Read `sources` first: a source with `"status": "failed"` or
`"seen": 0` did not answer as expected, and the digest says so too.

The function runs `pipelines/live-bedrock.yaml`: extraction by Amazon Ergo-1.0 on Bedrock, at most
120 calls per run (ADR 0010). The first runs have a backlog: every segment is new, so a run extracts
120 of them and leaves the rest `postponed`. Such a run exits with code 2, its digest says "partiel"
and warns about the passages not analysed, and no alarm rings. Read `postponed`, `set_aside` and
`extractor` in the summary: when `postponed` is 0 the cache is caught up and only new segments are
paid. A run where every call is refused is also "partiel", so check the first summary by hand.

To score the model on your laptop, before changing it:

```bash
cd packages/hune-starship
uv run hune eval pipelines/live-bedrock.yaml evaluation/golden_unseen.yaml
```

**Rollback.** Open a pull request that sets the default of `pipeline` in `variables.tf` back to
`pipelines/live.yaml` (rules, no model), and the pin in `tests/stack.tftest.hcl`. CodeBuild applies it
when it is merged, and the next run uses the rules. The extractions already paid stay in the bucket.

## What a push to `main` does

Only a push to `main` starts a build. Pull requests do not: on a public repository, they would let
anyone run code in your account. That makes the protection of `main` (a reviewed pull request, no
direct push) the security of the project: see step 0 of [`bootstrap/README.md`](../bootstrap/README.md).
The role of the build can create, change and delete only what this stack creates, in one region, and
only roles that carry the permissions boundary.

## What you get

| Where | What |
|---|---|
| your mailbox | the digest each day, "complet" or "partiel" in the subject. A mail when a run fails or does not happen |
| `s3://BUCKET/starship/digests/` | each digest, and the view it was written from |
| `s3://BUCKET/starship/runs/` | one report per collection |
| `s3://BUCKET/starship/raw/` | every revision of every document, FAA notices included |
| the log group `/aws/lambda/hune-starship` | one line of JSON per run, kept 90 days |

The name of the bucket is in the CodeBuild log, and in the S3 console (it starts with `hune-starship-`).

## Try the function without AWS

```bash
scripts/build-lambda.sh --local
cd infra/build/lambda
HUNE_CONTACT=you@example.org HUNE_PIPELINE=pipelines/live-bedrock.yaml HUNE_DATA_DIR=/tmp/hune-data \
  python -c "import hune.aws; print(hune.aws.handler({}, None)['result'])"
```

This calls the real sources. Run `scripts/build-lambda.sh` again before deploying: the local build
does not run on Lambda.

## Remove

Nobody tears the stack down with Terraform. The data bucket holds evidence that cannot be collected
again, and `prevent_destroy` stops any plan that would remove it. To retire the stack, a person
removes the resources in the console and keeps the buckets.
