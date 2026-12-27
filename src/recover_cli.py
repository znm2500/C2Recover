"""Console entry point and shared arguments for ConstructRecover."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from recover_app import VERSION, Options, process


def argument_path(value):
    if not value.strip():
        raise argparse.ArgumentTypeError('路径不能为空')
    return Path(value)


class CommandParser(argparse.ArgumentParser):
    machine = False

    def error(self, message):
        if self.machine:
            raise ValueError(message)
        super().error(message)


def parser(*, console=False):
    cli = CommandParser(allow_abbrev=not console, description='从 Construct 2 / 3 导出恢复 CAPX 或 C3P 工程。')
    cli.add_argument('inputs',type=argument_path,nargs='*',help='导出目录、data.js、data.json、ZIP、CAPROJ、CAPX 或 C3P，可输入多项')
    cli.add_argument('-o','--output',type=argument_path,help='输出父目录，每次都新建时间目录')
    cli.add_argument('--sdk',type=argument_path,help='压缩引用识别所用的 C2 安装目录或 exporters/html5，builtin 仅使用内置特征')
    cli.add_argument('--reference',type=argument_path,help='可选同源参考工程 CAPROJ、CAPX 或 C3P，用于补全组件和编辑器信息')
    cli.add_argument('--compare-source',type=argument_path,help='校验已有 C2 工程时，对照同一次导出的 data.js 核对事件和初值')
    cli.add_argument('--refs',type=argument_path,help='可选引用表 JS 或按下标排列的 JSON 字符串数组')
    cli.add_argument('--mapping',type=argument_path,help='可选额外组件和 ACE 映射 JSON')
    cli.add_argument('--addons',type=argument_path,help='可选扩展目录、C2 安装目录、.c2addon、.c3addon、edittime.js 或效果 XML')
    cli.add_argument('--local-preview',action='store_true',help='另存 C3 导出恢复副本，禁用已知 AJAX URL 请求与浏览器跳转')
    cli.add_argument('--no-guards',action='store_true',help='保留原有的 Function.Param 表达式')
    cli.add_argument('--zip',action='store_true',help='另生成包含 C2 目录工程或 C3P 和报告的分享包')
    cli.add_argument('--no-capx',action='store_true',help='跳过 CAPX 压缩')
    cli.add_argument('--no-addon-pack',action='store_true',help='不生成独立的兼容扩展包')
    cli.add_argument('--inspect',action='store_true',help='分析输入和组件依赖，不写工程')
    cli.add_argument('--name',help='手动指定工程名')
    if console:
        cli.add_argument('--json',action='store_true',help='仅输出一个 UTF-8 JSON 对象')
        cli.add_argument('--request',metavar='FILE',help='读取 JSON 请求，- 表示标准输入；自动输出 JSON')
        cli.add_argument('--schema',action='store_true',help='输出 JSON 请求格式和退出码')
    cli.add_argument('--quiet',action='store_true',help='命令行处理，无窗口弹出')
    cli.add_argument('--version',action='version',version='ConstructRecover '+VERSION)
    return cli


def options(args,source):
    return Options(source, output=args.output, reference=args.reference, refs=args.refs, mapping=args.mapping,
                   guards=not args.no_guards, archive=args.zip, inspect=args.inspect, capx=not args.no_capx,
                   name=args.name, addons=args.addons, addon_pack=not args.no_addon_pack,
                   sdk=args.sdk, local_preview=args.local_preview, compare_source=args.compare_source)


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


SCHEMA_VERSION = 1
PATHS = ('output', 'sdk', 'reference', 'refs', 'mapping', 'addons', 'compare_source')
SWITCHES = ('zip', 'local_preview', 'no_guards', 'no_capx', 'no_addon_pack')
STATUS = ('ok', 'inspect', 'partial', 'failed')
EXITS = {0: 'all ok or inspected', 1: 'one or more partial or failed', 2: 'invalid arguments or request'}
DIAGNOSTICS = ('reference-map.json', 'references-needed.json', 'unresolved-events.json',
               'unresolved-properties.json', 'extra-data.json', 'addon-mapping.json', 'references.json',
               'Objects.csv', 'Variables.csv', 'TilePolygons.json')


def schema():
    string = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
    return {
        'request': {
            'type': 'object', 'required': ['action', 'inputs'], 'additionalProperties': False,
            'properties': {
                'action': {'enum': ['inspect', 'recover']},
                'inputs': {'type': 'array', 'minItems': 1, 'items': string},
                'name': string, **dict.fromkeys(PATHS, string),
                **dict.fromkeys(SWITCHES, {'type': 'boolean', 'default': False}),
            },
        },
        'statuses': STATUS, 'exit_codes': EXITS,
        'example': {'action': 'inspect', 'inputs': ['./www', './game.zip'], 'output': './results'},
        'paths_relative_to': 'working directory',
    }


def unique_fields(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f'重复的 JSON 字段 {key}')
        data[key] = value
    return data


def read_request(location):
    raw = sys.stdin.buffer.read() if location == '-' else Path(location).read_bytes()
    data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique_fields)
    if not isinstance(data, dict):
        raise ValueError('请求必须是 JSON 对象')
    unknown = data.keys() - schema()['request']['properties'].keys()
    if unknown:
        raise ValueError('未知字段 '+', '.join(sorted(unknown)))
    if data.get('action') not in ('inspect', 'recover'):
        raise ValueError('action 必须为 inspect 或 recover')
    if not isinstance(data.get('inputs'), list) or not data['inputs']:
        raise ValueError('inputs 必须为非空路径数组')
    for key in SWITCHES:
        if key in data and not isinstance(data[key], bool):
            raise ValueError(f'{key} 必须为布尔值')
    for key in (*PATHS, 'name'):
        if key in data:
            check_string(key, data[key])
    for value in data['inputs']:
        check_string('inputs', value)
    return argparse.Namespace(inputs=[Path(p) for p in data['inputs']], inspect=data['action']=='inspect',
                              name=data.get('name'), **{k: Path(data[k]) if k in data else None for k in PATHS},
                              **{k: data.get(k, False) for k in SWITCHES})


def check_string(field, value):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ValueError(f'{field} 必须为非空字符串')
    value.encode('utf-8')


def artifacts(folder, report):
    # Return only files actually emitted by this job, never a path guessed from a title.
    files = {'report': 'report.json', 'text_report': '恢复报告.txt'}
    for name in DIAGNOSTICS:
        if (folder/name).is_file():
            files[Path(name).stem.replace('-', '_').lower()] = name
    for key in ('project', 'capx', 'c3p', 'zip'):
        if report.get(key):
            files[key] = report[key]
    for key, member in [('preview', 'c3p'), ('compatibility', 'c3p'), ('addon_pack', 'archive')]:
        if path := report.get(key, {}).get(member):
            files[key] = path
    return {key: str(folder/name) for key, name in files.items() if (folder/name).is_file()}


def summarize(source, result):
    report = result.report
    folder = result.folder.resolve()
    files = artifacts(folder, report)
    pack = report.get('addon_pack', {})
    omitted = report.get('omitted_blocks', 0)
    validation = report.get('validation', {})
    warnings, errors = report.get('warnings', []), report.get('errors', [])
    missing = list(report.get('missing_addons', []))
    for group in pack.get('missing', {}).values():
        missing.extend(group.keys())
    item = {
        'input': str(source.expanduser().absolute()), 'status': report['status'],
        'engine': report['engine'], 'title': report.get('title'),
        'input_type': report.get('input_type', 'export'), 'folder': str(folder),
        'entry': files.get('c3p') or files.get('capx') or files.get('project'), 'files': files,
        'summary': report.get('summary', {}), 'source_events': report.get('source_events', {}),
        'validation': {key: validation[key] for key in ('project_files', 'source_event_ids_matched',
                                                       'event_variables_matched', 'values_matched') if key in validation},
        'omitted_blocks': len(omitted) if isinstance(omitted, list) else omitted,
        'unknown_properties': len(report.get('unknown_properties', [])),
        'extra_data': bool(report.get('extra_data')), 'missing_addons': missing,
        'error_count': len(errors), 'warning_count': len(warnings),
        'errors': [str(e)[:512] for e in errors[:5]], 'warnings': [str(w)[:512] for w in warnings[:5]],
    }
    for key in ('requires_addons', 'bundled_addons', 'matches'):
        if report.get(key):
            item[key] = report[key]
    if report.get('preview'):
        item['disabled_actions'] = report['preview']['disabled_actions']
    return item


def emit(payload, code=0):
    print(json.dumps({'schema_version': SCHEMA_VERSION, 'version': VERSION, 'exit_code': code, **payload},
                     ensure_ascii=False, separators=(',', ':'), allow_nan=False))
    return code


def machine_run(args):
    counts = dict.fromkeys(STATUS, 0)
    items = []
    for path in args.inputs:
        try:
            result = process(options(args, path), lambda _: None)
            item = summarize(path, result)
        except Exception as exc:
            item = {'input': str(path.absolute()), 'status': 'failed', 'engine': None,
                    'folder': None, 'entry': None, 'files': {}, 'error_count': 1,
                    'errors': [(str(exc) or type(exc).__name__)[:512]], 'warning_count': 0, 'warnings': []}
        items.append(item)
        counts[item['status']] += 1
    code = 1 if counts['partial'] or counts['failed'] else 0
    return emit({'action': 'inspect' if args.inspect else 'recover', 'ok': code == 0,
                 'counts': counts, 'results': items}, code)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    argv = sys.argv[1:] if argv is None else argv
    flags = argv[:argv.index('--')] if '--' in argv else argv
    cmd = parser(console=True)
    cmd.machine = any(a in ('--json', '--request', '--schema') or a.startswith('--request=') for a in flags)
    try:
        if cmd.machine and ('-h' in flags or '--help' in flags):
            return emit({'help': cmd.format_help(), **schema()})
        if '--schema' in flags:
            if any(a not in ('--schema', '--json') for a in argv):
                raise ValueError('--schema 请单独使用')
            return emit(schema())
        if '--version' in flags and cmd.machine:
            if any(a not in ('--version', '--json') for a in argv):
                raise ValueError('--version 请单独使用')
            return emit({'name': 'ConstructRecover CLI'})
        args = cmd.parse_intermixed_args(argv)
        if args.request is not None:
            words = [a for a in argv if a != '--json']
            if words not in (['--request', args.request], ['--request='+args.request]):
                raise ValueError('--request 不能与输入路径或恢复参数混用')
            args = read_request(args.request)
        if not args.inputs:
            cmd.error('请提供输入路径，或使用 --help 查看帮助')
    except (OSError, ValueError, RecursionError) as exc:
        if not cmd.machine:
            cmd.error(str(exc))
        return emit({'ok': False, 'error': {'code': 'invalid_request', 'message': str(exc)[:512]}, 'results': []}, 2)
    return machine_run(args) if cmd.machine else cli(args)


if __name__ == '__main__':
    raise SystemExit(main())
