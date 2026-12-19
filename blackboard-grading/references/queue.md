# 从两张页面得到一张清单

v0.5 正常批改走 [网页执行器](browser.md)，一次建立队列即可。下方 check_queue.py 是手头只有汇总清单时的独立工具，不需要重新抄一份队列做校验。

## 离线清单运行方式

使用者在浏览器里自行登录课程。check_queue.py 只读本地 JSON，不会打开网页。没有浏览器工具时，用经核对的清单离线运行。

在本技能目录用 Python 3.9 或更高版本运行 `python -X utf8 scripts/check_queue.py assets/inventory.example.json`。应匹配 2 个作业和 6 条记录，其中 1 条逾期转复核。示例均为虚构。不要把实际清单、附件、登录信息或课堂规则放回技能包。

## 采集

- 对照 [Blackboard Original 需要评分](https://help.anthology.com/instructor/en/original-course-view/grading/grading-tasks/needs-grading-page.html) 检查是否有残留的类别、项目、用户和日期筛选。用户未指定分组时覆盖被授权的当前课程作业。若需跨课程，先确定课程范围，逐课独立核对。若平台有分派评分，区分账号可见范围和本人负责范围。
- 使用页面上实际显示的菜单和表头。优先在浏览器里对表格中项目名称、提交日期栏的逾期状态、到期日期做聚合，仅输出汇总值。不要把学生筛选菜单、页面截图或名单写入清单。待评条目很多时先确认总数。“全部显示”仍有分页时，记录每页覆盖的行号范围并核总数，漏页、重复页或中途变化则重新读取。
- 分组要保留原项目名称。若同名但存在可靠的同一内容标识，可拆组。课程编号、内容编号、成绩列编号和尝试编号不能相互替代。只有在两侧确有相同语义的内容标识时才填写队列分组的 `content_id`。单独一侧没有稳定标识时允许为盘点分配局部编号，但不能据此继承旧例外或执行写入。
- 题目区的名称由学校配置，常见为“我的作业”或 Assignments。核对相同课程和学期，再读作业标题下的说明与附件。先区分作业、文件和其他条目，并标记是否隐藏。单独出现的模板不能被当成一份作业。对后续指定的项目，再核实题目文件可读性、顺序、版本和内容范围。

## 输入和约束

以 `assets/inventory.example.json` 为准。每次运行使用新快照。若用户提供了旧清单，复用经确认的 policy，替换 queue 和 catalog，不把旧计数当现状。

- `queue` 与 `catalog` 都要独立记录 site、course_id、term。前者的 reported_total 取同一筛选条件下的平台总数，groups 每项包含 title、count、late、due。日期写 YYYY-MM-DD 或 null。默认忽略不计分尝试。pages_complete、counting_only 与 complete 只在已核实后填 true。
- `catalog.items` 中每条至少给出 content_id、title、kind。kind 取 assignment、file、other。可加 hidden、files 和 instructions。脚本只做 Unicode NFC 与空白归一化，保留数字、章节、符号和大小写。多项同名且无可比标识、冲突、隐藏或未匹配的记录都转复核，不按排序猜测。
- `policy.default` 为 review_keep_raw。例外仅在教师明确指定时写入 policy.ignore_late，每项含 content_id、title、reason。例外必须同时匹配该份 policy 的站点、课程、学期。课程级配置可以附加 lab_report 等字段，供拟制评分表时读取。脚本只核对匹配与时限，不推断其他规则。
- 输出 matched 是已配对的提交条数。核实 attempts = matched + unresolved、flagged = ignored + review。other_items 表示没有配入当前清单的课程内容。退出码 0 表示清单匹配完整，2 表示仍有待核项目，1 表示输入不可靠。成功只表明输入内部一致，不证明题面完整、个人分工或尝试身份。

### 试批阶段的身份核对

若经授权使用平台批量下载，参考 [官方作业下载说明](https://help.anthology.com/Blackboard/Instructor/en/original-course-view/assignments/download-assignments.html)。压缩包可能有带用户名的文件名和附带文本。先在获准的本地环境核对元数据、每次提交的所有附件和文本，再移除身份信息。无法区分多次提交、补交、小组提交或代理评分时保留为待复核。不要按文件名序号、学生姓名或页面行号判断同一份提交。
