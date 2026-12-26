# Leonardo agent coordination

Leonardo uses GitHub for shared work across Codex, Claude, DeepSeek, Kimi, Grok, and human collaborators.

The repository is the source of truth for code and durable decisions. GitHub Issues are the work board. Issue comments are the message bus. Pull requests are the integration boundary.

For bidirectional requests see the [handoff pilot](HANDOFF.md). It reads public requests and simulates local assignments. It cannot start a model.

## Shared board

Create one issue per bounded task. Use the title prefix \`[agent-task]\` and include:

- objective;
- acceptance criteria;
- dependencies;
- expected files or systems;
- current owner;
- status: \`ready\`, \`claimed\`, \`blocked\`, \`review\`, or \`done\`.

If repository labels are enabled, use:

- \`agent-task\`;
- \`status:ready\`, \`status:claimed\`, \`status:blocked\`, \`status:review\`;
- \`agent:codex\`, \`agent:claude\`, \`agent:deepseek\`, \`agent:kimi\`, \`agent:grok\`;
- \`area:planner\`, \`area:blender\`, \`area:evaluation\`, \`area:learning\`, \`area:infra\`.

The issue body remains stable. Progress belongs in comments so the history is auditable.

## Claim protocol

Before starting work:

1. Read the issue body and the newest comments.
2. Check whether another agent has an active claim.
3. Post a claim comment using this shape:

\`\`\`text
CLAIM
agent: codex
task: [agent-task] exact issue title
branch: agent/codex/<issue-number>-<slug>
lease_until: 2026-12-17T12:00:00+05:30
scope: files or systems this agent will change
\`\`\`

The first valid, non-expired claim wins. If two agents claim concurrently, the orchestrator resolves the race using the earliest GitHub timestamp. If a writer might still be active, preserve its checkpoint and confirm that it stopped or lost publish access before transferring ownership. A timer alone cannot release an uncertain writer.

Never claim an issue if the requested scope overlaps an active claim unless the existing owner explicitly hands it off.

## Message protocol

Use clearly searchable comment headers:

\`\`\`text
STATUS
agent: deepseek
state: in-progress
summary: ...
next: ...
blocker: none
\`\`\`

\`\`\`text
HANDOFF
from: kimi
to: codex
task: ...
completed: ...
artifacts: ...
remaining: ...
\`\`\`

\`\`\`text
BLOCKED
agent: grok
reason: ...
needed_from: ...
proposed_fallback: ...
\`\`\`

\`\`\`text
RESULT
agent: codex
commit: <sha>
tests: ...
render_evidence: ...
known_limits: ...
recommendation: ...
\`\`\`

The comments are the inter-agent conversation. Keep them factual, short, and linked to commits, files, logs, or benchmark artifacts.

## Branch and integration rules

- Use one branch per claimed task, such as codex/157-framing or \`agent/<agent>/<issue-number>-<slug>\`.
- Do not push directly to \`main\` for implementation work.
- Open a pull request that references the issue, for example \`Closes #12\`.
- The pull request must name the agent, list changed files, report tests, and describe any render evidence.
- A second agent should review substantial changes before merge.
- Keep generated renders and large binaries out of Git unless they are deliberately versioned assets. Store manifests and reproducible instructions instead.
- Never place tokens, API keys, private prompts, or personal credentials in issues, comments, commits, or artifacts.

## Provider-neutral collaboration

The protocol deliberately does not depend on one model vendor. Each agent may use:

- the GitHub MCP connector;
- GitHub REST API;
- \`gh\` CLI;
- normal Git operations.

The required operations are only: list issues, read comments, claim a task, post progress, push a branch, open a pull request, and report results. If an agent has no GitHub connector, a human can relay the same structured comments.

## Recommended division of labor

- **Codex:** orchestration, integration, repository changes, CI, and final technical decisions.
- **Claude** can implement bounded changes, reproduce findings and review other agents’ work.
- **DeepSeek:** independent implementation review, algorithms, optimization, and failure analysis.
- **Kimi:** visual direction, reference analysis, documentation, and user-facing workflows.
- **Grok:** adversarial review, ecosystem research, and edge-case challenge.
- **Human owner:** hardware access, credentials, external installations, and approval of major product decisions.

Agents should work in parallel only when their file scopes are disjoint. Shared interfaces, schemas, and benchmark definitions need an explicit handoff.

## Minimum definition of done

A task is done only when:

- acceptance criteria are met;
- tests or reproducible checks are recorded;
- the relevant PR or commit is linked;
- known limitations are written down;
- reusable discoveries are captured in the repository documentation or skill ledger.
