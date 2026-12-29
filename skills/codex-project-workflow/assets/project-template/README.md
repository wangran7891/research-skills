# {{PROJECT_NAME}}

## Objective and scope
- Expected outcome: [fill from actual user goal]
- Out of scope: [fill]
- Success/acceptance: [fill measurable criteria]

## Project entrypoints
- [Behavioral rules](AGENTS.md)
- [Task queue](TASKS.md)
- [Current progress](PROGRESS.md)
- [Working-tree and artifact index](WORKTREE.md)
- [Exploration history](HISTORY.md)
- [Decision log](DECISIONS.md)

Keep source data and private process parameters in authorized project locations, documented with relative references. Work conversations execute tasks; this project is the persistent record.

## Separation
`WORKSPACE.json` points to the independent durable exploratory work/archive area. Keep temporary work there. Curated selected files live in `deliverables/`; HISTORY and artifact manifests link to their external provenance.
