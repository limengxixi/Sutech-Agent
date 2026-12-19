# 项目结构与复现步骤

老师日常使用只需[下载教师上手页](https://github.com/limengxixi/Sutech-Agent/releases/download/v0.7/Blackboard-v0.7-teacher.html)。以下说明供维护者复现 v0.7 和检查改动。

## 从哪里读代码

| 环节 | 入口 | 职责 |
| --- | --- | --- |
| 教师表单 | [dev/guide](../dev/guide) 与 [课程设置协议](../tools/settings.md) | 把课程、评分要求、换算与例外转成可读指令 |
| 助手接入 | [START.md](../START.md) 与 [TRY.md](../TRY.md) | 真实课程和虚构课堂的入口。客户端负责理解题面、拟定评分点并评阅 |
| 启动与依赖 | [bb.cmd](../bb.cmd)、[bb.sh](../bb.sh)、[runtime6.py](../tools/runtime6.py) | 在项目目录准备运行环境，按锁定清单校验组件 |
| 浏览器与材料 | [room6.js](../blackboard-grading/scripts/room6.js)、[original.js](../blackboard-grading/scripts/original.js)、[materials.py](../blackboard-grading/scripts/materials.py) | 读取平台可见状态，匹配项目和尝试，整理材料 |
| 评分和复核 | [host6.py](../tools/host6.py)、[policy7.py](../blackboard-grading/scripts/policy7.py)、[review4.py](../blackboard-grading/scripts/review4.py) | 分批保存结果，计算分数，生成本地复核稿和讲评 |
| 提交 | [委派提交协议](../tools/submit.md) 与 [pack.py](../blackboard-grading/scripts/pack.py) | 校验本批版本和提交范围，区分内部依据与学生反馈 |
| 发布 | [package.py](../dev/package.py)、[export6.py](../tools/export6.py)、[发布清单](../tools/release.files.json) | 从固定文件集合构建通用 ZIP 和独立 HTML |

文件名中的数字用来区分各模块的实现版本。运行时从根目录的启动器进入，不需要逐个执行模块。

## 在全新目录复现

```sh
git clone --branch v0.7 https://github.com/limengxixi/Sutech-Agent.git
cd Sutech-Agent
```

构建发布文件只需 Python 3.10 或更新版本的标准库。发布时使用 Python 3.13。Linux 或 macOS 上如果命令名是 `python3`，请将下列 `python` 换为 `python3`。

```sh
python -B dev/package.py --check
python -B dev/package.py
```

第一条命令核验清单，重新生成虚构示例和包内上手页，并打印四个文件的 SHA-256。第二条写入全新的 `share/v0.7/`。如目录已存在，脚本会停止以保留之前的文件。

- `Blackboard-v0.7-teacher.html` 含通用包、试用技能和示例。`blackboard-grading-v0.7.zip` 是其中的通用包。
- `Blackboard-v0.7-review.html` 是独立虚构复核示例。`blackboard-trial-v0.7.zip` 仅含试用技能，仍需通用包。
- `SHA256SUMS.txt` 记录以上四个文件。可与[发布页校验值](https://github.com/limengxixi/Sutech-Agent/releases/download/v0.7/SHA256SUMS.txt)对照。压缩库版本不同可能影响 ZIP 及内嵌 ZIP 的页面字节。

## 运行虚构课堂测试

在全新副本测试。首次使用启动器可能联网下载依赖，测试本身不需要学校登录。Windows PowerShell 中执行下列命令。

```powershell
.\bb.cmd ready
.\bb.cmd self-test
.\bb.cmd demo
```

macOS 或 Linux 的对应命令如下。

```sh
sh ./bb.sh ready
sh ./bb.sh self-test
sh ./bb.sh demo
```

`self-test` 运行离线材料、历史兼容、评分规则和模拟课程测试。`demo` 在临时目录中跑完虚构课堂，结束时只保留终端摘要。检查 `synthetic` 为 `true`、`web` 为 `false`，以及 `totals.complete` 为 4、`totals.questions_left` 为 0。

要亲自试改评语，直接打开根目录的 `批注复核示例.html`。要让当前客户端实际评阅虚构作业并保留复核稿，在全新目录按 [TRY.md](../TRY.md) 演练。若还需检查反馈框与录分配对，可在具备浏览器环境的设备执行 `.\bb.cmd feedback-test` 或 `sh ./bb.sh feedback-test`。真实网页的适配范围见[验证记录](verification.md)。

## 维护发布边界

`tools/release.files.json` 为 100 个应用文件记录摘要，导出时再加清单本身，合计 101 个文件。`.gitattributes` 保留这些文件的换行字节，避免 Windows 检出时摘要变化。仓库的说明、截图和开发工具不进入教师 ZIP。

任何程序文件变动都会让 v0.7 的导出检查停止。修改源码后，应在独立分支评审文件范围和生成物，针对新版本更新对应清单、文档与测试。请勿扫描使用过的整个工作目录来生成清单。即使是错误报告，也只能提供虚构材料与脱敏的最小复现步骤。
