# The privacy review

Regexes catch secret formats and the strings you listed. They cannot tell a colleague's name in a commit message from a word, candid criticism of a customer team from a technical note, internal staffing or margin commentary from documentation, or an employer from a vendor. By default (`git-scan config require-review auto`), `git push` automatically runs an isolated AI privacy review for any unpushed commits not yet reviewed. You can also invoke `git-scan review` directly (for PR text, relaxed private-repo reviews, or commit ranges) — already-reviewed commits are skipped on push:

```bash
git-scan review                        # the unpushed commits of this branch
git-scan review --publish pr-body.md   # plus pull-request text published beside the push
git-scan review --range A..B           # commits already made
git-scan review --publish comment.md   # text alone: a PR body edited after push, comment, or issue
git-scan review --relaxed              # a relaxed review, for an eligible private clone
git-scan review show SHA               # saved findings for a flagged commit
git-scan review ack SHA                # accept a flagged commit's findings when all are judgment calls
```

Control how `git push` handles reviews with one setting:

```bash
git-scan config require-review auto     # default: run review automatically on git push
git-scan config require-review manual   # fail fast on git push until 'git-scan review' has passed
git-scan config require-review off      # deterministic scan only (no AI review gate on push)
```

---

## How it works

1. `git-scan` computes the outgoing commits and builds one prompt per batch from its packaged review instructions, every active entry of the merged configuration (`pattern`, `specifics`, `match`), your `notes`, each commit's message and patch, and any `--publish` text.
2. It invokes a headless agent CLI with **no tools** and **no user session context**, so the prompt is the reviewer's entire world and nothing on the machine can steer it.
3. The JSON response is validated against a strict schema. Every commit in a clean batch is recorded locally as `reviewed`.
4. Findings are printed with value, location, and reason. Flagged commits are not recorded; clean commits in the same batch are recorded if every finding pins to a specific commit.

```text
  [FAIL] Privacy review (public; 2 commit(s); 2 finding(s))
         3f9c2a1b7d0e:contacts.txt:1 [names] Jane Doe
         3f9c2a1b7d0e:message [contextual] ask Dana about the deploy
FAILED: fix the content in those commits and review again; nothing was recorded for them
```

### Rules the reviewer keeps

- **Every finding says why.** Its note names the entry it matched and the reason. Unsure means report a finding — never silently pass.
- **Reviewer failures fail closed.** A missing runner, non-zero exit, timeout, or invalid JSON records nothing and reports the runner error.
- **Bound to your config.** git-scan applies each entry's `match` (or `relaxed` value in a relaxed review), never the reviewer's own severity label.
- **Reviewed commits are skipped on rerun.** A rewritten commit gets a new SHA and is reviewed fresh.
- **Honours commit-time `git-scan ack`.** Acknowledged matches on judgment entries are passed beside the commit so the reviewer can honour them without re-flagging.
- **Saved findings & `review ack`.** Flagged commits save their findings in local git metadata (never pushed). Inspect with `git-scan review show <sha>`, and if every finding is a judgment call that is fine in context, accept with `git-scan review ack <sha>`. Findings on `block` entries cannot be acknowledged — fix the content.

- **Approved deletions are withheld.** The text of deleted lines you approved with [`git-scan approve-deletions`](hooks.md#approving-a-deletion) is not sent to the reviewer.

---

## Configuring the runner

By default, `git-scan` uses the first supported headless agent CLI found on `PATH` (`claude` or `agy`), running on that CLI's existing login — no separate API key needed.

```bash
# Use a known preset on PATH:
git-scan config review-runner claude
git-scan config review-runner agy

# Point a known preset at a binary not on PATH (or under another name):
git-scan config review-runner agy --path /custom/path/to/cli

# Or name any custom command that reads a prompt on stdin and prints result JSON:
git-scan config review-runner "my-reviewer --json"

# Optional model & timeout overrides:
git-scan config review-model MODEL       # passed as --model
git-scan config review-timeout 900       # seconds per batch (default 600)
```

For machines that switch between environments, `review.runner` in YAML also accepts a fallback list (the first entry found on `PATH` wins):

```yaml
review:
  runner:
    - agy
    - preset: agy
      command: /custom/path/to/cli
```

Large pushes are reviewed in batches (`review.batch_bytes`, default `200000` bytes for stdin runners and `80000` bytes for `-p` argument runners to stay safely under OS single-argument limits).

---

## Relaxed review

A relaxed review is for a **private personal repository** where your own name, email, login, or home paths belong in the content. In a relaxed review, each entry's `relaxed` value applies instead of `match`:

- Secrets, credentials, tokens, financial identifiers, and `.env` values still **block**.
- Personal identity entries, home paths, trackers, and people become **notes (`warn`)** or **ignored**.
- Personal framing, process history, confidential business, and sensitive commentary entries are **ignored**.

In an eligible clone whose host reports it private, the commit hooks also apply each entry's `relaxed` value (caching the host's answer for a day) and print:

```text
  relaxed: private repo (verified private by github.com); each entry's relaxed value applies
```

```bash
git-scan relax                 # once per clone: verify private and mark eligible
git-scan review --relaxed      # run a relaxed review (re-verifies private with host)
git-scan review                # always public unless --relaxed is passed
git-scan relax --remove        # revoke eligibility
```

### Hosts & custom providers

`github.com` is built in (verified via `gh api repos/OWNER/REPO --jq .visibility`). Register additional hosts in your global git config:

```bash
git-scan hosts list
git-scan hosts add github git.corp.example                      # GitHub Enterprise
git-scan hosts add other  git.internal.example --allow-relaxed  # you vouch for this host
git-scan hosts remove git.internal.example
```

Custom git server providers can register a `git_scan.host_providers` Python entry point naming a `HostProvider` subclass.

### Public-prospective repositories

A private repository that may become public later can permanently disable relaxed reviews in its own `git-scan.yaml`:

```bash
git-scan config public-prospective on --project
```

Any layer can declare it; none can lift it.
