# 采集与浏览器执行

中文版 Blackboard Learn Original 的作业与委派评分流程。每批只用一个绑定当前账号的浏览器执行器。登录、二次认证及账号切换由本人完成，不收集密码、Cookie 或令牌。选择教师授权的课程和项目，筛选作业及最新计分尝试，显示全部。浏览器页面不同时先对照可见控件。其他布局、直接出分、无委派权限等情况仍能做本地处理。

## 使用已登录侧栏

使用宿主允许的浏览器接口。取得“需要评分”标签页 queue、同课“我的作业”标签页 catalog 和完整成绩中心 center。按当前工具文档检查其接口。需要把源程序送入持续的浏览器 REPL 时，在技能目录运行下面的命令生成一段声明。将声明一次放入 REPL，再运行短调用。声明只使用绑定的 Tab 接口，不在网页里执行写入脚本。不要要求侧栏读写本地文件或自行连接浏览器调试端口。如果宿主不支持对应功能，可保留教师已下载的文件走本地流程。

```text
node scripts/runner.js --source
```

使用本地自定的账号别名 slot，不填密码、学号或登录名。不同账号即使显示姓名相同也须分配不同别名。沿用同一账号的旧别名才能命中原有缓存。下方为虚构数据。

```js
var opt={slot:"teacher-demo",term:"演示",items:{}}
var found=await bbDesk.discover(queue,catalog,opt)
nodeRepl.write(found.report)
```

确认实际项目和平台满分后设置 opt.items。项目表键为稳定短代号，值为题目全名、满分。首次输入完整清单时，可直接跳过空表查询。页面没有作业图标时可在核实其确为作业后，将对应代号放入 opt.confirmed 数组。隐藏项目只按教师明确范围处理。出现同名、身份冲突或计分尝试不明时，不按顺序猜。

```js
opt.items={A:["习题甲",10],B:["实践乙",100]}
found=await bbDesk.discover(queue,catalog,opt)
nodeRepl.write(found.report)
var task=bbDesk.create(found)
nodeRepl.write(await bbDesk.download(center,task,{ms:75000}))
```

- 续批时先按下文从原工作目录读取缓存，以 `bbDesk.create(found,缓存对象)` 建队。选择控件只在全部可选记录都属于本批时用全选。超过时间预算则重复 download 调用。已落盘的条目跳过，页面无变化不额外轮询。
- 输出 check 时处理相应代号。列不在可见范围就滚到该列。可用 `bbFiles.resume(task.delivery,"A","list")` 从已打开的对应下载列表恢复，或在已打包页面用 package。transfer 表示结果不确定，先查是否已保存。目标不唯一或勾选范围不对时用 manual 单列，重新进入干净的成绩中心后用 waiting 恢复。
- 下载全部结束后仅输出 `nodeRepl.write(JSON.stringify(bbDesk.snapshot(task)))`。将该 JSON 原样存为 receipt.json，保留 task 用于同批录分。回执不含原始队列，仍可能含本机路径和课程信息。勿输出 found.snap 或完整任务对象。
- 以本次 found.report.scope 存为 scope.json 可运行 `python -B -X utf8 scripts/grade.py cache scope.json --root ROOT`。项目有增量时加 --refs 获取各项目可复用的代号。若同秒同次文件被替换，针对所涉项目不传旧缓存，重新下载。本地命令见 [材料说明](intake.md)。

## 高延迟时按项目并行下载

宿主允许多标签且每个标签已核实为本次账号、同一门课的“完整的成绩中心”时，可以用不同标签各取一个项目。下例的 A、B 是本次建立的真实项目代号的占位符。默认同时进行 3 项，按学校负载和宿主能力调低或调高。上限 10。单个标签只能属于一个项目。先等待本轮结束，再从 progress 里的未完成项继续。每次续跑使用相同的 task 及相应标签。单列不确定的下载，不重试已有回执的项目。

~~~js
nodeRepl.write(await bbDesk.downloadMany({A:centerA,B:centerB},task,{parallel:2,ms:75000}))
nodeRepl.write(bbDesk.snapshot(task))
~~~

这只适用于取材料。保存成绩仍在单一评分队列内顺序执行。发现用户拒绝站点访问即停，不用其他浏览方式绕过设置。

## 按需采集教师题面

对已获准批改、存在题面下载的作业，侧栏可用 `nodeRepl.write(await bbDesk.sources(catalog,task,{library:"virtual-math",keys:["A"]}))`。仅使用匹配项目内有明确下载标志、同源、可见且名称唯一的链接。只做盘点时不要取附件。把返回的 catalog 对象保存为题面目录文件。手工补充 manual 中的预览或名称冲突项，partial 保存已成功的部分。被标成待查的项目不会自动选解。

独立窗口在 scan 后输入 sources，或用 `sources 2 A,B` 限定目录标签和项目。程序把附件和 catalog.json 留在当前课程的 private/teacher。配置的 library 用于同系列课程复用，省略时用本课代号。结合 [按题评阅](batch.md) 的 match 查题。同一会话重复调用会复用已取附件，题面有修改需新建本次采集。

## 可选独立窗口

独立执行器把控件循环、管道和断点文件留在本机。它会打开全新的交互式浏览器，不能借用侧栏登录。只在教师选择这种方式时启动。除本地基础环境外，需可用的 Node.js 18+、playwright-core 和 Chrome 或 Edge。启动器会从 PATH 中选择可用版本。设置 BB_CHROME 可指定浏览器程序。自检缺少依赖时可在单独的技能目录安装 `npm install --no-save --no-audit --no-fund playwright-core@1.62.1`，或保留侧栏模式。请勿重打包安装过依赖的目录。

先复制 [配置样例](../assets/runner.example.json) 到课程工作区，填写校方 HTTPS 登录网址、唯一账号别名、学期，使用新的课程根目录。首次盘点可删掉示例 course、course_id，清空 items 为 {}。只在已知时设置这些筛选条件。下面是运行方式，三个命令依次为本机环境检查、本地模拟网页测试和实际交互式窗口。模拟目录不能已经存在。

```text
python -B -X utf8 scripts/launch.py --doctor
python -B -X utf8 scripts/launch.py --web-test DEMO
python -B -X utf8 scripts/launch.py --open CONFIG.json
```

本人登录后进入课程并展开左侧评分中心。只有一个标签页时输入 enter，多张标签页时先用 tabs 选择，例如 enter 0。执行器只打开当前站点、当前课程、可见且名称唯一的“需要评分”“我的作业”“完整成绩中心”链接。打开过的地址不会重复开。遇到折叠菜单、动态按钮或重名项时，manual 列出需从界面补开的入口。选择负责的队列并显示全部。

先用 inventory 输出匹配的候选项目。由代理在本地配置补入确切项目及满分后再输入 scan。两个步骤可共用同一次登录。若配置已齐可直接 scan。collect 下载并并行预解析，返回 out 目录给 grade.py。status 查进度。每种页面只有一张匹配的标签页时自动选取。多门课时用 tabs 查编号，按实际编号调用 scan 1 2、collect 3。restore A list 等价于前述恢复操作。窗口保持到 exit，关闭后不保存会话。独立执行器不提供隐式录分，授权流程见 [集中录入](submit.md)。

同一账号和课程避免同时启动两个独立写入进程。程序仅记录短标识、计数与耗时。账号别名和目录分区用于防止误用缓存，不能代替操作系统的访问隔离。

## 离线测速

独立窗口环境支持 `python -B -X utf8 scripts/launch.py --bench NEW_DIRECTORY`。10 个虚构项目共 182 份短文本，一列含额外学生。测试浏览器仅呈现本地模拟网页，不需要学校登录。stats.json 的 duration 依次给出准备、装载预设分数、逐笔模拟提交、集中读回和总耗时，均为毫秒。没有真实的模型评阅、学校服务器等待或附件体积，结果仅用于比较本机环境和运行程序。
