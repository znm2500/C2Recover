"""ConstructRecover for Windows. Double-click for GUI or pass one or more exports."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys
from recover_app import VERSION, Options, process


def parser():
    cli = argparse.ArgumentParser(description='从 Construct 2 / 3 导出恢复 CAPX 或 C3P 工程。')
    cli.add_argument('inputs',type=Path,nargs='*',help='导出目录、data.js、data.json、ZIP 或 C3P，可输入多项')
    cli.add_argument('-o','--output',type=Path,help='输出父目录，每次都新建时间目录')
    cli.add_argument('--sdk',type=Path,help='压缩引用识别所用的 C2 安装目录或 exporters/html5，builtin 仅使用内置特征')
    cli.add_argument('--reference',type=Path,help='可选同源参考工程 CAPROJ、CAPX 或 C3P，用于补全组件和编辑器信息')
    cli.add_argument('--refs',type=Path,help='可选引用表 JS 或按下标排列的 JSON 字符串数组')
    cli.add_argument('--mapping',type=Path,help='可选额外组件和 ACE 映射 JSON')
    cli.add_argument('--addons',type=Path,help='可选扩展目录、C2 安装目录、.c2addon、.c3addon、edittime.js 或效果 XML')
    cli.add_argument('--local-preview',action='store_true',help='另存 C3 导出恢复副本，禁用已知 AJAX URL 请求与浏览器跳转')
    cli.add_argument('--no-guards',action='store_true',help='保留原有的 Function.Param 表达式')
    cli.add_argument('--zip',action='store_true',help='另生成包含 C2 目录工程或 C3P 和报告的分享包')
    cli.add_argument('--no-capx',action='store_true',help='跳过 CAPX 压缩')
    cli.add_argument('--no-addon-pack',action='store_true',help='不生成独立的兼容扩展包')
    cli.add_argument('--inspect',action='store_true',help='分析输入和组件依赖，不写工程')
    cli.add_argument('--name',help='手动指定工程名')
    cli.add_argument('--quiet',action='store_true',help='命令行处理，无窗口弹出')
    cli.add_argument('--version',action='version',version='ConstructRecover '+VERSION)
    return cli


def options(args,source):
    return Options(source,args.output,args.reference,args.refs,args.mapping,not args.no_guards,
                   args.zip,args.inspect,not args.no_capx,args.name,args.addons,not args.no_addon_pack,args.sdk,args.local_preview)


def cli(args):
    if not args.inputs:
        return 2
    ok=True
    log = print if sys.stdout else lambda *a:None
    for path in args.inputs:
        try:
            r = process(options(args,path),log)
            log(r.text)
            ok = ok and r.ok
        except Exception as exc:
            log(f'{path}  {exc}')
            ok=False
    return 0 if ok else 1


def gui(args, smoke=False):
    from desktop import gui as launch
    return launch(args, smoke)


def main():
    if sys.stdout and hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    cmd=parser()
    cmd.add_argument('--smoke-gui',action='store_true',help=argparse.SUPPRESS)
    args=cmd.parse_args()
    if args.smoke_gui:return gui(args,True)
    if args.quiet or (args.inputs and not getattr(sys,'frozen',False)):return cli(args)
    return gui(args)


if __name__=='__main__':
    raise SystemExit(main())
