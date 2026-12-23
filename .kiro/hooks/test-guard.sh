#!/usr/bin/env bash
# Self-test of guard-sensitive.sh: prints one line per case, "ok" or "FAIL".
cd "$(dirname "$0")" || exit 1
fail=0
t() { # mode, event, expected exit code, label
  printf '%s' "$2" | ./guard-sensitive.sh "$1" >/dev/null 2>&1
  got=$?
  if [[ $got -eq $3 ]]; then echo "ok   $4"; else echo "FAIL $4 (got $got, want $3)"; fail=1; fi
}
t write '{"tool_input":{"path":"infra/prod.tfvars"}}' 2 "tfvars"
t write '{"tool_input":{"path":"infra/terraform.tfstate.backup"}}' 2 "state backup"
t write '{"tool_input":{"path":"/a/.env"}}' 2 ".env"
t write '{"tool_input":{"path":"infra/x.tfvars.example"}}' 0 "tfvars example"
t write '{"tool_input":{"path":"docs/environment.md"}}' 0 "doc"
t shell '{"tool_input":{"command":"terraform -chdir=infra apply -auto-approve"}}' 2 "apply"
t shell '{"tool_input":{"command":"terraform -chdir=infra test"}}' 0 "terraform test"
t shell '{"tool_input":{"command":"cat ~/.aws/credentials"}}' 2 "credentials"
t shell '{"tool_input":{"command":"echo x > infra/a.tfvars"}}' 2 "redirect"
t shell '{"tool_input":{"command":"aws ec2 terminate-instances --instance-ids i-0"}}' 2 "aws terminate"
t shell '{"tool_input":{"command":"uv run pytest -q"}}' 0 "pytest"
exit $fail
