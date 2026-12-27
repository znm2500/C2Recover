# C2Recover 1.4.2

从经典 Construct 2 的 HTML5 导出重建可编辑的 `.caproj` 目录工程和 `.capx` 单文件工程。可使用 Windows 图形界面、命令行批量处理，或在 Codex 中使用 [c2-project-recovery Skill](skills/c2-project-recovery/SKILL.md)。

## 从源码运行

需要 Python 3.10 或更高版本、Pillow 和 requirements.txt 所列的 Tree-sitter 依赖。图形界面还需要 Tk。以下 PowerShell 命令从仓库根目录执行。

~~~powershell
python -m pip install -r requirements.txt
python -X utf8 src/main.py
~~~

选择导出目录，保留图片、音频、数据、`c2runtime.js`、`objrefs.js` 和插件依赖。先点“仅分析”检查缺项，再点“开始恢复”。也可以直接把一个或多个导出拖到构建好的 Windows EXE 上。工具按每份导出自己的引用表和运行代码独立处理。

## 压缩游戏恢复（1.3）

在高级选项的「C2 运行库」选择 Construct 2 安装目录或 exporters/html5。也可设置 C2_HTML5 环境变量。非标准安装路径请手动选择。工具使用 Tree-sitter 静态分析运行库，按调用位置推断方法分组，比较函数结构、常量、顺序和触发关系。未执行游戏脚本。原版工程可选，按 SID 提供补充证据，事件块 SID 能被 5 整除的事件保留用于交叉验证。

命令示例
    C2Recover-1.4.2.exe --quiet www --sdk "D:\C2\Construct_2\Construct 2\exporters\html5" -o results
    C2Recover-1.4.2.exe --quiet www --sdk "D:\C2\Construct_2\Construct 2\exporters\html5" --reference related.capx -o results

修改 reference-map.json 顶层 refs 数组中的空字符串或错误项，保持下标和 fingerprint 不变。选择「指定引用表」或用 --refs 重新导入，同时保留原来的 SDK 和扩展定义。引用格式例如 Sprite、Sprite.acts.SetPos、System.cnds.EveryTick、Sprite.exps.X。运行库、表或数据指纹不一致会拒绝导入。旧版纯数组没有指纹，仅可手工指定同一次导出的引用表。usage 记录证据、冲突和调用位置，位置依次为事件表、块 SID、动作或条件 SID、可选的参数下标。high 代表规则接受，不代表人工验证。

组件不明时输出诊断。事件不明时状态为 partial，CLI 返回非零，隔离整个事件块和依赖的 Else，原始事件树保存在 unresolved-events.json。部分工程仅用于编辑核对。暂不支持任意代码混淆、动态生成的引用表和所有第三方扩展。压缩版通常不能生成兼容扩展包，打开工程需要匹配的插件和效果。

## 第一次打开恢复的工程

1. 在输出目录查看 `恢复报告.txt`。只有内置组件时可直接打开 CAPX。发现第三方扩展时，先检查“需另行提供”的项目。
2. 默认勾选“生成扩展包”。能从当前导出提取运行代码时，会在工程旁生成 `项目名-Addons.zip`。解压后按 `安装说明.txt` 操作。只在可信来源和独立的 C2 副本中安装，避免重名 ID 和旧工程的插件冲突。
3. 关闭该副本，将包内存在的 `exporters` 和 `effects` 文件夹合并到 `Construct2.exe` 所在目录。重启后打开同次生成的 CAPX 或 CAPROJ，按 F5 测试关键路径。

工具支持 7 个插件、4 个行为的兼容接口，并可从可读的 `cr.shaders` 定义生成效果 XML 和 FX。支持的 ID 和版本限制见 [Mapping.md](Mapping.md)。工具本身不附带第三方运行代码，不执行输入脚本，不自动安装扩展。已有原版扩展时可通过“高级选项”提供定义。

## 命令行

~~~powershell
python -X utf8 src/main.py ./www --inspect -o ./results
python -X utf8 src/main.py ./www ./OtherGame.zip --zip -o ./results
python -X utf8 src/main.py --help
~~~

把示例路径替换成自己的目录、`data.js`、`data.json`、导出 ZIP 或 ZIP 格式的 `.nw` 文件。每个输入使用独立的时间目录。打开 `恢复报告.txt` 查看结果，自动化流程可读取 `report.json`。`--zip` 另生成包含目录工程和报告的分享包，Skill 和程序不随工程打包。

| 选项 | 用途 |
| --- | --- |
| `--reference` | 用同源 CAPROJ 或 CAPX 按 SID 补充名称 |
| `--refs` | 指定同一次导出的引用表 |
| `--addons`、`--mapping` | 补充扩展定义或手工映射，详见 [Mapping.md](Mapping.md) |
| `--no-addon-pack` | 只核对扩展依赖，跳过独立扩展 ZIP |
| `--no-guards` | 保留原始 Function.Param 表达式，关闭默认的缺参保护 |

批处理时同时查看 `status` 和 `addon_pack`。前者记录工程恢复状态，后者的 `missing` 按 ID 列出还需另装的组件。仅分析或关闭打包时也会检查能生成哪些扩展。通过 `addon_pack.archive` 确认本次实际生成的扩展 ZIP。普通工程 ZIP 不含此包。

## Codex Skill

将 [skills/c2-project-recovery](skills/c2-project-recovery) 整个目录复制到本机的 Codex 技能目录，默认路径为 `~/.codex/skills/c2-project-recovery`。已安装同名版本时请先核对本地改动。Skill 带有独立脚本和参考文档，恢复脚本使用上面的 Python 依赖。

示例请求

> 用 $c2-project-recovery 分析 ./www，恢复可编辑工程，核对事件、资源和插件，生成 CAPX 和配套扩展包。

## 测试与 Windows 构建

~~~powershell
python -B -X utf8 -m unittest discover -s tests -v
python -m pip install pyinstaller
.\build.ps1
~~~

构建成功后，仓库根目录会生成 C2Recover-1.4.2.exe 和 `C2Recover.exe`。使用 `python -B -X utf8 dev/release_check.py` 做独立程序回归，可在命令末尾追加多个测试导出目录。若有可信的本机 SDK，可选运行 `node dev/editor_check.cjs "<C2目录>/exporters/html5"` 检查编辑器声明和模拟回调。运行 `python -B -X utf8 dev/package.py` 可分别打包便携程序与源码。更多操作见 [使用说明](使用说明.txt)。

## 恢复范围

原始名称、注释、禁用事件和动态引用可能在导出时丢失。兼容扩展按当前导出的接口重建，原作者的编辑器实现、动作编号和版本信息可能不同。结构校验通过后，仍需用匹配版本的 Construct 2 预览输入、音频、回调等关键路径。请只处理你有权恢复的项目，分享前确认资源和第三方代码的分发权限。
