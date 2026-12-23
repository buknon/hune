# Security policy

## Supported versions

Hune is a young project. Only the latest commit on `main` receives security fixes.

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Report it privately through GitHub:
**Security** tab of [buknon/hune](https://github.com/buknon/hune) → **Report a vulnerability**.

Include:

- what is affected (package, file, Terraform resource);
- steps to reproduce, or a proof of concept;
- the impact you expect.

What to expect:

- an acknowledgement within 7 days;
- an assessment and a plan or a fix within 30 days, as far as a single maintainer allows;
- credit in the fix, if you want it.

## Scope

In scope:

- the Python packages in `packages/`;
- the Terraform in `infra/` and `bootstrap/`, including IAM policies, the CodeBuild
  deployment role and the webhook trigger;
- the build and deployment scripts (`buildspec.yml`, `scripts/`).

Out of scope:

- vulnerabilities in third-party services or dependencies with no impact on Hune
  (report them upstream);
- findings that require access to the maintainer's AWS account or GitHub account.

## Secrets

The repository must never contain credentials, state files or `.tfvars` values.
If you find one in the code or in the history, report it as a vulnerability.
