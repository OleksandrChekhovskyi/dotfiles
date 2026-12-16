---
name: review-loop
description: Settle a change through repeated reviews by an external reviewer model (by default `hax --preset sol`), fixing the findings worth fixing between rounds. Use only when the user asks for a review loop or review cycle.
---

# Review loop

Each round asks a fresh reviewer for a code review of the change, weighs every finding, fixes the
ones worth fixing, and starts the next round on the updated change. The reviewer finds real bugs,
but it also proposes edge cases, generalizations, and scope the change does not need; the loop
works only if you judge each finding instead of applying it.

## Before the first round

Settle from the user's request, asking only for what it leaves open:

- **Target:** a commit, a range, a branch against its base, or uncommitted changes. Fixes are
  committed onto `HEAD`, so a committed target must be `HEAD` or its ancestor, and the tree clean
  apart from the target's own changes; otherwise ask before starting.
- **Amending:** fixes are amended into the target commits; asking for the loop is permission, over
  any repository rule against history changes. The exception is a commit already on the remote's
  default branch (`git merge-base --is-ancestor <sha> origin/HEAD`, naming the branch when
  `origin/HEAD` is unset), which others may have pulled: ask before rewriting it. Fixes to
  uncommitted changes stay uncommitted.
- **Reviewer:** `hax --preset sol` unless the user names another preset or command.
- **Focus:** any instruction the user wants every review to carry.
- **Round cap:** 5 unless the user says otherwise.

## Asking for a review

Run the reviewer from the repository root as a new process each round, so it reviews with fresh
context:

```sh
hax --preset sol -p "Do a code review of commit $(git rev-parse --short HEAD)." 2>&1
```

- Name the target, as in `Do a code review of commit <sha>.`, `of commits <base>..<head>`, or `of
  the uncommitted changes`, then add the user's focus and the findings already settled. Name
  commits by SHA, so the request says exactly what was reviewed, and have git produce each one in
  the command itself, as `$(git rev-parse --short HEAD)` or `$(git merge-base main HEAD)`: fixes
  rewrite commits, and a SHA typed from memory can name one that no longer exists, or never did.
  Add nothing else: hax reads the project's `AGENTS.md` and the reviewer reads the change itself,
  so restating conventions, test commands, or what the change does only repeats them or steers
  the review.
- Merge stderr into stdout, as `2>&1` does, so one read holds the answer, any error, and the
  reviewer's session id; where the harness already merges them, `2>&1` changes nothing. The
  merged output is the banner, then the answer, printed all at once when the review ends, then a
  closing line with `--resume=<id>`; an error appears in place of the answer. A nonzero exit
  status or a missing answer means the review did not run, not that it found nothing: fix the
  cause or retry, and never count that round as clean.
- A review can take many minutes, longer than some harnesses let a foreground command run: launch
  it the way your harness handles slow commands, in the background where a foreground call would
  be killed. Until it ends, its output shows only the banner.
- Do not edit files while a review runs. Reviewers build and run tests in the working tree, so
  check `git status` afterwards and remove only what the reviewer left behind.

## Weighing each finding

Check every claim before acting on it: read the code, reproduce the failure, or count the cases in
real data (logs, transcripts, sessions). A reviewer's "verified" is a lead, not proof. When you
cannot tell how the reviewer reached a finding, ask it in its own session, and still start each
round fresh:

```sh
hax --resume=<id> -p "How did you reproduce the second finding?" 2>&1
```

- **Fix now:** a defect the change introduces or makes worse; an error message or result that
  misleads; missing tests for new behavior. When a finding is partly right, fix only that part,
  such as a misleading label rather than logic that is correct.
- **Decline:** an edge case nobody produces that already fails loudly; a limit the existing design
  had all along, such as a race every caller of the code has; a fix that needs new machinery or a
  general layer for one case; work outside the change; a claim the evidence contradicts; style
  that departs from the project's conventions.
- **Pre-existing:** a real problem the change did not cause. Note it for the report and leave it.
- **Ask the user:** anything that changes the design or user-visible behavior, or where the
  trade-off is the user's to make. Stop the loop for it.

Reviewers re-raise declined findings, so from the next round on, list every declined and
pre-existing finding in the prompt, one line each: `Already considered, so do not raise again:
<scenario>, because <reason>.` Name the exact scenario, not the area around it, so the reviewer
still reports other problems there.

## Fixing

- Make the smallest change that resolves the finding, following the project's conventions and style
  documents, with a test that pins the behavior.
- Run the project's checks (build, tests, lint) before moving on.
- Stage only the files the fixes touched.
- Fold the fixes into the target: `git commit --amend` when it is `HEAD`; otherwise
  `git commit -m "fixup! <full sha>"` (`--fixup` writes the subject, which other commits may share)
  and `GIT_SEQUENCE_EDITOR=true git rebase -i --autosquash <oldest target>^`, which keeps the
  branch on its base. Update the commit message when a fix changes what it describes.
- Where that falls short, as when a fix conflicts with later commits, rewrite the history whichever
  way suits. Note the branch tip before any rewrite and report it, so `git reset --hard <tip>`
  restores the original. Rebasing flattens merges, so ask first when the range holds any.
- Never push.

## Stopping

Stop when any of these holds:

- a round has no actionable findings;
- two rounds in a row brought only declined or trivial findings;
- a finding needs the user's decision;
- the round cap is reached, even with findings left: report and ask how to proceed.

## Report

Close with, for each round, its findings and what became of each, with a one-line reason for every
decline; the resulting commits and check results; and the declined and pre-existing items the user
may want to look at.
