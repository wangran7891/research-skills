# p 型 OTFT 电路计算入口

本模块属于上级电路 skill，只做获准的离线计算。原有通用 TFT、逻辑、比较器、ADC、系统约束、模型和仿真门槛均继续生效。本模块不创建真实器件 LUT、不绑定模型、不启动器件仿真。需要真实卡、实验 I–V、PVT 或 MC 的任务先核对项目权限和来源。默认 NOFAB。

## 快速调用

把 `AMS_ROOT` 换为本 skill 的实际根目录，从新的外置工作目录运行。Python 3.10 以上，无需 KLayout。`demo` 是唯一主动创建虚构样例的一键命令。其他命令需要明确输入，不会到安装目录查找替代测量。

```text
python -B AMS_ROOT/scripts/otft_ams.py demo example
python -B AMS_ROOT/scripts/otft_ams.py point example/source 1.2 1.8 --nf 4
python -B AMS_ROOT/scripts/otft_ams.py size example/source second-review
python -B AMS_ROOT/scripts/otft_ams.py tlm example/source/tlm.csv --out second-tlm.json
```

- `example/source` 含合成的端口表和配置，TLM 例独立构造。`example/circuit` 含黑白原理图、D/G/S 和逐指尺寸、工作点、预算、无模型 X 子电路及差模和共模测试台草图。`example/tlm.json` 只作算术示例。
- `handoff.json` 检查六管 CSV、X 调用及有意转换的纯静态视图。原审计器的语法不同，`audit_view.scs` 仅供统计，不提供模型、分析语句或物理连通证明。仅在统计沟道面积时把 NF 映射为乘数一次。原始器件表仍为 m=1、Wtotal=NF×Wf。若预算 HOLD，不交给下游当作合格设计。
- 接收真实数据时另建无示例值的工作副本，参考 [空配置](assets/design.blank.json)、[端口格式](assets/iv.blank.csv)、[偏差计划](assets/variation.blank.json) 和 [模型合同](assets/model_contract.blank.json)。在外置目录使用 `design.json` 和 `iv.csv`。本地模式须写 `mode=LOCAL_REVIEW`、`technology=OTFT`、`polarity=p`、`topology=DIODE_DIFF6`，给定明确批次、样品、扫向、数据口径和全部目标。几何默认值和真实工艺不可混用。已有数据只查被授权的适用域。
- 跨差分两端一只电容与每端各一只电容分开。FoM 用线性中频幅值乘高截止频率，再除包括独立偏置的总功耗。UGF 需单列实有的单位增益交点。[已有响应](assets/ac.blank.csv) 可按 `python -B AMS_ROOT/scripts/otft_ams.py metrics paired.csv --reference-Hz 20 --power-uW 5 --floor 1e-6 --out metrics.json` 后处理，需替换为真实同工作点条件。
- 向版图侧交付 `devices.csv` 前查明实际可用单指宽上限、指共用接触和电流拥挤。大总宽在一只器件内排成交替叉指，同一内齿服务两缝。单指电流乘 NF 只是一阶预算，端齿数目、接触压降、寄生和汇流条电阻需另核。样例 144 µm 是合成设定，不是工艺要求。

进一步阅读 [查表与接触](references/terminal-data.md)、[六管预算](references/budget.md)、[验证接入](references/verification.md) 和 [上级原有静态审计](../references/pre-sim-audit.md)。其他拓扑应先冻结自己的接线、区域与工作点，不能直接套用六管范式。
