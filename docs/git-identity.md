# Git identity rules

Optional. Ensures the commit's author email (and, for commits already made, every author and committer email) is one you have explicitly allowed for the target remote. Nothing is inferred and no network call is made.

## Why this exists when git already has `user.email`

Git's config answers *"which address do I use here"*; it cannot say *"this address must never be used there"*. If you use a single GitHub account and one email everywhere, skip this section.

Identity rules earn their keep when you juggle multiple identities (a personal account, an employer host, and a client organization): every new clone inherits your global `user.email`, and nothing stops a commit under the wrong address until it's already in history. A rule turns that mistake into a refused commit.

## Commands

```bash
git-scan identity allow github.com/octo-dev   '*+octo-dev@users.noreply.github.com'
git-scan identity allow github.com/octo-tools '*+octo-dev@users.noreply.github.com'
git-scan identity allow git.corp.example      '*@corp.example'
git-scan identity allow github.com/acme-corp  you@example.org
git-scan identity list
git-scan identity remove github.com/acme-corp [you@example.org]
```

## How a commit is judged

1. A repository-level `user.email` is trusted.
2. Otherwise the remote is normalized to `host/owner/repo` and matched segment by segment (`github.com/octo` covers `github.com/octo/*`, never `github.com/october/*`). `*` in an email rule matches any substring.
3. If no rule matches the remote, the check is **skipped** — a fresh install enforces nothing until you add rules.

Repositories with no remote (or a filesystem-path remote) pass.

## Example setups

**Personal machine** (one GitHub account + orgs):
```bash
git-scan identity allow github.com/octo-dev   '*+octo-dev@users.noreply.github.com'
git-scan identity allow github.com/octo-tools '*+octo-dev@users.noreply.github.com'
```

**Work laptop** (employer host + personal GitHub + client org):
```bash
git-scan identity allow git.corp.example     '*@corp.example'
git-scan identity allow github.com/octo-dev  '*+octo-dev@users.noreply.github.com'
git-scan identity allow github.com/acme-corp you@example.org
```
