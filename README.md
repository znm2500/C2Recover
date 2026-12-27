# ConstructRecover 2.1.0

ConstructRecover（原 C2Recover）从 Construct 2 和 Construct 3 的 HTML5 导出重建可编辑工程，支持 Windows 图形界面、拖放、独立 CLI 和 AI 批处理。C3 支持处于试验阶段。工具只静态读取本地文件，每次创建新的结果目录。

**[下载 Windows x64 便携版](https://github.com/znm2500/ConstructRecover/releases/latest/download/ConstructRecover-Windows-x64.zip)** · [版本说明和校验文件](https://github.com/znm2500/ConstructRecover/releases/latest)

解压后运行 `ConstructRecover.exe`，无需安装 Python。选择完整导出目录或压缩包，先点「仅分析」检查依赖，再点「开始恢复」。生成的工程和恢复报告默认保存在输入旁边。

2.0.6 将输入路径和运行记录放在左侧，恢复选项放在右侧。可在 Construct 3 下勾选「另存本地预览副本」。右上角「高级选项」可配置参考工程、扩展和 C2 运行库，点击「应用设置」后对当前窗口生效。按 F1 查看说明，处理结束后可复制记录或打开结果目录。

| 输入 | 结果 |
| --- | --- |
| 经典 C2 导出目录、data.js、data.json、ZIP、NW | C2-Recovered 下的 CAPROJ、可选 CAPX 和扩展包 |
| 已有 CAPROJ、CAPX 或包含单个 C2 工程的 ZIP | 检查工程引用，复制保留原始 XML 的目录工程，可另生成 CAPX |
| 支持的 C3 导出目录、data.json、ZIP | C3-Recovered 下的 project.c3proj 目录工程和 C3P |
| 已有 C3P 或 project.c3proj | 检查并重打包，报告标注为已有工程 |

## Construct 3 恢复

1. 选择完整导出包。保留 data.json、scripts/objRefTable.js、scripts/c3runtime.js、脚本事件、图集和媒体文件。可以先点「仅分析」。
2. 如有同源 C3P，在「高级选项」的「同源参考工程」中指定。程序检查 uniqueId，按扩展类型及 ID 补充内嵌扩展，并参考目录分组、项目设置和单图原点。版本差异会写入报告。事件、布局和图片像素仍取自导出。
3. 点「开始恢复」，查看恢复报告，再用 Construct 3 打开结果目录中的 .c3p。只对可信工程启用脚本与第三方扩展。若缺少编辑器扩展，请核对 missing_addons。C2 的 CAPX、扩展包和缺参保护选项仅影响 C2。

~~~powershell
python -B -X utf8 src/main.py ./game.zip --inspect -o ./results
python -B -X utf8 src/main.py ./game.zip --addons ./effect.c3addon --local-preview -o ./results
python -B -X utf8 src/main.py ./game.zip --reference ./original.c3p -o ./results
python -B -X utf8 src/main.py ./c2-www ./c3-www --zip -o ./results
~~~

2.0.5 修复 C3 无参自定义函数表达式。原来写成 Functions.Count() 的调用现在写成 Functions.Count，带参数的调用保持原样。旧恢复稿如提示右括号语法错误，可从原导出重新恢复。

2.0.4 支持部分 46 项旧版 C3 导出。行为从对象声明还原，图层和布局特效保留各自的参数及启用状态。早期导出缺少完整的文件清单，程序按事件的工程文件参数补回对话等资源，动态拼接的文件名仍需人工核对。

在「高级选项」中可指定本地 .c3addon 或扩展目录。程序按类型和 ID 嵌入匹配的扩展，报告记录版本。同一组件有多个版本时请指定单一文件。请自行确认版本兼容性和来源。

勾选「另存本地预览副本」或使用 --local-preview，程序会从 C3 导出额外生成独立 ID 的副本。若已生成兼容版，副本以兼容版为基础。副本禁用已识别的 AJAX 网址请求、提交和浏览器网址跳转，保留本地工程文件读取和原恢复稿。此选项不隔离网络，脚本和第三方扩展仍可联网。

2.0.3 修复了 Text 文字方向、Anchor 右边和底边的映射，以及旧版文本的按字符换行。r495.2 工程预览若出现 invalid combo item value，可用「仅分析」定位无效的 text-direction，再从原导出重新恢复。

2.0.1 起支持部分 50 项旧版导出。缺少独立 objRefTable.js 时，从 c3runtime.js 的内嵌表读取引用。旧版的补间属性、全屏选项、等待动作和子图层按旧格式转换。报告里的目标 r495.2 表示写入格式，原编辑器版本未知。

若仅缺对象行为或效果，且静态检查没有发现事件依赖，程序会在原恢复稿旁另存「项目名-兼容版.c3p」。2.0.2 起，兼容版使用独立项目 ID，请从本地文件打开，勿将兼容版用作同源参考工程。兼容版移除这些组件的声明和实例配置，保留事件表与素材。行为自身的动画或自动功能可能随之消失。若缺少对象插件、存在脚本或无法排除依赖，请补充同源参考工程。

已用 savedWithRelease 为 49502 的可读导出验证。转换器从本次导出的引用表取索引，按 API 名查 src/c3_catalog.json。支持对象和家族、实例变量、行为、常见效果、图层、动画图集、外部资源、事件与部分表达式。用 Tree-sitter 读取表达式池，不执行导出的 JS。构建后回读事件标识、层级和动作顺序、实例 UID 与变量值、图片尺寸及压缩包成员。

遇到未知事件会隔离所在节点及后续依赖的 Else，详情见 unresolved-events.json。未知属性和额外数据分别保存在 unresolved-properties.json、extra-data.json。部分恢复返回 partial。暂不保证其他运行时版本、重度混淆、时间轴、模型、所有脚本及第三方扩展可还原。原始表达式可能已被常量折叠，注释、禁用事件、目录分组和原始图像质量可能丢失。请在编辑器里验证运行结果。

## 从源码运行

需要 Python 3.11 或更高版本、Pillow 和 requirements.txt 所列的 Tree-sitter 依赖。图形界面还需要 Tk。以下 PowerShell 命令从仓库根目录执行。

~~~powershell
python -m pip install -r requirements.txt
python -X utf8 src/main.py
~~~

C2 用户选择导出目录，保留图片、音频、数据、`c2runtime.js`、`objrefs.js` 和插件依赖。先点“仅分析”检查缺项，再点“开始恢复”。也可以直接把一个或多个导出拖到构建好的 Windows EXE 上。工具按每份导出自己的引用表和运行代码独立处理。

## Construct 2 压缩游戏恢复

在高级选项的「C2 运行库」选择 Construct 2 安装目录或 exporters/html5。也可设置 C2_HTML5 环境变量。非标准安装路径请手动选择。工具使用 Tree-sitter 静态分析运行库，按调用位置推断方法分组，比较函数结构、常量、顺序和触发关系。未执行游戏脚本。原版工程可选，按 SID 提供补充证据，事件块 SID 能被 5 整除的事件保留用于交叉验证。

1.4.4 在压缩导出中遇到 Sprite 的 `SetAnimFrame` 和 `SetAnimSpeed` 两个候选时，会检查帧号的取值范围、速度字段和播放方向。内置特征和本机 SDK 模式都支持这项检查。证据不足时仍保留两个候选供核对。

命令示例
    ConstructRecover-2.1.0.exe --quiet www --sdk "D:\C2\Construct_2\Construct 2\exporters\html5" -o results
    ConstructRecover-2.1.0.exe --quiet www --sdk "D:\C2\Construct_2\Construct 2\exporters\html5" --reference related.capx -o results

修改 reference-map.json 顶层 refs 数组中的空字符串或错误项，保持下标和 fingerprint 不变。选择「指定引用表」或用 --refs 重新导入，同时保留原来的 SDK 和扩展定义。引用格式例如 Sprite、Sprite.acts.SetPos、System.cnds.EveryTick、Sprite.exps.X。运行库、表或数据指纹不一致会拒绝导入。旧版纯数组没有指纹，仅可手工指定同一次导出的引用表。usage 记录证据、冲突和调用位置，位置依次为事件表、块 SID、动作或条件 SID、可选的参数下标。high 代表规则接受，不代表人工验证。

组件不明时输出诊断。事件不明时状态为 partial，CLI 返回非零，隔离整个事件块和依赖的 Else，原始事件树保存在 unresolved-events.json。部分工程仅用于编辑核对。暂不支持任意代码混淆、动态生成的引用表和所有第三方扩展。压缩版通常不能生成兼容扩展包，打开工程需要匹配的插件和效果。

## 第一次打开恢复的 C2 工程

1. 在输出目录查看 `恢复报告.txt`。只有内置组件时可直接打开 CAPX。发现第三方扩展时，先检查“需另行提供”的项目。
2. 默认勾选“打包兼容扩展”。能从当前导出提取运行代码时，会在工程旁生成 `项目名-Addons.zip`。解压后按 `安装说明.txt` 操作。只在可信来源和独立的 C2 副本中安装，避免重名 ID 和旧工程的插件冲突。
3. 关闭该副本，将包内存在的 `exporters` 和 `effects` 文件夹合并到 `Construct2.exe` 所在目录。重启后打开同次生成的 CAPX 或 CAPROJ，按 F5 测试关键路径。

工具可为 17 个插件和 8 个行为生成兼容接口，并可从可读的 `cr.shaders` 定义生成效果 XML 和 FX。支持的 ID 和版本限制见 [Mapping.md](Mapping.md)。工具本身不附带第三方运行代码，不执行输入脚本，不自动安装扩展。已有原版扩展时可通过“高级选项”提供定义。

1.4.3 补充了 JSON、音频辅助、补间和分片贴图等接口，校正了系统条件与动作编号。使用扩展动作 `SetAllAndStart` 的 Fade 会单独打包为 `C2Recover_Fade`，标准版 Fade 仍可保留。若效果的参数表与着色器不一致，检查报告中的 `addon_pack.inactive_effect_parameters`，所列参数保留原值，但不影响画面。

## 独立 CLI 与 AI 调用

2.1.0 新增 `ConstructRecover-CLI.exe`，支持控制台、UTF-8 JSON 和标准输入。程序单次运行后退出，无需启动服务。Windows 便携 CLI 包为 `ConstructRecover-CLI-Windows-x64.zip`。源码版用 `python -B -X utf8 src/recover_cli.py` 代替下方的 EXE。图形版保留既有的拖放和 `--quiet` 模式。

~~~powershell
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
./ConstructRecover-CLI.exe --help
./ConstructRecover-CLI.exe --schema
./ConstructRecover-CLI.exe --json --inspect './www' -o './诊断'
./ConstructRecover-CLI.exe --json --inspect './edited.capx' --compare-source './www/data.js' -o './比对'
$result = ./ConstructRecover-CLI.exe --json './www' './游戏.zip' --zip -o './结果' | ConvertFrom-Json
$result.results | Select-Object input, engine, status, entry, missing_addons
'{"action":"recover","inputs":["./c3-www"],"output":"./结果","local_preview":true}' | ./ConstructRecover-CLI.exe --request -
~~~

`--request 路径.json` 也接受 UTF-8 文件，不能同时传恢复选项。输入必须有 `action`（`inspect` 或 `recover`）和非空 `inputs` 数组。可选字符串字段为 `output`、`name`、`sdk`、`reference`、`refs`、`mapping`、`addons`、`compare_source`。布尔字段为 `zip`、`local_preview`、`no_capx`、`no_addon_pack`、`no_guards`，均默认 false。相对路径以当前工作目录为准。仅分析仍会写入诊断报告。

`--json` 和 `--request` 在标准输出写入单个 JSON 对象。`schema_version` 为 1，`version` 为程序版本。`counts` 按状态计数，`results` 按输入顺序排列。退出码 0 表示全部完成，1 表示至少一项部分恢复或失败，2 表示请求无效，查看 `error.message`。退出码为 1 时仍应检查每一项。

| 每项结果 | 含义 |
| --- | --- |
| `status` | `inspect` 已分析，`ok` 已完成静态校验，`partial` 部分恢复，`failed` 失败 |
| `engine`、`input_type` | C2 或 C3，`export` 表示导出，`project` 表示已有工程。输入无法读取时可能无法确定引擎 |
| `entry`、`folder`、`files` | 主工程、结果目录与产物的绝对路径。分析和失败时 `entry` 为空。没有产物时 `files` 为空对象 |
| `files.report`、`files.text_report` | 完整 JSON 和文本报告。`errors` 与 `warnings` 各预览前 5 条，每条最多 512 字符，另有总数 |
| `files.project`、`files.capx`、`files.c3p`、`files.zip`、`files.addon_pack` | 按实际生成情况返回目录工程入口、单文件、分享包和独立扩展包 |
| `files.compatibility`、`files.preview` | C3 兼容副本、本地预览副本。`disabled_actions` 记录副本禁用的已识别动作 |
| `missing_addons`、`omitted_blocks`、`unknown_properties`、`extra_data` | 缺失扩展、遗漏事件块数、未知属性数及未支持的附加数据标记。请连同 `validation` 与报告一起核对 |

## Construct 2 / 3 通用 Skill

将 `ConstructRecover-Skill-Windows-x64.zip` 中的 `construct-recover` 目录解压到当前用户的技能目录（本机默认 `~/.codex/skills`）。同一个 Skill 自动识别 C2 和 C3，已包含 CLI、映射说明和预览排错文档。请保留包内目录结构。使用 [Skill 源文件](skills/construct-recover/SKILL.md) 时，可将构建好的 `ConstructRecover-CLI.exe` 放入该 Skill 的 `scripts` 目录，或从仓库根目录运行源码。

> 用 $construct-recover 检查这两个本地导出并恢复工程，列出可打开的工程、缺失扩展和未转换的事件。

## 通用命令行选项

~~~powershell
python -X utf8 src/main.py ./www --inspect -o ./results
python -X utf8 src/main.py ./www ./OtherGame.zip --zip -o ./results
python -X utf8 src/main.py --help
~~~

可直接传入含 `www/data.js` 的游戏根目录、导出目录、`data.js`、`data.json`、导出 ZIP 或 ZIP 格式的 `.nw` 文件。每个输入使用独立的时间目录。打开 `恢复报告.txt` 查看结果，自动化流程可读取 `report.json`。`--zip` 另生成包含工程和报告的分享包，C2 放入目录工程，C3 放入 C3P，Skill 和程序不随工程打包。

| 选项 | 用途 |
| --- | --- |
| `--reference` | C2 用同源 CAPROJ 或 CAPX 补充名称，C3 可选同源 C3P 或 project.c3proj |
| `--compare-source` | 仅限已有 C2 工程，对照同源 data.js 核对事件、变量和实例初值。已编辑的工程建议先单独检查 |
| `--local-preview` | 从 C3 导出另存本地预览副本，禁用已识别的网址请求与跳转 |
| `--refs` | 指定同一次导出的引用表 |
| `--addons`、`--mapping` | 补充扩展定义或手工映射，详见 [Mapping.md](Mapping.md) |
| `--no-addon-pack` | 只核对扩展依赖，跳过独立扩展 ZIP |
| `--no-guards` | 保留原始 Function.Param 表达式，关闭默认的缺参保护 |

C2 批处理时同时查看 `status` 和 `addon_pack`。前者记录工程恢复状态，后者的 `missing` 按 ID 列出还需另装的组件。仅分析或关闭打包时也会检查能生成哪些扩展。通过 `addon_pack.archive` 确认本次实际生成的扩展 ZIP。普通工程 ZIP 不含此包。

已有 C2 工程只复制工程引用的文件。重打包前请另行核对脚本动态加载的旁置文件。对照原导出后可在报告的 `validation` 查看 `review`、`additional_sids` 和 `moved_events`，核对有意改动的内容。

## 测试与 Windows 构建

~~~powershell
python -B -X utf8 -m unittest discover -s tests -v
python -m pip install pyinstaller
.\build.ps1
~~~

默认构建 GUI 和 CLI，并各保留一个带版本号的副本。使用 `./build.ps1 -Target CLI` 或 `./build.ps1 -Target GUI` 可单独构建。使用 `python -B -X utf8 dev/release_check.py` 做独立程序回归，可在命令末尾追加多个测试导出目录。若有可信的本机 SDK，可选运行 `node dev/editor_check.cjs "<C2目录>/exporters/html5"` 检查编辑器声明和模拟回调。运行 `python -B -X utf8 dev/package.py` 会核验并生成 GUI、CLI、独立 Skill 和源码四个 ZIP，打包前应完整构建两个程序。更多操作见 [使用说明](使用说明.txt)。

## C2 恢复范围

原始名称、注释、禁用事件和动态引用可能在导出时丢失。兼容扩展按当前导出的接口重建，原作者的编辑器实现、动作编号和版本信息可能不同。结构校验通过后，仍需用匹配版本的 Construct 2 预览输入、音频、回调等关键路径。请只处理你有权恢复的项目，分享前确认资源和第三方代码的分发权限。
