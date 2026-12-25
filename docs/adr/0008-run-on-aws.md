# ADR 0008: Run on AWS with one function and one bucket

Status: accepted, 2026-12-23. Deployed on 2026-12-24 by the build of ADR 0009, and run once on the
live sources the same day. Revised on 2026-12-23: point 8 and the remote state are superseded by
[ADR 0009](0009-deploy-with-codebuild-on-main.md). Revised on 2026-12-24: the model (first amendment)
and the profile (second amendment, which replaces point 5), and a second notification of the budget
(point 6). Revised on 2026-12-24 (later): the model of the Bedrock pipeline is now Amazon Ergo-1.0,
see [ADR 0010](0010-ergo-for-the-bedrock-pipeline.md). Revised on 2026-12-25: the deployed pipeline is now
the Bedrock one (amendment of ADR 0010); the statements below that say "no model" describe 2026-12-24.

## Context

The pipeline must run once a day with nobody watching, because part of its evidence expires: the FAA
removes a flight restriction from its public list soon after it ends. The project is also a public
demonstration, built on AWS services only.

The volume is small: five sources, a few dozen documents a day, one digest.

## Decision

```
EventBridge Scheduler -> Lambda -> the sources, Amazon Bedrock
                           |  `-> SNS: the digest, and the alarms
                           `-> S3: raw items, extractions, run reports, digests
```

**1. One Lambda function runs the whole pipeline.** It is the same code as the command line
(`hune.cli.execute`). ARM, Python 3.13, 15 minutes at most, no retry: a failed run is caught up by the
next one, since each digest starts where the last one stopped.

**2. One S3 bucket holds everything**, behind the four operations of `hune.core.files`. The local
folder and the bucket are two implementations of the same interface, chosen by `HUNE_DATA_DIR`. The
bucket is versioned and private, the function cannot delete, and the bucket outlives the stack. Each
stored revision is read once per run.

**3. EventBridge Scheduler starts the function every day at 08:07 UTC**, after the daily update of
the community thread. What it cannot deliver goes to a queue.

**4. The digest is sent by mail through SNS**, with "complet" or "partiel" in its subject. Two alarms
use the same topic: the function failed, or it did not run for a day.

**5. The model is called through the global inference profile of Claude Haiku 4.5, from
us-east-1.** (Superseded by the second amendment: the profile is now a US one, and the model is
Claude Haiku 4.5, first amendment. The text below is kept as it was written.) The contents are public, so the place of processing does not matter, and AWS prices this
profile about 10 % below the geographic ones
([Bedrock user guide](https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html)).
The role of the function can call this model through this profile, and nothing else.
(Amended on 2026-12-24: the model is now Amazon Ergo-1.0, see [ADR 0010](0010-ergo-for-the-bedrock-pipeline.md).)

**6. Spending has two limits.** The extractor stops after a number of calls per run and leaves the
rest for the next run, and the digest says so. A monthly budget on the account sends a mail at 80 % of the actual spend, and a second one when the
forecast passes 100 %.
The budget is optional: it covers the whole account, so it belongs in a dedicated one.

**7. The stack is written in Terraform**, in `infra/`. The code of the function is built by
`scripts/build-lambda.sh`, without Docker. A first version used the AWS CDK and was replaced the same
day, at the request of the owner.

**8. CodeBuild runs the checks on each push to the main branch** (superseded by ADR 0009: it now
also deploys) of the GitHub repository, through a
connection that a person authorises once. Pull requests do not start a build: on a public repository
they would let anyone run code in the account. The role of the build reads the repository and writes
its log.

## Left out, on purpose

| Not there | Why | When it would come back |
|---|---|---|
| DynamoDB | facts are rebuilt from S3 at each run, in seconds | when a reader needs the facts without running the pipeline (ADR 0002) |
| Step Functions | one function, one step | when a run no longer fits in one function |
| VPC, NAT | the function only calls public addresses | never for this use |
| KMS key of our own | public contents, encrypted by S3 | if private sources are added |
| Reserved concurrency | new accounts have too low a quota to reserve any. Two runs at once are harmless (ADR 0007) | |
| A remote Terraform state | one person, one machine | when a second person or a pipeline applies the stack (done in ADR 0009) |
| AgentCore, Strands, a store of verdicts | they belong to the verification step (ADR 0005). Its store will be SQLite on a laptop and DynamoDB on AWS, behind one interface, since a file does not survive between two runs of a function | with ADR 0005 |

## Consequences

- Nothing runs between two executions, and nothing is paid for but storage. The estimate is under
  5 USD a month. It rests on list prices that were not checked on the AWS pricing pages.
- Lambda now allows 30 minutes
  ([Lambda quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)). The
  function keeps 15: with the ceiling of calls, a first run with the model spreads over a few days.
- The first call of the model in an account must be made by someone allowed to subscribe to it. The
  role of the function is not.
- The sources may refuse the addresses of AWS: a refused source shows as "non lue" in the digest. The
  first run on AWS, on 2026-12-24, read all five sources without error. Not observed yet: a call of
  Bedrock from the function (the deployed pipeline has no model), and the run started by the schedule
  at 08:07 UTC.
- The region and the model are written in the stack and in the pipeline file. Changing one means
  changing both.

## Amendment (2026-12-24): Claude Haiku 4.5 instead of Haiku 5.5

The owner could not subscribe the account to Claude Haiku 5.5, so the model is now Claude Haiku 4.5
(`global.anthropic.claude-haiku-4-5-20251001-v1:0`). Superseded by the second amendment for the profile and
the statements: the profile is now the US one (`us.anthropic.claude-haiku-4-5-20251001-v1:0`), and the
function role has two Bedrock statements, not three. The rest stands: called from us-east-1, one model
and no wildcard. `infra/variables.tf` and `live-bedrock.yaml` carry the model id.

- Price: the figures for Haiku 4.5 were not checked on the
  [Bedrock pricing page](https://aws.amazon.com/bedrock/pricing/) (to check). The estimate above does
  not include the model.
- `effort` is not set: the extractor sends it only when the pipeline asks for it, and Haiku 4.5 is not
  documented to take it.
- Lifecycle: the model card announces an end of life no sooner than 2026-10-16 and a legacy period of
  at least 6 months. Its lifecycle was Active on 2026-12-24. Check it before relying on it.
- The pipeline deployed by default is still `pipelines/live.yaml` (rules, no model).

## Amendment (2026-12-24, second): the US inference profile instead of the global one

The first call from the owner's laptop, through `global.anthropic.claude-haiku-4-5-20251001-v1:0`, was
refused with an explicit deny of a service control policy. The policy is the region deny of AWS Control
Tower (statement `GRREGIONDENY`, policy `p-zxfs4ttu`, attached to the OU of the account). It denies
every action outside seven regions (eu-central-1, eu-west-1, eu-west-3, us-east-1, us-east-2,
us-west-1, us-west-2) and has no exception for Bedrock. A global profile makes Bedrock also check the
model with no region in its ARN (`arn:aws:bedrock:::foundation-model/...`), for which
`aws:RequestedRegion` is `unspecified`, a value that is not in the list
([Global cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)).

Decision 5 is changed: the model is called through the US geographic profile,
`us.anthropic.claude-haiku-4-5-20251001-v1:0`, from us-east-1. The profile routes to us-east-1,
us-east-2 and us-west-2, all in the allowed list, so it needs no change of the SCP and no
change in the management account.

- The inline policy of the function has two statements (`CallTheProfile` and `CallTheModelInTheProfile`
  in `infra/main.tf`): the profile in `var.region` (one of the three
  regions, checked by a validation), and the model in each of the three regions, only when reached
  through this profile (`bedrock:InferenceProfileArn`). The statement for the region-less model ARN is
  gone. The boundary of `bootstrap/` allows `us.*` profiles instead of `global.*`: it must be applied
  by a person before the deploy of this change.
- Place of processing: the requests stay in us-east-1, us-east-2 and us-west-2. They no longer go
  anywhere in the world, as the global profile allowed.
- Price: AWS prices a geographic profile above the global one, by about 10 % according to the page
  cited in decision 5. The figure for Haiku 4.5 is to check on the
  [Bedrock pricing page](https://aws.amazon.com/bedrock/pricing/).
- Not verified: only a real call from the owner (`hune eval` on `live-bedrock.yaml`) confirms that
  the SCP no longer denies it.
- To revisit, if global routing is ever wanted: with Control Tower, disable the landing-zone region
  deny and enable the control `CT.MULTISERVICE.PV.1` on the OU, with the same allowed regions and an
  exempted action `bedrock:InvokeModel` (ideally with exempted principals), as in
  [Enable Amazon Bedrock cross-Region inference in multi-account environments](https://aws.amazon.com/blogs/machine-learning/enable-amazon-bedrock-cross-region-inference-in-multi-account-environments/).
  An SCP managed by Control Tower must not be edited by hand.
