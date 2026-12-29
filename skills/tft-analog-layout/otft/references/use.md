# 输入、工具范围与操作

以下命令中的 `MODULE` 指本 skill 的 `otft/` 子目录。请在独立工作目录运行，输出使用新路径。优先用 [统一入口](../guide.md)。

## 工具和输入

Python 3.10 以上。版图生成与读回需要 `klayout.db`，示例依赖固定为 `klayout==0.30.14`。在自己的 Python 环境安装，脚本不调用桌面软件。底层示例中 `scripts/` 与 `assets/` 的路径相对于本 skill 的 `otft/` 子目录。运行时改用实际工具路径并把所有输出写到技能目录以外的新工作目录。

```text
python -B MODULE/scripts/plan_comb.py MODULE/assets/process.demo.json 1152 18
python -B MODULE/scripts/build.py MODULE/assets/process.demo.json MODULE/assets/devices.demo.csv work/mask
python -B MODULE/scripts/readback.py MODULE/assets/process.demo.json MODULE/assets/devices.demo.csv work/mask/review.gds work/mask/contract.json work/check
```

所有输出必须新建。先用 `assets/process.demo.json` 和 `assets/devices.demo.csv` 复现实例，几何无需模型。接收自己的工艺从 `assets/process.blank.json` 和新器件表开始。保留原件，核实授权。`mode` 用 `LOCAL_REVIEW`，器件表 `evidence` 必须同一来源类别。不得给合成数据重贴真实标签。`reference` 记录本地工艺版本标识。工具只接受 p 型 `interdigitated_sd_gap`，无独立 active 岛。真实工艺需 active、扩散、有源层或额外接触窗时，应替换对应模块，不能忽略必需层。

## 工艺配置

| 字段 | 合同 |
|---|---|
| `dbu_um` | 每数据库单位对应 µm，尺寸和中心坐标分别核网格 |
| `layers` | 每项为唯一 [layer, datatype]，包括 SD、G、U、VS、VG、FV。示例号全为虚构 |
| `stack.pad_mode` | upper 使用上层探针盘和明确的层间孔。bare 使用同层直引，只生成测试结构 |
| `stack.links` | 当前实现只支持 VG 连 G 与 U，VS 连 SD 与 U。不能把金属投影自动当导通 |
| `stack.open_fv` | 是否开探针窗。FV 在此只作 opening，不导电，不得被当作接触孔。即使某层关闭也需保留独立占位层号 |
| `etch` | 名义 SD 退缩，各层最大退缩与外扩，孔退缩与外扩、相对套刻。均按 µm |
| `rules` | 成品线宽和净距、沟道、栅包覆、有效接触深度、孔宽和间距、包孔、PAD 开口和间距、边界保留 |
| `geometry` | 自定单指宽上限、金属齿厚、栅压入和超出、端部空隙、汇流条间距、走线、孔与 PAD 的实际画值 |
| `test` | 示范单管、TLM 长度及重复、板间重叠、密度假设和 ABBA 节距。非真实介质数据 |
| `die` | 演示矩形边界及测试区包围盒之间的画版净距，工具不写切割层 |

其他层栈、孔任意串联、负片 FV、多层介质、斜线以及未声明层不受支持。若工艺不允许这类接触，禁止把已有金属短接以求读回通过。裸电极模式仍可单独选择开窗。真实 PAD 尺寸、方向和节距由探针/键合与最坏套刻共同决定，演示只检几何，未核实际探针卡。

## 电路和测试区

`devices.csv` 固定列为 `device,role,D,G,S,Wf_um,L_um,NF,m,Wtotal_um,evidence`。每只管 Wtotal=Wf·NF 且 m=1。镜参考为一单位且与尾源同 Wf、同 L。M1/M2 及 M3/M4 各自等尺寸。`stack_rules.SPEC` 独立定义 6 管 D/G/S。更换电路时同步修改该合同、器件表、原理图、生成和抽取，不能只改 cell 名或图签。

- `DIODE_DIFF6` 是实际连接的六管差分级。INP 侧连接 OUTM，INM 侧连接 OUTP，M5 从 VDD 向 TAIL 供电，BIAS 外接电流下拉。M3/M4 的 D 和 G 接 VSS，M6 的 D 和 G 接 BIAS。上层 U 和两类孔形成真实跨层。PAD 共七个，外部差分负载不画入 GDS。
- `SINGLE_TEST` 是共享金属叉指单管，独立 S、G、D 探针端。`TLM_L…` 是同一单指宽、多个长度的独立三端测试区，重复行反转长度顺序。默认九长度；量测按同偏压与工况，不把端口接触当作已去嵌。
- `CC_FOUR_DRAINS` 是 A1 B1 B2 A2 的等单位试片。G、S 共用，DA1、DB1、DB2、DA2 独立。它用于抽查位置、失配及独立漏极走线，不能当成两个独立输入网络。外端与内端环境仍有差异，实际必要时加假单元或保护行并重审。
- `MIM_REVIEW` 是 G 与 SD 两片导体的独立矩形重叠测试，LO、HI 各有端子。只在有绝缘层且允许此成电容方式时才具有 MIM 含义。MIS、电容去嵌、介质耐压和边缘效应另验证。

画版由 `build.py` 确定性生成并保留层次，仅支持所列单元及规则。优先成对等长、加宽回流和短引线。课程模板中部分器件间距和接点退让为固定坐标，新工艺应核对并按版图区块修改。读回必须对自己保存的 GDS 和原输入执行，检查失败不能跳过。

## 抽出一只完整的叉指单元

读回后打开 work/check/unit。unit_NOFAB.gds 是单管测试区的实际未旋转原胞副本，去掉外部探针盘和引线，保留两条源漏汇流条、交替金属齿和整片栅。ports.csv 给出 R0 下的 D、G、S 建议接入点、层、宽度和最近方向，audit.json 给出按层与原胞的几何异或及文件摘要。中心接入点是已有金属上的位置，没有隐含开孔。导入其他工程后，先核 DBU 和层号，同名而不同规则的原胞要隔离，重做接线、邻近和工艺检查。

其他器件从 combs.csv 读取 master 名称，用相对 `otft/` 的工具路径在外部工作目录另建输出。以下示例只抽出示范输入对的一只 4 沟道原胞。

~~~text
python -B MODULE/scripts/isolate.py MODULE/assets/process.demo.json MODULE/assets/devices.demo.csv work/mask/review.gds work/mask/contract.json OT_W144_L12_NF4 work/in_unit
~~~

抽取会先读回全版并核对连接及尺寸，再打开独立单元逐层异或。不能把整块放大器、非本模板 GDS 或未通过读回的设计直接导入此命令。
