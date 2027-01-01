# Research skills / 科研工作技能

Anonymized reusable Codex skills for engineering research and thin-film electronics.

| Skill | What it does |
|---|---|
| codex-project-workflow | Project planning, progress, lean current results, historical archive and verified publishing |
| unipolar-tft-ams | Contact-aware TFT circuit sizing, theory, static checks and model-aware verification |
| tft-analog-layout | Topology-first placement, matching, electrode interval planning, local SD sharing, pre-PEX budgets and geometry checks |
| tft-digital-layout | Standard-cell core layout, explicit rail geometry, local-versus-external routing, actual pin access and independent GDS checks |
| cadence-eda-vm | Safe transport and resource-bounded execution of an authorized EDA VM |

## Install
Clone this repository in your own workspace, then copy the required individual skill directories under the local Codex skills directory (normally ~/.codex/skills). Preserve existing local skill versions before replacing. Each skill contains its own SKILL.md with usage and supported scope. The TFT circuit and layout skills may be used together for synthetic examples; the layout tools require compatible KLayout Python bindings. No real model or device data is included. Seven tiny synthetic GDS fixtures are included solely to make the neutral routing regressions reproducible.

Use a project-local process/host profile with verified parameters and authorization. Do not treat demo values as manufacturing rules or geometry checks as DRC/LVS/PEX signoff. This repo is a public, portable source collection; do not add proprietary models, licenses, credentials, private local paths, laboratory measurements or internal task records. No license file has been selected yet.

## Versioning
Track these portable source files; keep generated results, caches, logs and project-specific private configs outside the repo. FILES.csv records the included source artifact hashes. Historical project work and local credentials are intentionally omitted.

## 2027-01-02: layout skills update

- Analog layout V19: joint electrode interval planning and independent geometry regression.
- Digital layout V20: empty-bank and rail-interface readback audits, pin-access and seam checks. Includes bounded neutral examples, not a production standard-cell library or generic automatic router.
- Installed candidate regression checks passed; independent fresh-agent full-circuit trials are still in progress. No electrical or manufacturing signoff is implied.
