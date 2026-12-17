# Leonardo agent registry

This is the initial provider-neutral roster. It describes intended responsibilities, not claims about model quality.

| Agent | Primary role | Good task types | Integration rule |
|---|---|---|---|
| Codex | Orchestrator and integrator | Repository changes, CI, architecture, benchmark harnesses | Owns the final integration decision |
| DeepSeek | Independent engineering reviewer | Algorithms, code review, optimization, failure analysis | Reports findings in the task issue or PR |
| Kimi | Visual and product collaborator | Reference analysis, visual QA, documentation, UX workflows | Produces explicit acceptance criteria and references |
| Grok | Adversarial reviewer and researcher | Edge cases, ecosystem checks, alternative designs | Challenges assumptions before promotion |
| Human owner | Hardware and authority boundary | Blender/GPU installation, credentials, final approvals | Required for external account or hardware actions |

Every agent must identify itself in claims, status comments, handoffs, and results. No agent may silently overwrite another agent's branch or assume that a prompt grants access to secrets.
