---
inclusion: always
---

# Hune: rules that always apply

Hune collects documents about one subject, merges them into facts and writes a digest. The
decisions behind it are the ADRs in `docs/adr/`; the vocabulary is in `docs/glossary.md`. Read both
before changing behaviour.

- **One architecture decision, one ADR.** A change that alters a decision, or takes a new one, adds
  `docs/adr/NNNN-short-title.md` (next number, same sections as the existing ones). Never rewrite an
  accepted ADR silently: revise it with a dated "Revised" line, or supersede it with a new one.
- **Dependency direction.** `hune-starship` depends on `hune`, never the reverse. `packages/hune`
  must install, run and pass its tests without any subject package (ADR 0004). Subject knowledge
  (vocabulary, publishers, places, judges, subject connectors) goes in the subject package.
- **English** for code, comments, docs, commit messages and branch names. The digest itself is in
  French: that text belongs to the pack's wording, not to the code.
- **Run `scripts/check.sh` before every commit.** It runs ruff, pyright, pytest, pip-audit and, when
  Terraform is installed, `fmt`, `validate` and `test`. Without Terraform it says so and skips the
  stack: that is expected, not a pass for `infra/`.
- **No secret, key, token, account ID, e-mail address or personal path in the repository.** The
  project is public. Contact addresses are environment variables (`HUNE_CONTACT`); examples use
  `you@example.org`. Never read `~/.aws/credentials`.
- **Git.** Work on `feature/<kebab-name>` or `fix/<kebab-name>`, never commit on `main`. Commits are
  small, one logical change each, with an English Conventional Commits subject. Do not push or open a
  pull request unless asked.
- **Use the glossary's words** (source, publisher, fact, reliability, verdict), one word per notion.
- Python runs through `uv` (`uv run ...`); never install packages globally.
