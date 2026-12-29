VERDICT=FAIL

`AUDIT_BASE=eda6fb222a540a39ab3ff1248ad1a4df16f6563e`。按指定范围审查未锚定的工作区内容。六份已跟踪差异与 `tracked.diff` 逐字一致，收尾时 HEAD 和 porcelain 与开审时一致。

1. **major｜主范例把重标数据画进了对照组。** [exemplar_full_pipeline.svg](/Users/hongzefu/code/AgentMetaRules-hongzefu/docs/diagram-exemplar/exemplar_full_pipeline.svg)「② 重标」至「③ 训练 writer」。原文写「对照组：只用原版示范数据」，但从重标框底部有两支数据箭头，分别指向对照组和实验组。按第 48 条要求沿箭头读数据来源，会得出对照组也用了闭环重标数据的结论。最小修法是将重标箭头只接实验组，原版示范数据分别接两组。

2. **major｜主范例遗漏了自己列出的反馈路径。** [exemplar_full_pipeline.svg](/Users/hongzefu/code/AgentMetaRules-hongzefu/docs/diagram-exemplar/exemplar_full_pipeline.svg)「① 闭环采集」「④ 评测」及「每一拍存一条日志」。日志明确写 writer 读取「reasoner 上一拍的子目标」，但采集和评测都只有 `reasoner → π0.5`，没有这条返回 writer 的箭头。读者按第 48 条打开范例并复用闭环画法，会漏掉 writer 的这一项输入。最小修法是在两段补上带「上一拍的子目标」标签的返回箭头，并标出同样已列入 writer 输入的任务指令来源。

3. **major｜第 02 条仍将示意图列为机制小节的交付形式。** [rules/02.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/rules/02.md)「第一部分」特征 3 写「数轴 / 示意图演示」。[rules/48.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/rules/48.md)「适用」「禁止」将 HTML 计划机制图纳入完整流程要求。写数据链路或状态机计划时，沿第 02 条选用简化示意图即可满足其格式指引，却会违反第 48 条。最小修法是把特征 3 改成「需要画机制图时按第 48 条画完整流程」，保留数轴用于说明数值范围。

4. **minor｜短入口禁令会把主流程内的合法分支一并禁止。** [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) 第 48 条写「禁……并列方框」，[rules/48.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/rules/48.md)「禁止」针对的是「把两种方法抽象成并列方框的对比图」。按短入口检查主范例，会把同一主流程内并列的两组训练框也判为违规。最小修法是把短入口改为「禁用独立的并列方框代替完整对比流程」。

5. **minor｜主范例的部件计数和图例与图面不符。** [范例 README](/Users/hongzefu/code/AgentMetaRules-hongzefu/docs/diagram-exemplar/README.md) 主范例行写「闭环采集的六个部件」，但「① 闭环采集」画了相机、SAM-3、writer、记录、reasoner、π0.5、仿真环境七个部件。主范例图例还写「灰：不是训练对象」，而灰色的「③ 训练 writer：对照组」明确写了接着训练。按 README 清点或按图例识别训练对象都会得到错误结果。最小修法是把「六」改为「七」，并让两组训练框的配色与图例一致。

六项必做和四项禁止均有对应正文，五句引文和踩坑记录齐备。原会话逐字稿未在送审材料中。其余三张图的布局与 README 描述相符。`0–48`、`28–48`、全局索引和新增历史链接一致。第 25 条的编号与正本分发要求、第 26 条的画图角色和任务书要求未发现新增冲突。
