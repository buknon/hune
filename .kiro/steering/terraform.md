---
inclusion: fileMatch
fileMatchPattern: ["infra/**", "bootstrap/**", "**/*.tf", "**/*.tfvars", "**/*.tftest.hcl", "buildspec.yml"]
---

# Terraform and AWS rules

The stack is described in ADR 0008 and the deployment in ADR 0009. Keep it in line with them, or
change the ADR in the same branch. `bootstrap/` holds the state bucket, the CodeBuild project, its
role and the permissions boundary; `infra/` holds the stack, applied only by that project.

- **Least privilege.** Each IAM statement names its actions and its resources. No `"*"` action, no
  `"*"` resource unless the API cannot take a resource (say why in a comment). The function role
  cannot delete from S3, calls one Bedrock model through one inference profile, and nothing else.
- **No `terraform destroy`, no local `terraform apply`**, except the first bootstrap done by a
  person. After that, changes reach AWS only through CodeBuild on `main`. An agent never runs
  `apply` or `destroy`, and never receives an administrator profile or any write access to AWS.
- **Local checks only:** `terraform fmt -recursive`, `init -backend=false`, `validate`, `test`
  (providers are mocked, no account needed). `scripts/check.sh` runs them.
- **No secret in code or variables.** Never commit `*.tfvars` (only `*.tfvars.example`),
  `terraform.tfstate*` or `.env`. Contact and e-mail values come from variables.
- The bucket stays private, versioned, TLS-only and `prevent_destroy`. Pull requests do not start a
  CodeBuild build (public repository).
- A new resource gets a test in `infra/tests/` (or `bootstrap/tests/`) when it changes what is created or who can do what.
- A role created by `infra/` carries `permissions_boundary_arn`. A right added to the deployment role in `bootstrap/iam.tf` names its actions and its `hune-*` resource.
- The region and the model are written in the stack and in the pipeline file: change both together.
