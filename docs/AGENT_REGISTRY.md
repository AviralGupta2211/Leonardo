# Leonardo agent registry

This is the initial provider-neutral roster. It describes intended responsibilities, not claims about model quality.

| Agent | Primary role | Good task types | Integration rule |
|---|---|---|---|
| Codex | Orchestrator and integrator | Repository changes, CI, architecture, benchmark harnesses | Owns the final integration decision |
| Claude | Engineering peer | Scene authoring, film tools, implementation and independent replay | Return a scoped branch or verdict. A request confers no release rights |
| DeepSeek | Independent engineering reviewer | Algorithms, code review, optimization, failure analysis | Reports findings in the task issue or PR |
| Kimi | Visual and product collaborator | Reference analysis, visual QA, documentation, UX workflows | Produces explicit acceptance criteria and references |
| Grok | Adversarial reviewer and researcher | Edge cases, ecosystem checks, alternative designs | Challenges assumptions before promotion |
| Human owner | Hardware and authority boundary | Blender/GPU installation, credentials, final approvals | Required for external account or hardware actions |

Every agent must identify itself in claims, status comments, handoffs, and results. No agent may silently overwrite another agent's branch or assume that a prompt grants access to secrets.

The [handoff pilot](HANDOFF.md) evaluates each runtime and location separately. A shared GitHub
login cannot distinguish two agents. Use independent run receipts for attribution. Allocate work
by verified results on comparable tasks as evidence accumulates.
