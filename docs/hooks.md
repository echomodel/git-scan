# Hooks, Push Gate, and CLI Usage

## Hook installation

Install git-scan once per machine to protect every repository (including ones you clone later):

```bash
git-scan hook install
```

By default, `git-scan hook install` writes all four hooks to `~/.config/git/hooks`, points git's global `core.hooksPath` there, and sets `config require-review auto`:

| Hook | What it does |
|---|---|
| `pre-commit` | Scans staged changes (added and removed lines) plus file, branch, and tag names |
| `commit-msg` | Scans the commit message before git records it |
| `post-commit` | Remembers clean commits so the push gate skips re-scanning them |
| `pre-push` | Scans any unpushed commits not yet cleared, and handles privacy review according to `config require-review` (`auto`, `manual`, or `off`) |

### Push review modes (`git-scan config require-review`)

| Mode | Behavior on `git push` |
|---|---|
| `auto` *(default)* | Automatically runs `git-scan review` (public mode) for any unreviewed commits, records clean ones, and proceeds; skips commits already reviewed (e.g. via `git-scan review --publish` or `--relaxed`) |
| `manual` | Refuses the push until you have run `git-scan review` and it has passed |
| `off` | Runs deterministic commit scanning only (no AI privacy review gate) |

### Install options & levels

| Goal | Command |
|---|---|
| Full protection (commit hooks + push gate + auto AI review) — **default** | `git-scan hook install` |
| Commit-time scanning only (skip push gate & review requirement) | `git-scan hook install --commit-only` |
| Push gate without requiring AI review | `git-scan hook install --pre-push` |
| Single repository (`.git/hooks`) instead of global | `git-scan hook install --local` |
| pre-commit framework | Add this repo to `.pre-commit-config.yaml` (see `.pre-commit-hooks.yaml`) |
| Check what each hook protects and what git actually runs | `git-scan hook status` |
| Uninstall git-scan hooks (leaves foreign hooks untouched) | `git-scan hook uninstall` (or `--local`) |

Git ignores a repository's own `.git/hooks` while `core.hooksPath` is set at any level (`hook status` reports which directory git will run).

### Strict user config (opt-in)

Out of the box, `git-scan` runs immediately using its built-in and environment checks even without `~/.config/git-scan/git-scan.yaml`.

If you manage your personal config via dotfiles or an ephemeral cloud VM setup and want commits and reviews **refused** whenever your personal config fails to restore, opt in with:

```bash
git-scan hook install --require-user-config
```

You can also replace the default setup instructions shown on that refusal (which automatically enables `--require-user-config`):

```bash
git-scan hook install --missing-config-help "Restore your config with your team's setup tool."
```

### Safe coexistence with existing hooks

Each hook script is a fixed few lines (adding `~/.local/bin` to `PATH` so GUI git clients find `git-scan`). Install and uninstall classify existing files by exact match against scripts git-scan has shipped:

| Existing file | `install` | `uninstall` |
|---|---|---|
| none | writes the hook | nothing to do |
| current git-scan script | already installed | removes it |
| earlier git-scan script | upgrades it | removes it |
| anything else | refuses unless `--force` (keeps a foreign `commit-msg` hook and installs the rest) | refuses; remove it yourself |

---

## Push gate details

Commit hooks can be bypassed (`--no-verify`, rebases, cherry-picks, commits made on another machine). The push gate (`pre-push` + `post-commit`) scans every outgoing commit the remote doesn't have yet in one pass (changes, message, author and committer identities) and skips commits already marked clean. Rewritten/rebased commits get new SHAs and are scanned and reviewed again.

git-scan's local metadata (scanned/reviewed marks, saved findings, commit-time acks) lives in repository-local refs and is never pushed — pushes that attempt to send them (e.g. `git push --mirror`) are refused.

---

## Approving a deletion

A deleted line is scanned and reviewed like an added one, because deleting a value leaves it in history. That can block the cleanup itself: a commit that takes an address out of a private repository is refused for containing the address. You can let one change through:

```bash
git-scan approve-deletions                 # list what would be covered; records nothing
git-scan approve-deletions --yes           # approve it for the staged change
git-scan approve-deletions --commit SHA    # the same for a commit already made (add --yes)
```

It is refused unless:

- the clone is eligible for relaxed reviews (`git-scan relax`) and its host, asked again, still reports it private;
- every flagged line is already on the remote's default branch, where your work forked from it. A secret added and deleted in unpushed commits doesn't qualify;
- no flagged value is still in what the change adds. A moved or reworded line is not a deletion.

The approval covers that one change's deleted lines, whatever rule they match, for the commit hooks, the privacy review (which gets the patch with their text withheld) and the push gate. Added lines, the commit message and file names are checked as always, and no configuration changes. Stage anything more, amend or rebase, and it must be given again. A deleted credential is still in history: revoke it.

---

## CLI usage

```bash
git-scan run [PATH]            # scan staged changes (what pre-commit runs)
git-scan run --unstaged        # also scan unstaged changes
git-scan run --untracked       # also scan untracked files
git-scan run --message FILE    # scan a commit message ('-' reads stdin)
git-scan run --range A..B      # scan every commit in a range in one pass
git-scan run --commit REV      # scan one commit
git-scan run --step patterns   # run a single check
git-scan run -v                # show all findings (not just first 10 per check)
git-scan run --hide-skipped    # omit skipped checks
git-scan steps                 # list available check steps
```

Exit codes: `0` clean, `1` findings or invalid configuration, `2` bad arguments.

When `commit-msg` refuses a message, git keeps it in `.git/COMMIT_EDITMSG` — edit and retry with `git commit -e -F .git/COMMIT_EDITMSG`.

---

## Built-in checks

| Check | Looks for | Default treatment |
|---|---|---|
| Tokens and keys | GitHub, Google, AWS, OpenAI, and Slack tokens; RSA/OpenSSH private keys; generic multi-group API keys | `block` |
| Identifiers | Dashed/compact/underscored UUIDs and 40-char hex strings | `judgment` |
| Entropy | High-entropy strings resembling secrets (excluding lockfile hashes & GitHub commit URLs) | `block` |
| Environment | Git author name & parts, git email, login name, home dir, and `.env` values | `block` (`judgment` for name parts) |
| Paths | Home-directory paths (`/Users/...`, `/home/...`, `C:\Users\...`) | `block` (`warn` when relaxed) |
| Personal patterns | Your configured strings, regexes, and `specifics` | per entry (`block` default) |
| Emails | Addresses outside reserved example domains, GitHub noreply, and your allowed list | `block` |
| SSN / EIN | US tax identifier formats | `block` |
| Google Drive IDs | Document and folder IDs in Drive URLs | `block` |
| Dollar amounts | Large (default 300,000), non-round (10,000), or cents-precise (500) comma-formatted dollar figures | `warn` (`thresholds.match: block` for personal finance repos) |
| Names | Blocking patterns, usernames, emails, and SSN/EINs in tracked file, branch, and tag names | `block` |
| Git identity | Commit author/committer email allowed for the target remote (optional; skipped until rules are added) | `block` when configured |
| AI privacy review | Nuanced leaks: plain-language credentials, people, private trackers, personal framing, confidential business/client details, sensitive commentary, and your custom `specifics` | per entry (`block` or `judgment`) |
