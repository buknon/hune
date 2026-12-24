# Working on Hune with Kiro and Kiro Crew

This repository carries its own Kiro configuration in `.kiro/`, so that every contributor and every
agent starts with the same rules. This page explains what is there and how to use it. Nothing here is
needed to build or run Hune: `scripts/check.sh` is the only gate.

## What is in `.kiro/`

| Folder | Holds | Loaded |
|---|---|---|
| `steering/` | The rules of the repository, one short file per theme | `conventions.md` always; `python-code.md` and `terraform.md` when you work on matching files; `writing-adr.md` when the request is about an ADR |
| `specs/` | `fact-verification/`: requirements, design and tasks for [ADR 0005](adr/0005-verify-live-and-after-the-fact.md). **Draft, to be validated by a maintainer** | when you open the spec |
| `hooks/` | Checks that run on an event (below) | automatically, once the session starts |
| `agents/` | `terraform-iam-reviewer`: a read-only reviewer for `infra/` | when you select the agent |
| `skills/` | Procedures: `add-subject`, `replay-digest`, `pre-pr-checks`, `review-terraform-pr` | when the request matches the skill description |

Only the steering files marked `always` cost context in every conversation. Keep them short.

### Steering

Files are Markdown with a front matter that sets the inclusion mode: `always`, `fileMatch` (with
`fileMatchPattern`), `auto` (with `name` and `description`) or `manual`. A custom agent does not get
steering by itself: `terraform-iam-reviewer` lists the files it needs in `resources`.

### Specs

`.kiro/specs/<name>/` holds `requirements.md` (EARS notation), `design.md` and `tasks.md` (checkbox
list that Kiro tracks). The one spec here turns ADR 0005 into work items. It is a draft: the ADR is
the authority, and the spec's open questions need a maintainer's answer before any task starts. There
is no second spec on purpose: the ADRs mention a future AWS-announcements subject, but only in
passing, and no ADR describes it. Write that ADR first (see the `add-subject` skill).

### Hooks

Hooks are JSON files in `.kiro/hooks/` (schema `v1`). Two files are provided:

- `python-checks.json`: on `PostFileSave` of a `.py` file, runs ruff (lint and format check), then
  the test suite (about 3 seconds) through `check-python-on-save.sh`.
- `guard-sensitive.json`: on `PreToolUse`, for write tools, refuses `*.tfvars`, `terraform.tfstate*`
  and `.env` files (examples such as `*.tfvars.example` are allowed); for shell tools, refuses
  `terraform apply` and `destroy`, reads of AWS credential files, AWS deletions, and redirects into
  those sensitive files. A blocking hook exits with code 2.

The guard is best effort: it reads the tool's JSON input and cannot catch every spelling of a shell
command. It does not replace the rule that nobody applies Terraform locally. `test-guard.sh` checks
the guard against sample events.

The hook event names (`PostFileSave`, `PreToolUse`) and the blocking rule come from the Kiro hook
documentation. `PostFileSave` fires when the agent saves a file, not when you save in the editor.
`{{filePath}}` is documented for the IDE; the script falls back to the JSON event on standard input
if the argument is empty, which has not been tested in the CLI.

### Custom agent

`.kiro/agents/terraform-iam-reviewer.md` has only the `read` tool, denies writes and shell in its
`permissions`, and denies reading secrets and state files. It reviews least privilege, secrets and
consistency with ADR 0008 and reports findings. It never approves.

## Powers

A power is installed from the IDE, so it cannot be versioned as a file here. Nothing in the repository
is a power, on purpose: the procedures in `.kiro/skills/` already do that job, and a power
for Terraform would mostly be an MCP server, which this setup leaves out for now.

Relevant powers from the [Kiro powers registry](https://github.com/kirodotdev/powers):

| Power | Use for Hune | How to install | Cost |
|---|---|---|---|
| `terraform` | Registry providers and modules, HCP Terraform. Bundles the Terraform MCP server, which runs in Docker | Powers panel, search `terraform`, Install (or [kiro.dev/powers](https://kiro.dev/powers)) | Loaded only when a message mentions Terraform keywords. Docker must be running. Kiro's docs say several always-on MCP servers can take about 40 % of the context, which is what powers avoid |
| AWS documentation | The registry has no AWS-documentation power of its own. The AWS-flavoured powers (for example `cloud-architect`) target CDK, and Hune uses Terraform | not recommended | |

Install a power only from a source you trust: it runs tools on your machine. Do not give any power
credentials for AWS. Powers are optional; the steering, hooks and skills work without them.

## Kiro Crew

Kiro Crew reads the same folders: steering from `.kiro/steering/`, project agents from
`.kiro/agents/`, and project skills from `.kiro/skills/`. Project skills load only after the user
trusts that exact project directory (Customize, Skills). The skill files use only the standard
`name` and `description` fields, so they work in both tools.

### Memory

Facts that must survive between sessions belong to the bot's memory, not to the repository. Keep the
repository for rules (steering), procedures (skills) and decisions (ADRs).

### Independent review of a Terraform or IAM pull request

1. The author finishes the change, runs `scripts/check.sh`, and commits on a `feature/` or `fix/`
   branch.
2. A **different** worker session reviews it, read-only, with the `terraform-iam-reviewer` agent and
   the `review-terraform-pr` skill. The worker is given the diff, `infra/`, `buildspec.yml` and
   ADR 0007, 0008 and 0009, not the author's reasoning.
3. The worker reports findings (severity, file and line, quoted evidence, suggested change in words)
   and what it could not verify. It does not approve, decide, merge or edit.
4. The author fixes or answers each finding. The maintainer decides.

Rules, without exception:

- A worker never receives an administrator profile, any other AWS profile or credential, or any write
  access to AWS. A worker never runs `terraform plan`, `apply` or `destroy`.
- Nothing is applied from a session. After review and merge, CodeBuild applies on `main`. The first
  bootstrap is the only manual apply, done by a person.
- On the default backend, a sub-agent started by a Kiro Crew session is refused what its parent is
  refused, so set the restrictions on the parent as well. Do not give any job that touches AWS an automatic approval mode.

## Sources

Kiro:

- Steering: <https://kiro.dev/docs/steering/>
- Specs: <https://kiro.dev/docs/specs/> and <https://kiro.dev/docs/specs/feature-specs/>
- Hooks: <https://kiro.dev/docs/hooks/>, <https://kiro.dev/docs/hooks/types/>,
  <https://kiro.dev/docs/hooks/actions/> and <https://kiro.dev/docs/ide/whats-new-v1/hooks/>
- Custom agents: <https://kiro.dev/docs/custom-agents/configuration-reference/>
- Skills: <https://kiro.dev/docs/skills/>
- Powers: <https://kiro.dev/docs/powers/>, <https://kiro.dev/docs/powers/create/>,
  <https://kiro.dev/docs/powers/installation/> and the registry at
  <https://github.com/kirodotdev/powers>

Kiro Crew: the documentation pages `skills`, `steering-and-hooks` and `subagents` of Kiro Crew
(published under <https://kiro.dev/docs/crew/>).

Checked in December 2026. The formats change between Kiro releases: if a file here stops loading,
compare it with these pages first.
