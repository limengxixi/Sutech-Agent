# 部署与故障恢复

平时请按根目录 START.md 走。老师无需手动操作以下命令。以下以 BB 表示 Windows 上的 `.\bb.cmd` 或 macOS、Linux 上的 `sh ./bb.sh`。

| 任务 | 助手执行 |
| --- | --- |
| 初次准备与查询 | 课程用 `BB prepare-web`，演练用 `BB prepare`，如返回 preparing 用 `BB wait` 自动等到 ready。每次 wait 最多等待约 18 秒 |
| 受限终端会终止后台安装 | `BB ready` 前台执行，实际课程用 `BB ready-web` 并保留足够超时。若终端连独立浏览器进程也不允许保持，改用允许长时间运行的本地客户端 |
| 组件异常 | 关闭当前窗口后 `BB repair`。从校验过的文件重建私有运行环境，不动课程记录 |
| 准备同平台缓存 | 在获准联网的同系统同架构上 `BB kit`，只将生成的 kit 文件夹随原始项目部署到授权设备。复制时保留上游文件及许可。缓存不含浏览器、用户凭据或模型。无网设备需有可用的 Chrome 或 Edge。登录学校和在线评阅仍需网络 |
| 本地复核 | `BB demo` 检验四份虚构答卷，`BB self-test` 运行核心回归。`BB simulate` 进入只允许 example.invalid 的本地模拟课堂，模拟结束后 `BB close` |
| 分享 | `BB share` 按固定清单重打应用包。若程序文件变动会停止。绝不压缩整个使用目录 |
| 运行用量 | `BB stats` 提供本地阶段耗时、包数、图像与字符数。仅宿主报告的实际模型用量可作为 token 数据 |

Windows 使用 `.bb-env`。Linux 和 macOS 在其后加平台名称。`.bb-private` 包含课程和复核稿，切换账号前关闭旧窗口。请按学校的数据保留规定自行管理私有文件。程序只在本次进程调整依赖路径，不启用任何常驻服务，不开本地监听端口。临时浏览器由任务专属目录内的命令文件控制，关闭或闲置后退出。若客户端政策禁止所需命令或下载，要向老师说明具体阻塞，不关闭权限限制。

## 组件来源与范围

发布包提供启动程序，不内置第三方解释器或学生数据。本地安装的第三方软件各按其上游许可使用，版本、地址、字节数和 SHA-256 列在 tools/runtime*.json。启动器从官方分发包中只使用 Playwright 随附的 Node 与 JavaScript 驱动，没有导入 Python 版 Playwright。图像、文档和计算由 Pillow、pillow-heif、PyMuPDF、NumPy 处理。OCR 使用本机已有能力，未安装的语言包、受保护文档和无法读取的图页可能需要人工复核。

上游可查 [Windows 嵌入版 Python](https://www.python.org/downloads/release/python-31317/)、[Astral 独立 Python](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)、[PyMuPDF](https://pypi.org/project/PyMuPDF/1.28.0/)、[Pillow](https://pypi.org/project/pillow/13.0.0/)、[pillow-heif](https://pypi.org/project/pillow-heif/1.9.0/)、[NumPy](https://pypi.org/project/numpy/2.5.1/)、[Playwright](https://pypi.org/project/playwright/1.62.0/) 和 [浏览器安装说明](https://playwright.dev/docs/browsers)。

Linux x86-64 没有现成浏览器时，优先分段取得 [Chrome for Testing 的稳定通道构建](https://googlechromelabs.github.io/chrome-for-testing/)，下载约 209 MB。按 chrome.linux64.json 中的版本与 SHA-256 核验，遇到中断可重跑以复用完整分段。Ubuntu 或 Debian 桌面缺少 libnspr4 或 libnss3 时，尝试按本机 APT 软件包索引的候选版本和哈希，从发行版官方仓库取得包，以 dpkg-deb 解压至项目中。不会运行软件包的安装脚本。系统列表缺失或没有其他桌面库时需使用具备图形桌面与浏览器的设备。Windows、macOS 和 Linux ARM 无现有浏览器时，使用 Playwright 的项目内 Chromium 安装流程。

## 只用虚构材料自检

`BB self-test` 在本地检查历史兼容和课程配置。`BB feedback-test` 在隔离的模拟浏览器验证学生反馈，包含富文本、普通文本、已有评语、已有图片和只有内部备注的页面。该命令只使用虚构数据，首次可能需要下载浏览器组件。它不能证明某所学校已经启用委派反馈。

## 旧版兼容

程序沿用 v0.5 的题库和分批评阅内核。v5-review.html 是兼容文件名。v0.7 的默认入口用当前助手直接评阅，不会调用别家的模型，也不会清空宿主对话。续批只取已保存进度之后的证据。若专门使用旧版 Codex 隔离上下文引擎，仍需本机已登录的 Codex CLI。该引擎适用条件只见 blackboard-grading/references/auto.md。不要把其中的旧版安装步骤用于当前通用入口。
