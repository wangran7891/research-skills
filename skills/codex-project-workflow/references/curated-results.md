# Classified results and historical archive

Use the project's actual conventions. A practical human-facing current-results tree is results/layout, results/circuit, results/measurement. These are examples, not a required taxonomy. Each product has a status, source version and digest. One index points at exact current files. Review-only designs are not production-ready; rejected drafts belong in the historical archive, not beside current files.

## Current results
Select what the human will actually open, edit, cite or use: the finished design/report, key data/figures, necessary editable source, concise verification and index. Consolidate related tables; do not publish debug PNGs, generated asset trees, caches, temporary scripts and dozens of routine logs. Prefer an index or link to avoid a second copy of the project. When the user specifically wants physically browsable copies, use an explicit small allowlist and verify each source hash. Check any copied document/HTML's dependencies; keep it standalone or include its minimal required resources. No unrequested proprietary inputs.

## Historical archives
Preserve every meaningful past version and negative exploration as an identifiable, searchable archive entry, with task, version/date, objective, outcome/limitations, supersession and exact origin. Keep archives usable, not exhaustive dumps. Retain the original final or rejected artifact for its defined scope, necessary editable design/source, parameters/configuration or commands needed to reproduce, essential unique raw experimental records, decisive verification and failures, and manifest. A generated script is retained when it is necessary to regenerate/verifiably reproduce; throwaway debug code, duplicate exports, repeated renders, caches and reproducible intermediate files are not automatically part of the durable archive. Store raw data once and link by path/hash instead of duplicating it. Use a compact folder or single tested archive, with a readable index and file/category manifest; record a hash and test reopen/reconstruction or archive CRC. Do not merely collect videos/logs/screenshots without an outcome.

Do not move active versions, break links, reinitialize Git, erase unique evidence or assume a generated file is disposable solely by extension or age. If cleanup of old redundant files is requested, inventory and prove duplicates/reproducibility first; retain essential files and verify archives and links before any authorized cleanup. Ignore unneeded temporary outputs created by the current run where safe, but never silently delete existing originals or history. If deleting or moving existing artifacts would have unclear scope, preserve them and report what needs approval. Current published files remain intact until a new accepted revision supersedes them; use a new version, update pointers and retain the historical version. Avoid creating duplicate copies of the same archive.

## Optional deterministic publication
Create a project-relative JSON plan outside the final results folder. Each entry has source (authoritative project-relative file), target (category-relative new product path), sha256 (verified source bytes), status (accepted or review), and scope (short description of acceptance limits). Use review visibly in the name/folder, and never claim manufacture-ready merely because a file has a valid hash.

Example JSON (replace digest with the actual SHA-256):
    [{"source":"deliverables/T-01/v2/result.pdf",
      "target":"reports/result.pdf",
      "sha256":"<actual 64-character digest>",
      "status":"accepted","scope":"verified document, not hardware signoff"}]

    python scripts/publish_results.py --root PROJECT --destination results/release-v2 --plan PLAN.json --verified

The helper preflights containment, existence, duplicate source/target, digest and publication status; copies only named files into a new categorized directory and checks copied bytes against original. It cannot decide technical acceptability. If the destination exists, choose a new version, never overwrite. Coordinator updates WORKTREE, TASKS, PROGRESS and decisions; keep the complete process trace outside the user-facing result folder.
