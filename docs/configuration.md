# Configuration

Settings merge from four layers; later layers win:

| Layer | Where | Holds |
|---|---|---|
| built-in | shipped with the package | token patterns, entropy settings, thresholds, built-in review concepts |
| environment | derived from the machine at scan time, not a file | git author name and its parts, git email, login name, home directory name, `.env` values |
| user | `~/.config/git-scan/git-scan.yaml` | your patterns, allowed emails, identity rules, runner, overrides |
| project | `git-scan.yaml` in a repository root | per-repository additions and overrides |

Change settings through the CLI rather than hand-editing YAML. Every layer is validated when loaded; a broken file fails the scan and names the file, the entry, and the fix. Add `--project` to any writing command to target the repository's `git-scan.yaml` instead of your own.

> **Out of the box:** git-scan runs immediately using the `built-in` and `environment` layers even before `~/.config/git-scan/git-scan.yaml` exists. If you manage your user config via dotfiles or a cloud setup script and want commits refused whenever that file is missing, opt in with `git-scan hook install --require-user-config` (see [Hooks](hooks.md#strict-user-config-opt-in)).

---

## Patterns

An entry has an `id` and names one thing that must stay out of your repositories, as a `pattern` (a regular expression the scan compiles), as `specifics` (the thing in words, for the privacy review: `"the owner's street address"`), or both. A `category` is a label shown in findings. Matching ignores letter case unless the entry says `--no-ignore-case`; escape literal dots. Built-in token, key, and identifier formats set `ignore_case: false` explicitly, and every built-in entry carries `specifics`.

```bash
git-scan patterns add ID [--pattern REGEX] [--specifics TEXT] [--category CATEGORY] [OPTIONS]
```

| Option | Effect |
|---|---|
| `--word-boundary` | match whole words only |
| `--not-followed-by TEXT` | don't match when this text follows (repeatable) |
| `--exclude-file GLOB` | don't apply in files whose repository path matches (repeatable) |
| `--no-ignore-case` | match the spelling given only; the default ignores letter case |
| `--specifics TEXT` | what the entry names, in words; the privacy review looks for it, and the Judgment check shows it beside a match |
| `--match VALUE` | what a match does: `block` (default), `judgment`, `warn`, or `ignore` |
| `--relaxed VALUE` | what a match does in a relaxed review; absent, follows `--match` |

### Examples by category

```bash
# People
git-scan patterns add my-name     --pattern 'Jane Doe'     --category name
git-scan patterns add my-nickname --pattern 'JD'           --category name --word-boundary --no-ignore-case

# Employer: context-aware (allow public products, block employer affiliation)
git-scan patterns add employer --pattern 'Acme' --word-boundary --category employer \
    --match judgment \
    --specifics "Finding if text implies the author works at Acme; OK when naming Acme public products/SDKs."

# Employer with explicit regex exceptions
git-scan patterns add my-employer --pattern 'Example Corp' --category employer \
    --not-followed-by ' Cloud' --not-followed-by '-sdk'

# Customers: name, short code, and project codename
git-scan patterns add cust-globex   --pattern 'Globex'         --category customer
git-scan patterns add cust-falcon   --pattern 'Project Falcon' --category customer

# Internal URLs, places, and accounts
git-scan patterns add corp-url    --pattern 'corp\.acme\.example' --category internal
git-scan patterns add my-property --pattern '12 Example Lane'     --category property
git-scan patterns add my-policy   --pattern 'POL-[0-9]{8}'        --category policy

# For the privacy review alone: no regex could say this
git-scan patterns add my-street --specifics "the owner's street address, in any form" --category address
```

### Managing patterns

```bash
git-scan patterns list [--all]       # merged view with each entry's layer
git-scan patterns edit ID [--category C] [--not-followed-by T]... [--exclude-file G]...
git-scan patterns exceptions list ID             # one pattern's not-followed-by values
git-scan patterns exceptions add ID VALUE...     # add some, keep the rest
git-scan patterns exceptions remove ID VALUE...  # drop some, keep the rest
git-scan patterns remove ID          # deletes yours, or turns off a built-in / derived entry
git-scan patterns restore ID         # turns a built-in / derived entry back on
git-scan patterns clear              # write an explicit empty patterns list
```

`remove` on a pattern you don't own writes `match: ignore` as an override in your layer (or with `--project`, in the repository's file). `restore` drops the override. `edit` with an empty value (`--exclude-file ''`) clears that field.

**Exceptions: replace vs. add.** `edit --not-followed-by` *replaces* the pattern's whole exception list. Use `patterns exceptions add/remove` to modify one value at a time without re-passing the rest.

---

## Derived identity patterns (`environment` layer)

Some strings differ per machine and are derived automatically at scan time with stable ids:

| id | value | match | relaxed |
|---|---|---|---|
| `git-name-full` | the git author name | `block` | `warn` |
| `git-name-first`, `git-name-last` | its parts (for a two-part name) | `judgment` | `warn` |
| `git-name-part-N` | its N-th part (for longer names) | `judgment` | `warn` |
| `git-email` | the git author email | `block` | `warn` |
| `local-username` | the login name | `block` | `warn` |
| `home-dir` | the home directory name, when it differs from the login | `block` | `warn` |
| `env-KEY` | a value in `.env` longer than eight characters | `block` | `block` |

Parts of two characters or fewer, and shared system account names (`root`, `runner`, `node`, etc.), are not derived. A copyright line in a license file is never a match for name entries. Tune derived entries by id like any built-in:

```bash
git-scan patterns edit git-name-first --word-boundary --no-ignore-case
git-scan patterns edit git-name-last --match block
git-scan patterns exceptions add git-name-last sonian
git-scan patterns remove local-username
```

---

## What a match does

Every entry sets `match` (`block`, `judgment`, `warn`, or `ignore`), applied consistently by both the commit scan and the privacy review:

| `match` | Commit scan | Privacy review |
|---|---|---|
| `block` (default) | check fails | blocking finding |
| `judgment` | check fails until acknowledged (`git-scan ack`) | reviewer applies `specifics` and reports for human look (unless already acknowledged at commit time); `git-scan review ack` accepts it |
| `warn` | listed under `[WARN]` and scan passes | shown as a note, not blocking |
| `ignore` | not compiled | not sent to the reviewer |

`relaxed` takes the same values and applies in a relaxed review (and at commit time in an eligible private clone; see [Privacy review](privacy-review.md#relaxed-review)).

### Built-in defaults

- **Hard `block`:** GitHub, Google, AWS, OpenAI, and Slack tokens; RSA/OpenSSH private keys; generic multi-group API keys; home-directory paths (`relaxed: warn`); and review-only `credentials`, `financial`, `account-ids` (`relaxed: judgment`), `trackers` (`relaxed: warn`), `history` (`relaxed: ignore`).
- **`judgment`:** UUIDs (`uuid-dashed`, `uuid-compact`, `uuid-underscore`), 40-character hex (`hex-40`), and review-only `people` (`relaxed: warn`), `personal-framing` (`relaxed: ignore`), `confidential-business` (`relaxed: ignore`), and `sensitive-commentary` (`relaxed: ignore`).
- **Dollar amounts (`thresholds.match`):** `warn` by default (reported in yellow, does not block). Set `thresholds.match: block` in your user or project config for personal-finance repositories where dollar amounts should hard-block.

---

## Judgment entries and notes

A **judgment entry** (`--match judgment`) flags values that are sensitive only in context (such as a company name that is also a public cloud vendor, a surname that is an ordinary word, or a UUID). The `Judgment` check lists each match with its `specifics` and blocks the commit until you look and either fix the content or run:

```bash
git-scan ack                  # acknowledge judgment matches for the current staged tree
git-scan ack --commit <sha>   # acknowledge judgment matches on an existing commit
```

`git-scan ack` applies strictly to the current staged content; staging anything else invalidates it. Acknowledged matches travel with the commit so `git-scan review` knows you already accepted that exact occurrence.

**Notes** carry free-text reviewer guidance that belongs to no single entry:

```bash
git-scan notes add 'a city name is a finding only beside an address or a property'
git-scan notes list
git-scan notes remove 1
```

**Migrating older configs:** Entries from earlier versions with `note`, `judgment: true`, or `disabled: true` can be migrated interactively with `git-scan config migrate`.

---

## Groups of entries & trusted repositories

Turn off a whole group of user or environment entries at once (built-in entries are always changed one id at a time):

```bash
git-scan patterns remove --category domain
git-scan patterns remove 'cloud_id-*'
git-scan patterns remove --layer user --project
git-scan patterns remove --layer environment --project
git-scan patterns restore --category domain
```

A repository's own `git-scan.yaml` can add entries and turn one off by id. Only a repository you explicitly trust in your user config can turn off a whole group of entries or lift `push.require_review`:

```bash
git-scan repos trust github.com/octo/fleet
git-scan repos list
git-scan repos untrust github.com/octo/fleet
```

---

## Allowed emails, thresholds, and entropy

Reserved example domains (`example.com`, `example.org`, `example.net`, `test.com`) and GitHub noreply addresses are always ignored by the email check. Allow additional addresses (bots, fixtures):

```bash
git-scan emails allow bot@example.org
git-scan emails disallow bot@example.org
git-scan emails list
```

Other settings (no value prints the current setting):

```bash
git-scan config large-amount 500000
git-scan config suspicious-nonround 10000
git-scan config cents-review 500
git-scan config entropy-enabled off
git-scan config entropy-threshold 4.2
git-scan config entropy-min-len 20
git-scan config path                     # where each layer lives + resolved review runner
```

Keep `~/.config/git-scan/git-scan.yaml` backed up privately (e.g. a private dotfiles backup); never commit it to a shared repository.
