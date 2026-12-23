---
inclusion: fileMatch
fileMatchPattern: ["infra/**", "**/*.tf", "**/*.tfvars", "**/*.tftest.hcl", "buildspec.yml"]
---

# Terraform and AWS rules

The stack is described in ADR 0008. Keep it in line with that ADR, or change the ADR in the same
branch.

- **Least privilege.** Each IAM statement names its actions and its resources. No `"*"` action, no
  `"*"` resource unless the API cannot take a resource (say why in a comment). The function role
  cannot delete from S3, calls one Bedrock model through one inference profile, and nothing else.
- **No `terraform destroy`, no local `terraform apply`**, except the first bootstrap done by a
  person. After that, changes reach AWS only through CodeBuild on `main`. An agent never runs
  `apply` or `destroy`, and never receives the `hune-admin` profile or any write access to AWS.
- **Local checks only:** `terraform fmt -recursive`, `init -backend=false`, `validate`, `test`
  (providers are mocked, no account needed). `scripts/check.sh` runs them.
- **No secret in code or variables.** Never commit `*.tfvars` (only `*.tfvars.example`),
  `terraform.tfstate*` or `.env`. Contact and e-mail values come from variables.
- The bucket stays private, versioned, TLS-only and `prevent_destroy`. Pull requests do not start a
  CodeBuild build (public repository).
- A new resource gets a test in `infra/tests/` when it changes what is created or who can do what.
- The region and the model are written in the stack and in the pipeline file: change both together.
