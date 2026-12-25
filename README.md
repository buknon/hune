# Hune

Turns scattered news sources into dated, sourced facts, then into digests. In French, a *hune* is the
lookout platform on a ship's mast. It also sounds like *la une*, the front page.

The repository holds one generic engine, and one package per subject.

| Package | Role | Contains |
|---|---|---|
| [`packages/hune`](packages/hune) | **Generic.** Knows no subject. | contracts, storage, run reports, merging, reliability, command line, Lemmy and replay connectors, rules and Bedrock extractors, Markdown renderer |
| [`packages/hune-starship`](packages/hune-starship) | **Specific** to SpaceX's Starship program. | Starship Desk and Launch Library 2 connectors, vocabulary, schema, prompt, rules, wording, pipelines, examples, scores |

Two more folders: [`infra/`](infra) holds the AWS stack in Terraform (one function, one bucket),
[`bootstrap/`](bootstrap) what lets CodeBuild deploy it on each push to `main`, and `scripts/` the
checks and the build of the function.

The dependency goes one way: `hune-starship` uses `hune`, never the reverse. A test looks for a few
subject words in the generic code, and `hune` passes its own tests without `hune-starship`.

The words used in the code and in the documents are defined in the [glossary](docs/glossary.md).

## Architecture

![Hune architecture: the generic engine runs seven steps from collection to rendering. Subject packages (hune-starship today, hune-aws later) plug into five of them. Below are a zoom on the planned verification step and the AWS services that run the pipeline.](docs/architecture.png)

The extension points and the one-package-per-subject rule are in [ADR 0001](docs/adr/0001-three-extension-points.md) and [ADR 0004](docs/adr/0004-one-package-per-subject.md).
Verification is specified in [ADR 0005](docs/adr/0005-verify-live-and-after-the-fact.md), the AWS deployment in [ADR 0009](docs/adr/0009-deploy-with-codebuild-on-main.md).

## Start

Requires Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
scripts/check.sh    # ruff, pyright, tests, known vulnerabilities, terraform when installed
```

Then follow the [Starship README](packages/hune-starship/README.md) to produce a digest.

## Where does it go?

| You want to | Edit |
|---|---|
| follow a new subject | a new package, `packages/hune-<subject>` |
| read a source that any subject could use (RSS, Mastodon) | `packages/hune` |
| read a source tied to one subject | the package of that subject |
| add an output format | `packages/hune` |
| change a word, a place, a publisher or a merging tolerance | the package of the subject |

## Design decisions

1. [Three extension points around a generic core](docs/adr/0001-three-extension-points.md)
2. [Facts are rebuilt from immutable raw items](docs/adr/0002-facts-are-rebuilt.md)
3. [Rate facts by publisher, and only by those who say everything](docs/adr/0003-rate-by-publisher.md)
4. [One package per subject](docs/adr/0004-one-package-per-subject.md)
5. [Verify facts live, then again after the fact](docs/adr/0005-verify-live-and-after-the-fact.md) (planned; the FAA evidence is collected, no verdict exists)
6. [Weigh sources by their track record, keep individuals private](docs/adr/0006-track-record-of-sources.md) (planned)
7. [A run never stops on one bad input, and says what it skipped](docs/adr/0007-a-run-never-stops-on-one-bad-input.md)
8. [Run on AWS with one function and one bucket](docs/adr/0008-run-on-aws.md)
9. [Deploy with CodeBuild on each push to main](docs/adr/0009-deploy-with-codebuild-on-main.md)
10. [Amazon Ergo-1.0 for the Bedrock pipeline](docs/adr/0010-ergo-for-the-bedrock-pipeline.md)

## State of the project

Version 0.6 is deployed on AWS since 2026-12-24 ([`infra/README.md`](infra/README.md)). Its first real
run, the same day, read the five live sources without error. The extractor that calls Bedrock was scored
on 2026-12-24 on two annotated files ([`packages/hune-starship/README.md`](packages/hune-starship/README.md)),
and the deployed pipeline is the one with the model (Amazon Ergo-1.0 on Bedrock, ADR 0010), the rules
pipeline staying as the fallback. The next steps are a second
subject fed by RSS, then the verification step.

## Licence

[MIT](LICENSE).
