# git-scan

**Catch secrets, private details, and accidental leaks before they leave your machine.**

- **On `git commit` (~30ms, offline):** catches leaked tokens, `.env` secrets, local paths, emails, and your configured keywords before they enter git history.
- **On `git push` (automatic AI review):** catches what regexes can't — colleague names, candid criticism of a client or team, internal staffing/margin notes, or employer references in plain prose.

Works out of the box with **zero configuration**.

---

## Install in 30 Seconds

```bash
pipx install git+https://github.com/echomodel/git-scan.git
git-scan hook install
```

That's it. Keep using `git commit` and `git push` as usual — `git-scan` automatically protects every Git repository on your machine.

> **Requirements:** Python 3.11+ and git. The AI push review uses your existing `claude` or `agy` CLI login (no separate API key).
> Prefer commit-time scanning only? Run `git-scan hook install --commit-only` (or `git-scan config require-review manual|off`).

---

## See It in Action

### 1. Out of the box (no setup)

**At `git commit`** — catches a hardcoded token and a secret copied from your local `.env` in ~30ms:

```text
$ git commit -m "Add export script"
  [FAIL] Patterns (0 personal, 14 built-in, 5 environment; 1 files)
         scripts/export.py:1 [token] ghp_****
         scripts/export.py:2 [env] <copied-from-local-dotenv>
FAILED: 1 check(s) found issues
```

**At `git push`** — suppose you also committed `weekly-status.md`:

```markdown
## Weekly Status
- Milestone 2 slipped two weeks: the client's security team still hasn't cleared
  their IAM backlog, and Jordan is rolling off Friday with no backfill confirmed.
- Margin gets tight if this pushes into Q3.
```

No secret, no SSN, no hardcoded client name — regexes see nothing wrong. When you push, `git-scan` automatically runs an isolated, zero-tool AI review:

```text
$ git push origin HEAD
git-scan: 1 unreviewed commit(s); running privacy review...
  [FAIL] Privacy review (public; 1 commit; 2 findings)

    weekly-status.md:2 [commentary]
      "the client's security team still hasn't cleared their IAM backlog,
       and Jordan is rolling off Friday"
      → sensitive-commentary: candid criticism of a customer team and staffing turnover

    weekly-status.md:4 [confidential]
      "Margin gets tight if this pushes into Q3"
      → confidential-business: internal commercial/margin commentary

FAILED: fix the content in those commits and push again
```

Fix the wording, amend the commit, and run `git push` again — `git-scan` re-reviews automatically and pushes once clean.

### 2. Optional: Add your own rules (keywords or plain English)

Only add rules if you want extra guardrails for your employer, clients, or personal preferences:

```bash
# Block a client name or codename everywhere
git-scan patterns add project-falcon --pattern 'Project Falcon' --category customer

# Context-aware rule: allow public SDK mentions, flag implying you work there
git-scan patterns add employer --pattern 'Acme' --word-boundary --category employer \
  --match judgment \
  --specifics "Flag if text implies I work at Acme; OK when naming Acme public products/SDKs."

# Plain-English AI-only rule (no regex needed)
git-scan patterns add my-address \
  --specifics "my street address or neighborhood, in any form" --category address
```

When a context-aware (`judgment`) rule matches something safe — like *"Built with the Acme Cloud SDK"* — `git-scan` pauses so you can inspect it, then run `git-scan ack` and commit cleanly.

**Share rules with your team?** Add `--project` to any command to save the rule to `./git-scan.yaml` in the repo so every teammate gets it on clone.

---

## Common Tweaks

```bash
# Review a PR body alongside your commits (push won't re-review already-reviewed commits)
git-scan review --publish pr-body.md

# Choose which AI CLI runs reviews (or point to a custom binary path)
git-scan config review-runner claude
git-scan config review-runner agy --path /path/to/cli

# Change push review behavior: auto (default), manual, or off
git-scan config require-review manual

# Inspect your active config and hooks
git-scan config path
git-scan hook status
```

**Try a 5-second test in a throwaway repo:**

```bash
(cd "$(mktemp -d)" && git init -q && echo 'token = "ghp_'$(printf 'a%.0s' {1..36})'"' > a.txt && git add a.txt && git-scan run)
```

---

## Using with a Coding Agent

Install [`skills/safe-commit/`](skills/safe-commit/SKILL.md) once so your coding agent stages files by name, runs `git-scan review` (including PR text), brings every finding to you, and never bypasses hooks:

| Agent | Install (from a clone of this repo) |
|---|---|
| Claude Code | `ln -s "$PWD/skills/safe-commit" ~/.claude/skills/safe-commit` |
| Claude desktop / app | `cd skills && zip -r ../safe-commit.skill safe-commit` and open in the app |
| Antigravity CLI (`agy`) | `ln -s "$PWD/skills/safe-commit" ~/.gemini/config/skills/safe-commit` |
| Gemini CLI | `gemini skills link "$PWD/skills/safe-commit"` |

---

## Documentation

| Guide | What's inside |
|---|---|
| [Configuration](docs/configuration.md) | Config layers, built-in & derived checks, `block` / `judgment` / `warn` / `ignore`, groups, trusted repos |
| [Privacy review](docs/privacy-review.md) | `auto` / `manual` / `off` modes, runner setup & `--path`, `review show` / `review ack`, relaxed private-repo reviews |
| [Hooks & CLI usage](docs/hooks.md) | Hook levels (`--commit-only`, `--local`, `--require-user-config`), push gate, `git-scan run` flags, full check table |
| [Git identity rules](docs/git-identity.md) | Optional per-remote author/committer email enforcement for multi-identity laptops |
| [MCP server](docs/MCP.md) | Optional stdio MCP server (`git-scan-mcp`) exposing `scan_repo`, `hook_status`, and `list_steps` |
| [Contributing](CONTRIBUTING.md) | Architecture, scanning model, testing conventions, and release process |
