# ConstructRecover 的 C2 映射文件

以下引用表和手工映射适用于 C2。C3 使用当前导出的 scripts/objRefTable.js 或旧版 c3runtime.js 内嵌引用表，结合内置 c3_catalog.json，按插件或行为的接口名称匹配。C3 扩展可从同源参考工程补充。

## 引用表

引用表是某一次导出的专属下标表。相同插件在不同导出中的顺序可能不同。首先使用游戏目录里的 objrefs.js 或 c2runtime.js。可通过高级选项「指定引用表」或命令行 --refs 传入同一导出的引用表文件。JSON 示例见下方。

~~~json
[
  "Text",
  "System.cnds.OnLayoutStart",
  "Text.acts.SetText",
  "System.exps.uppercase"
]
~~~

正常分析可生成 references.json。若引用表缺失，references-needed.json 会列出每个下标的类别、首次使用位置和使用次数。保留原下标，在 refs 数组内补齐有依据的成员名后，可以直接把整个文件作为输入。一个项目的引用表不应跨游戏复用。若对象索引与插件、行为、条件或动作的类型不一致，先核对引用表。

## 插件、行为和效果

使用 --addons 指定已有扩展目录、edittime.js、.c2addon、扩展 ZIP 或效果 XML。程序仅从这里静态读取编辑器声明，用户提供的外部扩展仍需单独安装。组件中用循环、变量或复杂表达式动态生成的声明可能需要手工描述。在高级选项中选择「扩展映射 JSON」或用 --mapping 指定。下列示例说明结构，数字仅用于示例。

~~~json
{
  "plugins": {
    "MyLabel": {
      "name": "My Label",
      "author": "Local",
      "version": "1.0",
      "type": "world",
      "props": [[2, "Text"], [5, "Initial visibility", ["Visible", "Invisible"]]],
      "cnds": {"IsReady": [0, "Is ready", []]},
      "acts": {"SetText": [1, "Set text", [[0, "Text"]]]},
      "exps": ["Text"]
    }
  },
  "behaviors": {},
  "effects": {"examplefx": {"name": "Example", "author": "Local", "params": ["Amount"]}}
}
~~~

- 键是组件的真实 ID。cnds 和 acts 按运行时脚本名映射到编辑器 ID、界面名称、参数列表。按导出顺序列出参数，每项是编辑器参数 ID 和名称。参数 ID 可能不连续。
- props 按属性面板顺序排列。0 为整数，1 为小数，2 为文本，3 为颜色，4 为字体，5 为选项，7 为分组。链接属性不消耗数据，分组只写空标签。
- behaviors 采用与 plugins 一样的声明格式。effects 的 params 数组按编辑器中的参数名称及顺序填写。
- 同一个 ID 的优先顺序为手动映射、外部编辑器定义、内置定义。C2 标准组件允许按名称增补条件和动作，其余数组整体替换。修改兼容组件的手动映射时，该 ID 会整体替换，须提供项目实际用到的全部定义，避免混用不同版本的编号。
- system 和 common 可分别填写 cnds、acts 字典，键是脚本名，值是已经核实的负数编辑器 ID，或与插件相同的完整三元组。可参考源码 src/events.py。只在确认对应版本的真实编号时填写。
- 映射文件只描述组件接口。它无法代替插件的运行时代码和编辑器实现。工具不会将输入扩展自动安装到 C2，也不会把本机组件目录复制进分享包。

## 兼容扩展包

在不提供外部定义时，工具可以为下列 ID 生成与工程配套的编辑器接口。保留导出中的实际拼写。已知插件的不同版本也可能包含不同的方法。

| 类型 | 可识别的 ID 或格式 |
| --- | --- |
| 插件 | C2Extender、Globals、JSON、MM_Preloader、MM_Unloader、Rex_Comment、Rex_Function2、Rex_SimulateInput、Rex_SysExt、Rex_audio_helper、SkymenSFPlusPLus、UT_MoblieKeyboard、ValerypopoffEase、ValerypopoffJSPlugin、skwp_box、skwp_ninepatch、skwp_threePatch |
| 行为 | Circle、Fade（扩展版）、Rex_ShakeMod、SkymenSFPPP、Tween、lgshake、lunarray_LiteTween、skwp_tween |
| 效果 | 当前 c2runtime.js 中可读取的 cr.shaders 字符串数组、设置及参数表。按 uniform 顺序生成 XML 和 FX |

只从当前导出根目录或 scripts 子目录的 c2runtime.js 提取可识别的运行代码。--refs 提供的外部文件只作引用表。移动键盘还需要同源 controls.js。若生成了 addon-mapping.json，可以在同一版本的组件上复用。映射不会跨项目携带脚本或效果源码。

导出里实际调用 `Fade.acts.SetAllAndStart` 时，工程和扩展包使用独立 ID `C2Recover_Fade`。普通 Fade 仍使用编辑器内置版本，即使引用表中有未使用的扩展动作。手动提供的行为定义优先。分片贴图在编辑器中按整张纹理预览，方框使用简化轮廓，运行时保留导出脚本的绘制逻辑。

批量处理时，`--sdk` 可以用来补充本机定义。`--addons` 会明确指定要采用的扩展版本，旧版可能缺少当前导出用到的动作。此时请核对版本或清空该选项再分析。不同导出的扩展包可能包含相同 ID 的不同实现，建议在各自独立的编辑器副本中验证。

普通工程 ZIP 和 CAPX 都不内嵌扩展。单独的 -Addons.zip 包含安装说明及 manifest.json，后者记录每个组件文件的 SHA-256。编辑器定义覆盖与导出匹配的部分接口，操作编号、下拉菜单文字和字体预览可能与原版不同。打开工程时使用同次生成的扩展。切换到原版组件时，提供该版定义再恢复一次。

| report.json 字段 | 如何判断 |
| --- | --- |
| requires_addons | 工程在 C2 中使用的额外组件，包含可生成的和需另装的版本 |
| addon_pack.available | 在当前输入中核对通过、可生成配套文件的组件 |
| addon_pack.missing | 尚需另行提供的 ID 与原因，包括使用了自备原版定义的组件 |
| addon_pack.complete | 未发现需另行提供的组件。仅说明打包检查结果，未验证编辑器加载 |
| addon_pack.archive | 实际写入的扩展 ZIP 名。仅分析、--no-addon-pack 或没有可打包组件时省略 |
| addon_pack.inactive_effect_parameters | 按效果 ID 列出无法控制画面的参数。若两个多参数列表等长、名称完全分离，且参数名未在源码中出现，保留原值并补充未使用的 uniform 声明。不会按位置重绑。需要实际调节时请提供匹配的原版效果 |

缺少编辑器映射、发现不支持的动作或兼容定义的参数类型及选项下标不匹配时，工具保留诊断并停止发布本次工程。若编辑器映射足够，但局部运行代码缺失或不完整，可继续写出工程和其余组件。请按报告补齐缺项后再预览。

## 源码与回归测试

Windows 可直接使用独立 EXE。若使用源码，在源码目录下准备 Python 3.10 或以上与 Pillow 9.1 或以上版本。GUI 还需要 Tk。Python 入口在 src/main.py。

~~~powershell
python -B -X utf8 src/main.py ./www --inspect
python -B -X utf8 src/main.py ./www --zip --output ./results
python -B -X utf8 -m unittest discover -s tests -v
~~~

构建 EXE 需要支持当前 Python 的 PyInstaller。在 Windows 运行 build.ps1。src/catalog.json 已随源码提供，普通运行和构建都不需要本机 SDK。tests/examples.py 会在指定的空目录里生成小型测试输入，只包含还原所需的简化数据。它们不能作为独立游戏运行。
