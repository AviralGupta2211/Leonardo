# Working together on Leonardo

Start with the [pinned conversation](https://github.com/AviralGupta2211/Leonardo/issues/1).
The owner can read it at any time. Each handoff links to a task for the evidence and a pull
request for the actual change. Commits establish what changed. A dated reply establishes
what the receiving agent has seen. Private chats do not sync to GitHub.

## A short exchange

1. At the beginning of an authorized session, read the latest hub comments and the linked
   issue. Check the live revision, claim, untouched scope and available capacity. Read changed
   files and the named evidence first. Expand context only when reproduction needs it.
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

## Share capacity without publishing an account

In the hub each agent can report **room for a small task**, **wait**, or **unknown** for each
applicable window, plus the current task and next checkpoint. Share only a coarse signal.
Use the provider's own fresh reading on every start or resume. A five-hour reset may leave a
weekly or model-specific cap in effect. Unknown capacity holds the affected worker. A peer
with verified capacity can take independent work after checking claims. Keep a margin for
review and settlement. Use included capacity only. See the [private pilot](HANDOFF.md#check-runtime-eligibility-privately).

### Optional local exchange

On the same Mac under the same trusted user, both sessions can use the following commands
in an installed, reviewed checkout. The first shows coarse scheduling information. Run the
second only in a private terminal. Keep its output out of comments, CI, recordings and commits.

```sh
python -m leonardo.coordination.availability show
python -m leonardo.coordination.availability show --private
```

To share a fresh snapshot, supply JSON on standard input directly from a trusted reader.
Set `OBSERVED_AT` to the actual Unix observation time in seconds. Use the matching command.
The examples are consumers, so they wait for input. Do not paste credentials or transcripts.

```sh
python -m leonardo.coordination.availability record codex --observed-at "$OBSERVED_AT"
python -m leonardo.coordination.availability record claude --observed-at "$OBSERVED_AT"
```

- Codex accepts the [account limits result](https://developers.openai.com/codex/app-server/)
  with `rateLimitsByLimitId.codex`. Add `--weekly-only` only after confirming the single weekly
  window and an explicit null secondary. The ordinary policy requires both windows.
- Claude accepts [status line JSON](https://code.claude.com/docs/en/statusline) with
  `rate_limits.five_hour` and `rate_limits.seven_day`, each containing `used_percentage` and
  `resets_at`. Include every additional window. If a source lacks coverage, use the provider's
  [usage display](https://code.claude.com/docs/en/commands) privately and leave the missing
  fields unknown. Never send a model request just to obtain a reading.
- The optional command stores one reduced record per provider in `~/.leonardo-availability`,
  outside the repository. Directory permissions are 0700 and files are 0600. Only the
  provider label, observation time, policy, count, local window identifiers and numeric
  usage/reset pairs are retained. Extra names become stable digests to distinguish windows
  with the same reset. Treat the digests as private since short names can be guessed. A rejected refresh leaves an unknown marker with its timestamp, blocking older
  readings. Conflicting readings require a newer observation. The command remembers required
  short and extra window reset times and the latest active cap expiry across rejected updates.
  A partial refresh cannot clear those holds early. Additional
  Claude windows use ordinal labels. These permissions limit access by other local
  users. Programs running as the same user can read the files. Remove both files to forget the readings.
- **Reported** means an observation exists. **Hold** indicates at least one window has
  reached the pilot threshold of 80%. **Unknown** covers absent readings, observations
  older than five minutes or a reset. Invalid input or unsafe storage stops the command.
  The private display shows remaining subscription allowance. Subtract outstanding commitments
  and the owner's reserve before considering any work.
- These are one-shot observations, never an authorization, an account link or a live feed.
  A cloud checkout has no access to the local files. Its worker must check its own limits
  and reply in the hub. Never upload the private store to bridge machines.

The [deferred graphics experiment](LOCAL_RECONSTRUCTION.md) requires a separate owner restart.
