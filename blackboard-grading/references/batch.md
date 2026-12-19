# 题库、连续评阅和续批

命令相对技能根目录运行。COURSE 是 ingest 或 collect 实际返回的 out 工作区，规则文件放在技能目录之外。

## 题库与评分规则

1. 运行 `python -B -X utf8 scripts/grade.py outline PLAN.json --out COURSE --library 课程系列代号`，按 [虚构课例](../assets/lesson.example.json) 填入每题 id、prompt、满分 max。选填 anchors 题号标记、method 方法约束、params 参数、assets 题面附件相对路径、rubric 规则版次。同系列跨学期复用时保持 library 一致。报告模板放在 templates，不放入学生答案。每题仅列出解题真正依赖的教师附件。
2. 先用 `python -B -X utf8 scripts/grade.py probe PLAN.json --out COURSE`。输出 bank 表示命中，solve 表示需独立求解，choose_version 时按教师规则选定版本前缀填入 use。对缺少的题先看原题、独立求解，在该题下补 solution 和 criteria。每个评分点有唯一 id、正数 max 和评定条件 condition，总和等于题目满分。给自己生成的解答标明适用条件，教师提供的答案优先。
3. 后题使用前题结论时，在后题列 `"depends_on":["1"]`，依赖的题号按前后顺序放在同一项目里。程序也会识别“上述”“上题”等指代，显式空数组表示独立。solve_prerequisite 提示先定前题版本。前题变化时要重新推导受影响的后题，自己填写的参考解也要同步改。题库只复用与前提相同的版本。
4. 运行 `python -B -X utf8 scripts/grade.py build PLAN.json --out COURSE --remember`。--remember 将题解存入本地账号题库。试验规则可去掉该参数。修改一题时，仅该题和依赖题失效。修改项目换算仅重算总分。材料变化或分题依据改变会重建受影响的任务。新批次默认用 [自动评阅](auto.md) 中的 auto。下方为兼容早期版本的终端方式。

只按题面文件查库时，可先构造目录文件，例如 `{"library":"virtual-math","items":{"A":{"title":"习题甲","assets":["q.pdf"],"numbers":["1","2"]}}}`。运行 `python -B -X utf8 scripts/grade.py match CATALOG.json PROPOSED.json --out COURSE`，自动按附件内容生成候选规则。未完全覆盖、存在多版或附件变更的项目单列。教师如另有题号、方法或参数要求，应核对后再 build。仅文件同名不能命中。没有教师附件的报告按完整要求、规则版次和题号做 probe。

换账号时题库默认隔离。只有教师明确要带过去的题库，才能用 `grade.py bank-export BANK.json --out COURSE` 导出当前计划的题干、参数、参考解、分项和题面哈希，再通过 `grade.py bank-import BANK.json --out OTHER` 导入已创建的目标工作区。先确认题干和参数里没有个人信息。录分记录、学生答案、课内逾期例外、平台换算、模板和用户权限不在导出范围内。

match 使用当前项目的唯一完整标题重配本地代号。remapped 列出新旧代号，uncovered 列出尚未配到的项目。若本班明确采用同一套实验报告细则，可在 match 后加 --reports REPORTS.json。报告预设为 bb-plan/4 格式，引用题库中的报告版本，允许空白模板及已核实的信号表头，不能携带旧班的换算、豁免或学生代号。match 结果为候选稿，运行 probe 核对版本，补齐 uncovered 后再 build。

## 连续模式

```text
python -B -u -X utf8 scripts/grade.py stream --out COURSE --limit 14 --budget 11000
```

在能保留标准输入的终端运行。每轮输出 @包号、当前页数、问题与匿名记录。程序优先整份分页。超过预算的长答卷使用 `:page 2` 等命令读完当前包的所有页。同题参考解在当前进程中只展开一次。切换会话重新运行 stream，从未批的题继续。需要重新显示本题标准时输入 :reset。按下方虚构格式返回若干行，最后单独一行英文句点保存当前结果并取下一包。

```text
1|1|3 2|F1:L1-4|由两点斜率和截距得到正确直线
2|1|0 0|F1:L1-4|给出的直线未经过所给两点
.
```

字段依次为本包 # 后的学生代号、题号、按题内顺序排列的分项分、证据位置、具体理由。证据用方括号内的位置，去掉斜线后的图像提示，多处用半角逗号分开。全部评分点均核实时用 + 表示全分。仍有关键缺件或无法判断时用 ? 代替分项分，注明位置和原因。合法零分保留，待评空值不计零分。只要某一题未完成，该份总分就留空。输入错误时 :clear 丢弃当前未保存的行后重写，不影响已保存的其他包。:status 查看进展。:end 生成复核稿并退出。--k 只评选定项目，--q 只评指定题号，--review 包含先前标为 ? 的题，--full 展开完整报告正文。

- :images 1 批量取扫描页、Word 媒体和独立图片。:figures 1 也包括图文混排页。根据输出的本地文件夹和文件名，实际查看原图。输出路径本身不证明图中内容。
- :skip 把当前包留到下次处理，不记分。已写 ? 的题在同次复核中不会反复出现。需要只看某份时加 --code 代号。联合阅读时指定 --q 也会保留共享证据，只要求所选题的题分。
- :view 1 F1:2 查看 1 号学生文件 F1 的第二页。:full 1 读该生整理后的全文，:exact 1 F1:2 查原始提取文本。:exact 1 F2 12-36 查源代码行。:find 1 1.234 查数字或短语上下文。:metrics 1 读实验指标。:summary 1 读分题位置及材料代号。
- 源码与公式看足必要推导，实验报告仅在考查报告完成情况时启用 focus。选段中的“原页查值”仅供检索，缺少上下文和单位时不能按数值给分。不要把折叠内容当成缺答。图页、计算和反例按证据需要查看。
- 对单份混合材料，程序未能确认题号时联合呈现，各题分别写一行。需手工划分时在项目 routes 下按 ref 配置题号及来源列表。必须覆盖全部位置，同一图片可标给两道题。示例 `{"a1b2c3d4":{"1":["F1:1"],"2":["F1:1","F1:2"]}}`。

## 无持续终端时

```text
python -B -X utf8 scripts/grade.py next --out COURSE
python -B -X utf8 scripts/grade.py save ANSWER.txt --out COURSE --more
python -B -X utf8 scripts/grade.py show 1 --out COURSE --mode view --loc F1:1
python -B -X utf8 scripts/grade.py find 1 1.234 --out COURSE
python -B -X utf8 scripts/grade.py images 包号 --out COURSE --part 1
python -B -X utf8 scripts/grade.py status --out COURSE
python -B -X utf8 scripts/grade.py result --out COURSE
python -B -X utf8 scripts/grade.py stats --out COURSE
```

ANSWER.txt 首行写 @包号，其余为本包题分行，文件末尾无需英文句点。或用 JSON `{"packet":"包号","marks":[["1","1",[3,2],"F1:L1-4","斜率截距正确"]]}`。可用 - 从标准输入读。save --more 直接返回下一包，只有确定该包仍为已读过的同一题时才加 --known。包号与快照和规则绑定，旧包在题面变更后失效。更正已保存成绩时指定原包的修订行并加 --revise，旧记录进入版本表。重新导入后只需 build，按材料指纹和题目版本续批。

## 汇总与计量

项目原分是已核实的逐题分数之和。默认按比例换算到平台满分，精度两位。只有教师明确约定换算时配置 scale。curve 为以百分数表示的非降折线，digits 为平台小数位数，采用四舍五入。例如 `{"digits":1,"curve":[[0,0],[100,100]]}`。报告 80/20 规则用 scheme 为 report_80_20，评分点 group 分别为 work 和 care，合计 80 与 20。逾期保留原分且单列。特定实验的误标须在当前项目 ignore_late 内写入本班 scope 和 reason。不得继承其他班别的豁免。

result 输出 v5-review.html、v5-scores.json 和 v5-summary.json，同时保留 v4 兼容文件。材料、规则或已保存题分有变时，旧的自动生成文件转入 private/history。重新 result 后再使用当前版本。stats 统计最近一次导入以来的本地步骤，--all 可累计各批。用量口径见 [快速评阅](fast.md)。
