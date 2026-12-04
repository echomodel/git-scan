# git-scan

**Two layers of protection before code leaves your machine:** instant deterministic scanning on every `git commit`, plus an isolated AI privacy review before every `git push`.

Regexes catch leaked tokens, local paths, and configured keywords in milliseconds. The AI reviewer catches what no regex can: a colleague's name in a commit message, candid criticism of a customer team, internal staffing or margin commentary, or an employer reference hiding in plain prose. Works out of the box with zero YAML setup.

---

## See How It Works

### 1. Out of the box — zero custom config

You haven't configured a single personal pattern yet. You're about to commit and push a helper repo.

**Caught instantly at `git commit` (~30ms, offline, no LLM):**
You stage `scripts/export.py` with a hardcoded token and a secret copied out of your local `.env`:
```python
TOKEN = "ghp_example_token_not_real_1234"
DB_PASSWORD = "<copied-from-local-dotenv>"
```
```text
$ git commit -m "Add export script"
  [FAIL] Patterns (0 personal, 14 built-in, 5 environment; 1 files)
         scripts/export.py:1 [token] ghp_****
         scripts/export.py:2 [env] <copied-from-local-dotenv>
FAILED: 1 check(s) found issues
```

**Caught before `git push` by the AI reviewer (nuance no regex can catch):**
You remove the token and `.env` secret — `git commit` passes. But your commit also includes `docs/example-update.md`:
```markdown
## Weekly Status
- Milestone 2 slipped two weeks: the client's security team still hasn't cleared
  their IAM backlog, and Jordan is rolling off Friday with no backfill confirmed.
- Margin gets tight if this pushes into Q3.
```
No secret, no SSN, no hardcoded client name — deterministic checks see nothing wrong. When you push, `git-scan` automatically runs an isolated, zero-tool AI privacy review over the unpushed commits (or run `git-scan review --publish pr-body.md` beforehand to review PR text too):
```text
$ git push origin HEAD
git-scan: 1 unreviewed commit(s); running privacy review...
  [FAIL] Privacy review (public; 1 commit(s); 2 finding(s))
         a1b2c3d4e5f6:docs/example-update.md:2 [commentary] "the client's security team still hasn't cleared their IAM backlog, and Jordan is rolling off Friday" (sensitive-commentary: candid criticism of a customer team and internal staffing turnover)
         a1b2c3d4e5f6:docs/example-update.md:4 [confidential] "Margin gets tight if this pushes into Q3" (confidential-business: internal commercial/margin commentary)
FAILED: fix the content in those commits and review again; nothing was recorded for them
```

### 2. Context-aware company & customer guardrails

Say you work at **Acme Cloud** and advise a client (**Globex**, codename **Project Falcon**). You want to mention Acme's public SDK freely in open-source repos, while blocking anything that reveals you work there, mentions a client, or links internal tools.

**Add three rules:**
```bash
# Context-aware: public product mentions OK; implying you work there = blocked
git-scan patterns add employer --pattern 'Acme' --word-boundary --category employer \
  --match judgment \
  --specifics "Finding if text implies the author works at Acme; OK when naming Acme public products/SDKs."

# Hard-block client names & codenames
git-scan patterns add cust-globex --pattern 'Globex'         --category customer
git-scan patterns add cust-falcon --pattern 'Project Falcon' --category customer

# Hard-block internal company URLs
git-scan patterns add corp-url    --pattern 'corp\.acme\.example' --category internal
```

**Now suppose you stage `README.md` with three lines:**
```markdown
1: Built with the Acme Cloud SDK for fast batch imports.
2: Validated against the Project Falcon staging cluster.
3: See internal runbook: https://wiki.corp.acme.example/ops/imports
```

```text
$ git commit -m "Document batch import setup"
  [FAIL] Patterns (3 personal, 14 built-in, 4 environment; 1 files)
         README.md:2 [customer] Project Falcon
         README.md:3 [internal] corp.acme.example
  [FAIL] Judgment (6 entries; 1 match(es), not acknowledged)
         Each match below is a judgment call, not a finding. Look at every one;
         fix the content, or if all of them are fine, acknowledge them with:
           git-scan ack
         README.md:1 [employer] Acme
             employer: Finding if text implies the author works at Acme; OK when naming Acme public products/SDKs.
```

- **Lines 2 & 3 are hard-blocked** — remove the client codename and internal wiki URL.
- **Line 1 (`Acme Cloud SDK`) is a judgment call** — it names a public product, so after fixing lines 2–3 you run `git-scan ack` and commit cleanly.
- If a later commit message or PR body paraphrases a leak (*"built for our logistics client from Q2; ask my manager on Acme's internal Slack"*), **`git-scan review` still catches it** because it reads every entry's `specifics` and understands context.

---

## 60-Second Quickstart

Requires Python 3.11+ and git. For the AI privacy review, have the `claude` or `agy` CLI installed and signed in (no separate API key needed).

```bash
# 1. Install the CLI (or: uv tool install git+https://github.com/echomodel/git-scan.git)
pipx install git+https://github.com/echomodel/git-scan.git

# 2. Install hooks once per machine (commit scan + push gate + auto AI review)
git-scan hook install

# 3. Work as usual — scan on commit, auto-review on push
git commit -m "Add feature"
git push origin HEAD                     # runs AI privacy review automatically
# (Or review PR text too beforehand: git-scan review --publish pr-body.md)
```

Prefer to run `git-scan review` manually before pushing, or disable the AI review gate? Run `git-scan config require-review manual` or `git-scan config require-review off` (or install with `git-scan hook install --commit-only`).

**Try it right now in a throwaway repo:**
```bash
(cd "$(mktemp -d)" && git init -q && echo 'token = "ghp_'$(printf 'a%.0s' {1..36})'"' > a.txt && git add a.txt && git-scan run)
```

---

## Make It Yours

Out of the box, `git-scan` already checks tokens/keys, high-entropy strings, emails, SSN/EIN, Drive IDs, home paths, your derived git name/email/login/home dir/`.env` values, and built-in AI review concepts (`credentials`, `financial`, `account-ids`, `people`, `trackers`, `personal-framing`, `history`, `confidential-business`, `sensitive-commentary`).

Add your own deterministic patterns **or plain-English AI-only rules** (omit `--pattern` and pass `--specifics` so `git-scan review` catches nuance no regex could express):

```bash
# Deterministic keyword/regex rule:
git-scan patterns add my-employer --pattern 'Acme' --word-boundary --category employer

# Plain-English AI-only rules (no regex — evaluated by git-scan review):
git-scan patterns add my-address --specifics "my street address or neighborhood, in any form" --category address
git-scan patterns add comp-talk  --specifics "salary, equity, bonus, or compensation discussions" --category confidential --match judgment
git-scan patterns add tone-guard --specifics "venting, sarcasm, or negative remarks about teammates or clients" --category commentary --match judgment

# Runner & status:
git-scan config review-runner agy                          # or: claude
git-scan config review-runner agy --path /custom/path/cli  # custom binary path using agy preset
git-scan config path                                       # show config layers & resolved runner
```

**Sharing rules across a team?** Pass `--project` to any command to write `./git-scan.yaml` in the repository root (e.g. `git-scan patterns add internal-id --pattern 'PROJ-[0-9]+' --project`). Every teammate gets those rules automatically on clone, layered cleanly on top of built-in checks and their own machine config.

### Using with a coding agent (`safe-commit` skill)

Install [`skills/safe-commit/`](skills/safe-commit/SKILL.md) once so your coding agent stages by name, runs `git-scan review` (including PR text), brings every finding to you, and never bypasses hooks:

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
| [Configuration](docs/configuration.md) | Config layers, patterns, derived identity entries, `block` / `judgment` / `warn` / `ignore`, groups, trusted repos, allowed emails, thresholds, entropy |
| [Privacy review](docs/privacy-review.md) | How `git-scan review` works, runner configuration & `--path`, fallback lists, `review show` / `review ack`, relaxed reviews for private repos, hosts |
| [Hooks & CLI usage](docs/hooks.md) | Hook levels (`--commit-only`, `--local`, `--require-user-config`, `--missing-config-help`), push gate, `git-scan run` flags, full check table |
| [Git identity rules](docs/git-identity.md) | Optional per-remote author/committer email enforcement for multi-identity laptops |
| [MCP server](docs/MCP.md) | Optional stdio MCP server (`git-scan-mcp`) exposing `scan_repo`, `hook_status`, and `list_steps` |
| [Contributing](CONTRIBUTING.md) | Architecture, scanning model, testing conventions, and release process |
