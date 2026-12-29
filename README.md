# Research skills / 科研工作技能

Anonymized reusable Codex skills for engineering research and thin-film electronics.

| Skill | What it does |
|---|---|
| codex-project-workflow | Project planning, progress, lean current results, historical archive and verified publishing |
| unipolar-tft-ams | Contact-aware TFT circuit sizing, theory, static checks and model-aware verification |
| tft-analog-layout | Device/layout hierarchy, sample-first routing, quantization, matching, pad/FPC and geometry checks |
| cadence-eda-vm | Safe transport and resource-bounded execution of an authorized EDA VM |

## Install
Clone this private repository in your own workspace, then copy the required individual skill directories under the local Codex skills directory (normally ~/.codex/skills). Preserve existing local skill versions before replacing. Each skill contains its own SKILL.md with usage and supported scope. The two TFT skills may be used together for synthetic OTFT examples; the layout tools require compatible KLayout Python bindings. No real model or device data is included.

Use a project-local process/host profile with verified parameters and authorization. Do not treat demo values as manufacturing rules or geometry checks as DRC/LVS/PEX signoff. This repo is a private, portable source collection; do not add proprietary models, licenses, credentials, private local paths, laboratory measurements or internal task records. No public license is granted by this private upload.

## Versioning
Track these portable source files; keep generated results, caches, logs and project-specific private configs outside the repo. FILES.csv records the included source artifact hashes. Historical project work and local credentials are intentionally omitted.
