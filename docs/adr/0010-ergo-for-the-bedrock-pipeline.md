# ADR 0010: Amazon Ergo-1.0 for the Bedrock pipeline, instead of Claude Haiku 4.5

Status: accepted, 2026-12-24. It changes the model of `pipelines/live-bedrock.yaml`. It supersedes
the model of [ADR 0008](0008-run-on-aws.md), decision 5 and its amendments. Revised on 2026-12-25:
the deployed pipeline is now `pipelines/live-bedrock.yaml`, see the amendment at the end (decision 5
and the first consequence describe the state of 2026-12-24).
Revised on 2026-12-31: a runaway segment is named, see decision 3.

## Context

ADR 0008 chose Claude Haiku 4.5 through a US inference profile. On 2026-12-24 the extractor was
measured again with Amazon Ergo-1.0 (`us.amazon.ergo-1.0`), a model AWS released on 2026-12-01
([model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html)).
Same prompt (v4), same schema, same code, same evaluation (`hune eval`, strict and superset
readings, which were equal in every run). The `BedrockExtractor` worked on Ergo unchanged.

Scores (precision / recall, in %). A run changes by about 2 facts, so a few points are noise.

| Extractor | `golden_unseen` (20 facts) | `golden` (32 facts) |
|---|---|---|
| Haiku 4.5, v4, README | 75 / 90 | 79 / 81 |
| Haiku 4.5, v4, rerun on 2026-12-24 | 74 / 85 | 79 / 81 |
| Ergo-1.0, run 1 | 89 / 80 | 94 / 91 |
| Ergo-1.0, run 2 | 94 / 80 | aborted, see below |
| Ergo-1.0, run 3, on the code of this branch | 100 / 90 | 97 / 88 |

Across its runs Ergo returns 1 to 2 wrong drafts per file where Haiku returns 6 to 7. Recall is equal
within noise. The rules keep 100 / 97 on `golden`, the file they were written on, and 91 / 50 on
`golden_unseen`.

Cost and time, from the `usage` field of each call and the prices of the model card (Ergo US 1.10
input, 3.30 output, per million tokens; cache write 1.375, cache read 0.033):

- A call costs about 0.003 USD with a cold cache and 0.001 to 0.002 USD with a warm one. Haiku cost
  about 0.0023 USD per call in the same measurement. Ergo outputs about 5 to 8 times more tokens
  (median about 250 against 80, reasoning included), at a lower price per token. A run of the cap,
  120 calls, costs about 0.13 to 0.36 USD with Ergo.
- A call takes about 2 s (Haiku about 0.9 s). 120 sequential calls take about 4 minutes, well inside
  the 15 minutes of the function.
- Two calls out of 133 in the first measurement ran away: the model reasoned until `max_tokens`.
  One ended at 6,001 tokens, the other was cut at 8,192 (`stopReason=max_tokens`) and aborted the
  evaluation, because the extractor raised `RuntimeError`. In the pipeline the same error would put
  that segment aside and try it again at every run, at each time with the same chance of the same
  loop. The third run had none (largest answer 2,507 tokens, of 103 calls).

## Decision

1. **The Bedrock pipeline calls `us.amazon.ergo-1.0`.** `pipelines/live-bedrock.yaml` carries the
   model, and `var.model` in `infra/variables.tf` defaults to `amazon.ergo-1.0`, so the role of the
   function can call it. `effort` stays unset: Ergo accepts it and it changes nothing.
2. **`max_tokens` is 8192.** The model card gives it as the minimum, because reasoning counts in the
   output. The measured median is 250 tokens and the longest completed answer was 6,001, so 8,192
   leaves room for the long ones. A higher ceiling only makes a runaway cost more (8,192 tokens is
   about 0.03 USD and 20 s).
3. **A runaway call is not an error, and it is shown.** When the model stops on `max_tokens`, the
   extractor counts it in `usage["runaway"]`, logs it and raises `Runaway`. The pipeline gives the
   segment no draft and keeps a marker `extractions/<key>.runaway` holding the ceiling it ran at, under
   the usual key (ADR 0002: model, prompt, schema and segment). The next run does not pay for that
   segment again, and a new model, prompt or schema asks again. So does a **higher `max_tokens`**:
   the marker is ignored when the ceiling is above the recorded one. The ceiling is not in the key of
   a normal extraction, so raising it re-asks the runaway segments only and invalidates nothing else.
   It follows ADR 0007: one bad input stops neither a run nor an evaluation, and it is set aside and
   shown. Every run that meets the segment, kept or new, counts it in `runaway` of the summary and
   adds a warning to the digest ("passage(s) non analysé(s) : le modèle n'a pas abouti"), so a reader
   can tell it from "no news". Other incomplete answers (`content_filtered`,
   `malformed_model_output`) still raise, and the segment is set aside and tried again.

   *Revised on 2026-12-31.* The segment is named: the pipeline logs a warning with its fingerprint,
   source and URL, writes the marker as JSON (`max_tokens`, `fingerprint`, `source`, `url`,
   `item_id`, `revision`), and lists it in `runaway_segments` of the archived view, apart from the
   postponed segments. A marker that holds only the ceiling, as written before, is still read. The
   digest keeps its count.
4. **The function may call Ergo in the four regions of its profile.** The profile routes to us-east-1,
   us-east-2, us-west-1 and us-west-2, all allowed by the region-deny SCP (ADR 0008, second
   amendment). `infra/main.tf` builds the model ARNs from a new variable `model_regions`, checked by a
   validation: only those four regions, each listed once, and the region of the call among them.
   `var.model` must look like a Bedrock model id (no `us.` prefix, no `*`, no ARN). The region of the
   stack (`var.region`) stays limited to us-east-1, us-east-2 and us-west-2: us-west-1 is a region the
   profile routes to, and nothing here shows that it is a region to call the profile from, so it is not
   allowed until someone checks. The list of four regions was taken from the profile
   (`aws bedrock get-inference-profile`) when this ADR was written, but the command output and the date
   were not recorded. Check it again before relying on it, and when the model changes.
5. **The deployed pipeline does not change.** `pipelines/live.yaml` stays the default of
   `HUNE_PIPELINE`. Switching it to a model is a separate decision of the owner.

## Consequences

- Merging applies `infra/` through CodeBuild (ADR 0009). The only change in the account is the inline
  policy of the function role: the profile and the model ARNs name Ergo instead of Haiku, and the
  model is also allowed in us-west-1. No new resource, and the function still runs the rules pipeline.
- The permissions boundary of `bootstrap/iam.tf` already allows it: `inference-profile/us.*` in the
  region of the stack, and `foundation-model/*` in any region. No change of `bootstrap/` is needed.
- A run with a runaway call is not marked partial and keeps its exit code: the digest carries a
  warning with the count, and the summary has `runaway`, at every run that meets the segment. A segment
  that always runs away stays that way until the model, the prompt, the schema or the ceiling changes.
- Nothing in the cache is invalidated by this change: keys of normal extractions are unchanged, so
  the next run pays for nothing again. The deployed pipeline has no model, and the first version of
  this change was never released, so no empty extraction from a runaway exists to be left behind.
- Ergo is a month old. The card promises 45 days' notice before an end of life.
- Prompt v4 was tuned on Haiku's errors. Ergo ran it as is, so a prompt written for Ergo may do
  better or worse.
- ADR 0008, decision 5, its amendments and the READMEs name Haiku as the model of the Bedrock
  pipeline. They are updated or point here.

## Not verified

- The price of Haiku 4.5 on an AWS page. The comparison uses 1.10 / 5.50 USD, a third-party figure.
- The AWS bill. Costs are computed from the `usage` of each call.
- The cache across days. The third run read its fixed prompt from the cache at once, so Ergo's
  implicit cache is not tied to one run, but a daily run's cost is not measured. The cold figure is
  the safe one.
- The extractor inside the Lambda function and through the schedule. Only `hune eval` was run, from a
  laptop.
- The new runaway path against a real runaway. It is covered by unit tests with a stubbed answer, and
  none of the 103 calls of the third run reached `max_tokens`.
- Noise: one to three runs per file, 20 and 32 facts.

## Alternatives considered

- **Stay on Haiku 4.5.** Works, but returns about five more wrong drafts per file, at a similar cost.
- **Raise `max_tokens` only.** A runaway would still fail its segment, and the evaluation would still
  abort on one. It also costs more per runaway.
- **Retry a runaway call once.** A model that loops on an input is likely to loop again, and the run
  pays twice.
- **Mark the run partial on a runaway.** It would exit with code 2 at every run for a segment that
  cannot be extracted, with nothing for anyone to do, and the digest subject would say "partiel"
  for it. The digest warning shows it without that.
- **Put `max_tokens` in the key of every extraction.** It would pay one full extraction again at the
  next run, and at each change of the ceiling, for answers that did not need it.
- **The global Ergo profile.** Refused by the region-deny SCP, like Haiku's (ADR 0008).

## Amendment, 2026-12-25: the deployed pipeline is the Bedrock one

The owner decided to run the model in production. The default of `var.pipeline` in
`infra/variables.tf` is now `pipelines/live-bedrock.yaml`, so decision 5 no longer holds: the function
runs `pipelines/live-bedrock.yaml` (Ergo-1.0, `max_tokens` 8192, `max_calls` 120) from the first
scheduled run (08:07 UTC) after the merge. Nothing else of the stack changes: the Terraform change is
the `HUNE_PIPELINE` variable of the function. `pipelines/live.yaml` stays in the repository as the
fallback.

- **First run.** The cache of extractions is empty, so every segment is new. A run extracts at most 120
  segments and leaves the others `postponed`, so it exits with code 2 and its digest says "partiel"
  with a warning ("passage(s) non analysé(s)"), until the backlog is caught up. That is not a failure:
  the function does not raise on code 2, the digest is sent, and `run_failed` does not ring. The
  number of segments of the backlog was not measured (see the report of the pull request for the
  estimate): the owner should read `postponed` in the summary of each run.
- **Cost.** About 0.003 USD per call with a cold cache, 0.001 to 0.002 USD with a warm one. A full run
  of the cap is about 0.13 to 0.36 USD. The cap alone, every day for 30 days, would be about 10.8 USD
  and so can pass the budget of 5 USD of the account; it is a ceiling, not an expectation: only the
  new segments are paid once the backlog is done.
- **Time.** 120 sequential calls of about 2 s take about 4 minutes, after about 2.5 minutes of
  collection: far from the 900 s of the function.
- **Not observed.** A call of Bedrock from the function, with its role, has not run yet. A refusal
  (access denied, model not available) would set every segment aside, and the run would be "partiel",
  not failed: no alarm rings. Invoke the function once by hand after the deployment and read
  `set_aside` and `extractor` in the summary.

**Rollback.** A pull request that sets the default of `pipeline` in `infra/variables.tf` back to
`pipelines/live.yaml` (and the pin in `infra/tests/stack.tftest.hcl`). CodeBuild applies it on merge.
The extractions already paid stay in the bucket and are reused if the model comes back.
