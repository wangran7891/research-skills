# Worktree and artifact index

Updated: [timestamp and timezone]. Verify paths and preserve old versions. This is a logical file index unless an existing Git worktree is actually present.

|Relative path|Version|Purpose|Source / task|Status|Validation / supersession|
|---|---|---|---|---|---|

Only index final curated project artifacts; temporary scripts and logs live in WORKSPACE.json external work root. Source archive references use `work:...`.

Use current, draft, hold, archived or superseded labels. Do not duplicate large raw files; link existing versions and documented sources.
