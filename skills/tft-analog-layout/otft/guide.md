# p 型 OTFT 叉指版图入口

只用于源漏侧边定义沟道、无单独 active 层、无 ESL 层的 p 型 OTFT 教学单元和经核实的同类研究工艺。IGZO、其他材料、另有 active 或 ESL 的工艺依照原版图流程独立设计。遇到未知工艺、规则冲突、映射越域或不匹配时 HOLD/NOFAB。不得由脚本通过推定制造合格。

## 工程接入

将 `LAYOUT_ROOT` 替换为本 skill 根目录，在新建的外置工作目录运行。几何脚本需要 Python 3.10 以上和兼容的 `klayout.db`，验证版本 0.30.14。需要指定已有本地依赖时把 `--klayout-dir LIB_ROOT` 放在子命令前。该目录须直接包含 `klayout`，只供本次子进程使用。分指计划无需 KLayout。

```text
python -B LAYOUT_ROOT/scripts/otft_layout.py demo sample
python -B LAYOUT_ROOT/scripts/otft_layout.py plan LAYOUT_ROOT/otft/assets/process.demo.json 1152 18
python -B LAYOUT_ROOT/scripts/otft_layout.py review LAYOUT_ROOT/otft/assets/process.demo.json example/circuit/devices.csv paired
python -B LAYOUT_ROOT/scripts/otft_layout.py readback LAYOUT_ROOT/otft/assets/process.demo.json example/circuit/devices.csv paired/mask/review.gds paired/mask/contract.json rechecked
python -B LAYOUT_ROOT/scripts/otft_layout.py isolate LAYOUT_ROOT/otft/assets/process.demo.json example/circuit/devices.csv paired/mask/review.gds paired/mask/contract.json OT_W144_L12_NF4 unit4
python -B LAYOUT_ROOT/scripts/otft_layout.py test regression
```

`example/circuit/devices.csv` 由配套电路入口 `otft_ams.py demo example` 产生。可用完全独立的 `LAYOUT_ROOT/otft/assets/devices.demo.csv` 运行上述合成例。`test` 从同级 `unipolar-tft-ams` 获取当前电路子模块，目录不相邻时另加 `--ams-root AMS_ROOT`。回归只在全新输出目录组装临时夹具，不创建技能入口，不调用真实仿真。测试脚本中的便携工程名称仅标识夹具目录。

本地使用从 [空工艺](assets/process.blank.json) 和 [通用项目档案](../references/process-and-project-context.md) 起步。明确写入 `mode=LOCAL_REVIEW`、`technology=OTFT`、`polarity=p`、`device=interdigitated_sd_gap`、`requires_active=false`、`requires_esl=false`，提供真实版本依据 `reference`、全部层号与 DBU、最坏几何和独立的 `rules.min_cap_guard_um`。最后一项是工艺要求的成品电容板超出量，若明确没有正数规定可填 0，此时仍检查拓扑余量严格大于零。不得按示例自动补真实项目字段。只有明确 `demo` 或显式指定合成输入时使用演示数值。输入表必须和工艺来源类别一致。

## 大总宽默认叉指

总宽超出工艺证实的单指能力，或 NF>1 时，先布一只完整的交错源漏叉指晶体管。左右汇流条相向伸齿，NF 条沟道用 NF+1 条金属齿，内侧 NF−1 条各服务相邻两缝。单元名的 W 是每缝名义 Wf，m=1 时 Wtotal=NF·Wf。每缝 W 量横向重叠，L 量指侧净距。栅对齐每缝并汇合，短边就近接出。镜向、端齿、双侧栅条、电流拥挤和意外跨层投影另查。多单元共质心解决匹配问题，替代不了大管内的共享齿。

## 制版量化与小管
从项目 profile 取工艺能够可靠制造的名义 W 网格、最小有效单指宽、标准 finger 档位以及 L 规则。小 W 优先用一个完整单沟道；较大 W 用工艺支持的标准或均匀量化指宽，避免为凑数学总宽塞入低于最小可制尺寸的细小余数指。匹配/镜像/反馈比例要成组量化，列原 W/L、每指 Wf、NF、名义总 W、量化误差、关键比例及重新验证状态。名义 W 量化与工艺平均刻蚀补偿是两件事，L 不跟着 W 网格改动；其余余量按最坏物理偏差核查。原实测对照不重新量化；未经新模型确认的改尺寸不能称为优化后性能。具体数值只在项目 profile。自动化脚本输出的任意 Wf 方案若不满足这个合同，必须拒绝或重新规划；脚本通过不代表该项目已批准指宽。

## 按实际边对复核

- 由名义 SD 每边退缩 b 得到 Wdraw=Wf+2b 和 Ldraw=L−2b。逐缝从保存后 GDS 还原 Wf 和 L，不为最坏边界改名义目标。另列最坏沟道间距与宽度。其他包孔、PAD 开窗、栅压边、间距和电容板余量用相应边的最坏外扩/退缩，异层另扣一次**相对**套刻，同层不扣。CD 误差相对画版，不能叠加两遍名义刻蚀。
- `check/edge_pairs.csv` 记录实际边位置和对应保护量，`edge_limits.csv` 按边类和层对保留最小余量。`native_master_R0` 采用原胞局部坐标，`block` 采用测试区局部坐标。包孔保守使用金属落点矩形，净距取较大的轴向分隔量。工艺层宽距仍需查 `drc.csv`。失败时查看 `review.json`、`check/failure.json` 与已生成的 `edge_partial.csv`。上游拒绝时可能没有逐边表。
- `review` 和 `readback` 核对真实掩膜，并调用原 `check_geometry_metrics.py` 独立复算等长、等宽、弯折、通孔与质心表。另查看中心线以外的并联导电路径、翼边和接触。详细参考 [叉指几何](references/comb.md)、[支持范围](references/use.md)、[读回证据](references/audit.md) 和 [原验收合同](../references/verification-contract.md)。

这里的自动化只覆盖所列六管结构、测试区和指定层次。不是任意拓扑的自动布线器，也不能替代正式 DRC、LVS、PEX、接触校准和制造验收。
