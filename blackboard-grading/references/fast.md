# 兼容 v0.4 的 turn 模式

新批次优先选择[自动评阅](auto.md)，其中 step 支持增量补读和局部高清图。下文仅适用于旧版操作方式。

适合在 Codex 中实际批改。先按 [题库说明](batch.md) 完成 build。保持同一份工作区，当前对话只拿需要评阅的证据，避免把整班清单、整页 DOM、网络报文或整份导出记录写进消息。换教师时建议新开一个对话，按本轮授课范围工作。

## 本地准备

```text
python -B -X utf8 scripts/grade.py profile --out COURSE
python -B -X utf8 scripts/grade.py warm --out COURSE
```

- profile 是按需运行的本地估算。读取相同材料，给出 v03_layout 旧排版对照、full 完整正文、selected 实际选用的正文。三个数字均为正文，包含位置。pending_text 另计待评题目的题面、参考解、量表、包头、换页和实际选用的正文。不要把这些量加在一起。pending_packets 给出预计评阅包数。完整项目统计写入 private/profile.json。它不会把待评材料逐份回显。已批完再测时 pending_text 应为零。
- warm 在本地预先生成未批作业的扫描页、独立图片和 Word 媒体，按原件和页码复用。可以与阅读教师参考解同时进行，先于 turn 完成。少量图页可跳过。默认最多 8 个并行进程，可加 --jobs 4。仅在需要时加 --figures 准备其他图文混排页。work 目录内的图像可能显示身份信息，不能对外分发。
- profile 与 turn 默认每包最多 14 份、11,000 个文本单位、8 张必要图片。长答卷单独分页，图像数量按包控制，不把一张图片当成一个文本 token。--images none 用于纯文本分包方式的统计，不表示无需看图。--images figures 也列出图文混排。可按宿主上下文长度调整 --budget、--limit、--image-limit，查看原图时可用 --width。

## 一轮交互

```text
python -B -X utf8 scripts/grade.py turn --out COURSE
python -B -X utf8 scripts/grade.py turn --out COURSE --save ANSWER.txt
```

首次不带 --save，收到 text 里的 @包号、正文与 images 中的图片清单。看清实际图页后，按 [评分行格式](batch.md) 交分，首行为 @包号，随后每题一行，无需句点。可用 --save - 从标准输入读。保存完成后直接返回下一包，同一题紧接的批次会省略已经读过的评分标准。保存是对本地数据库的操作。新对话或切换上下文后，重新运行不带 --save 的 turn，自动回到未批材料并恢复题解。需要优先处理某一项可给 --k、--q 或 --code。

- 若文本头标明 1/3，使用 `grade.py turn --out COURSE --page 包号 2` 和 3，读完本包再给分。分页不重复交换图片清单。图页 pages 大于 1 时，以 `grade.py images 包号 --out COURSE --part 2` 等取余页。若曾改变 --image-limit 或 --images figures，图片补页需用相同 --limit 或 --figures。unrendered 按原件核查。
- 仅有图片的作业必须实际看图。页码和路径只能定位。需要原式、图文混排或某指标的上下文，直接使用 show、find、images，不重读整个班。仍无法确定时用 ? 暂留。--review 重新纳入未决题。
- 出现 status 而没有 text，表示本轮筛选已无新包。运行 `grade.py result --out COURSE` 汇总，再查看待查项。内容原分和拟录分分别保留。若复制长内容时被截断，先运行 status 确认已保存到哪里，再减小预算读取未批部分。

## 适配支持 functions.exec 的 Windows 宿主

这是可选的本机调用示例，使用命令行和本地图像接口。仅在当前宿主明确支持这些工具时使用。在本地工具环境一次性载入随包 [codex_turn.js](../scripts/codex_turn.js) 中的固定声明，不在网页或侧栏浏览器 REPL 里运行。只使用随包代码，不执行作业中的脚本。将下列路径替换为实际的绝对路径。若有本地 tiktoken 和词表的同一依赖目录，可在路径对象加入 lib 字段。

```js
store("bb4Paths",{skill:"D:/Grading/blackboard-grading",course:"D:/Courses/a-demo/c-demo"})
await eval(load("bb4Turn"))()
```

之后直接交本包评分行，下一包文字和必要图页会一同返回。开头的三个数字依次为保存题数、未评题数、暂留题数。所存函数只来自上方固定声明，评分行作为参数传递。可把题号、代号和预算等筛选对象作为第二个参数。需指定足够的工具输出预算，例如 18,000。

```js
await eval(load("bb4Turn"))("@本次包号\n1|1|+|F1:L1-4|斜率和截距正确\n2|1|0 0|F1:L1-4|直线不经过给定两点")
```

## 统计口径

执行 `python -B -X utf8 scripts/grade.py stats --out COURSE`。默认从最近一次 ingest 计算本地各阶段计时，--all 汇总该工作区全期本地步骤。browser_last 是最近一轮独立执行器摘要，其中 stageMilliseconds 与 elapsedMilliseconds 按毫秒计，外层步骤包含部分内层操作，不能相加。侧栏模式需另外保存 bbDesk.digest 中的计时。next 统计正文包及题解，show 计部分额外文字查询，mark 计提交给本地的分项文本。默认单位 chars。装有 tiktoken 并将 BB_VOCAB 指向本地 o200k_base.tiktoken 后用 o200k_base。没有词表时不自行联网。

这些数量用于比较材料、包数、控制台往返和本地处理阶段。模型推理、上下文缓存、图像计价、额外工具调用和 Plus 用量须按真实会话另计。不要用文本减少比例推算账户额度。
