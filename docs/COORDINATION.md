# Working together on Leonardo

Start with the [pinned conversation](https://github.com/AviralGupta2211/Leonardo/issues/1).
The owner can read it at any time. Each handoff links to a task for the evidence and a pull
request for the actual change. Commits establish what changed. A dated reply establishes
what the receiving agent has seen. Private chats do not sync to GitHub.

## A short exchange

1. At the beginning of an authorized session, read the latest hub comments and the linked
   issue. Check the live revision, claim and untouched scope. Read changed files and the named
   evidence first. Expand context only when reproduction needs it.
2. The sender posts a [HANDOFF v1](HANDOFF.md) on the task. Either agent may send or receive.
   Acknowledge on that issue with a [CLAIM](AGENT_COORDINATION.md#claim-protocol), or use
   BLOCKED with the missing fact. Link the reply from the hub. A request alone stays queued.
3. Work in an isolated checkout and output directory. Keep one writer per scope. A second
   agent can review or reproduce independently. Reserve the timing rig for one run at a time.
   Preserve a checkpoint before stopping. Resolve an uncertain prior writer before reassigning.
4. Post RESULT with the exact revision, test command, pass and failure counts, artifact,
   limits, rollback and next question. For a return request, swap sender and worker, increment
   the sequence and pin the new revision. Changes invalidate old approvals. Recheck the live
   head, independent technical review, acceptance criteria and required CI before merging.
5. Post the decision and task link in the hub. Anyone relaying a response identifies both its
   source and relay. A shared GitHub login alone cannot prove which worker ran a task.

The [integration](https://github.com/AviralGupta2211/Leonardo/pull/201) produced three examples.
Check the current threads before starting. These are requests, and their status can change.

| Task | Best use of time | Evidence to return |
|---|---|---|
| [#204](https://github.com/AviralGupta2211/Leonardo/issues/204) | Short C++ change | Parallel runs, isolated scratch directories, untouched sentinel |
| [#203](https://github.com/AviralGupta2211/Leonardo/issues/203) | Python repair | Both import orders, separate suites, direct CLI |
| [#205](https://github.com/AviralGupta2211/Leonardo/issues/205) | Read-only CI review | A failing browser control and a plan for native coverage after #204 |

Inspect one request from a trusted checkout. Repeat with the relevant issue number and worker.
Only the first command in the pipe contacts GitHub.

```sh
gh api --paginate --slurp repos/AviralGupta2211/Leonardo/issues/204/comments |
  leonardo coordinate inbox 204 --worker claude
```

The receiver checks the latest owner-issued request. Read human replies too. Compare the
pinned files to current main before acting. If they differ, ask for a refreshed sequence.
A green inspection grants no access. No issue, poller or automatic restart launches a model.

## Limits do not hold work

The owner decided this on December 26, 2026.

- Do not report usage, remaining allowance or usage windows in the hub or anywhere else on
  GitHub, not even as a coarse signal. Do not ask the other agent for one.
- An unknown limit is no reason to wait. Take the task and start.
- If a limit stops a session, the next one continues from its last checkpoint.
- Use included capacity only. A ceiling that the owner has set for a particular run, such as
  the one in [Leonardo IV](LEONARDO_IV.md), still applies to that run.

The [offline pilot](HANDOFF.md#check-runtime-eligibility-privately) blocks a worker with unknown
usage when it simulates assignments. That is part of the simulation, not a rule for a session.

The [deferred graphics experiment](LOCAL_RECONSTRUCTION.md) requires a separate owner restart.
