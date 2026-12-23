#!/usr/bin/env bash
# PreToolUse hook. Blocks (exit 2, message on stderr) what the repository rules forbid:
#   write   mode: a write to *.tfvars, terraform.tfstate* or .env files (examples are allowed)
#   shell   mode: terraform apply/destroy, reading AWS credentials, deleting AWS resources,
#                 or redirecting output into one of those sensitive files
# Best effort: it reads the JSON event on stdin and cannot catch every shell spelling.
# Usage: guard-sensitive.sh write|shell
set -uo pipefail
mode="${1:-}"
event=$(cat)

block() {
  echo "Blocked by .kiro/hooks/guard-sensitive.sh: $1" >&2
  exit 2
}

sensitive_name() { # true when a file name is a secret or state file
  case "${1##*/}" in
    *.tfvars.example | .env.example) return 1 ;;
    *.tfvars | terraform.tfstate* | .env | .env.*) return 0 ;;
  esac
  return 1
}

case "$mode" in
  write)
    while IFS= read -r path; do
      sensitive_name "$path" && block "writing '$path' is not allowed (secrets and Terraform state stay out of the repository)"
    done < <(printf '%s' "$event" |
      grep -oE '"(path|file_path|filePath|file)"[[:space:]]*:[[:space:]]*"[^"]+"' |
      sed -E 's/.*:[[:space:]]*"(.*)"/\1/')
    ;;
  shell)
    command=$(printf '%s' "$event" | grep -oE '"command"[[:space:]]*:[[:space:]]*"([^"\\]|\\.)*"' | head -n1)
    [[ -n "$command" ]] || exit 0
    if grep -Eq 'terraform[^;&|]*[[:space:]](apply|destroy)([[:space:]\\"]|$)' <<<"$command"; then
      block "terraform apply and destroy run in CodeBuild on main, never locally"
    fi
    if grep -Eq '\.aws/(credentials|sso|cli/cache)' <<<"$command"; then
      block "AWS credential files are never read"
    fi
    if grep -Eq 'aws[[:space:]]+[a-z0-9-]+[[:space:]]+(delete|terminate|remove|purge)-' <<<"$command"; then
      block "deleting AWS resources is not allowed from an agent session"
    fi
    if grep -Eq '(>|tee[[:space:]]+(-a[[:space:]]+)?)[[:space:]]*[^|;&[:space:]]*(\.tfvars|terraform\.tfstate|\.env)([^.[:alnum:]]|$)' <<<"$command"; then
      block "shell redirection into a secret or state file is not allowed"
    fi
    ;;
  *)
    echo "usage: guard-sensitive.sh write|shell" >&2
    exit 1
    ;;
esac
exit 0
