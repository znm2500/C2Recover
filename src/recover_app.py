"""Construct 2 and 3 restoration with staged writes and verification."""
from __future__ import annotations
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import json
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from PIL import Image
import c2_check
import c3
from project import Project
from addon_export import prepare_addons
from reader import clean_file, expect, open_input, relative

VERSION = '2.1.0'


@dataclass
class Options:
    source: Path
    output: Path | None = None
    reference: Path | None = None
    refs: Path | None = None
    mapping: Path | None = None
    guards: bool = True
    archive: bool = False
    inspect: bool = False
    capx: bool = True
    name: str | None = None
    addons: Path | None = None
    addon_pack: bool = True
    sdk: Path | None = None
    local_preview: bool = False
    compare_source: Path | None = None


@dataclass
class Result:
    ok: bool
    folder: Path
    text: str
    report: dict


def verify_folder(model, project):
    with c2_check.project_files(project) as (name,read):
        report,used = c2_check.check(name,read,model.p)
    expect(not report['additional_sids'] and not report['moved_events'] and
           report['source_events']==report['project_events'], '重建后事件层级或数量有变化，未通过验收。')
    files = {p.relative_to(model.target).as_posix():p for p in model.target.rglob('*') if p.is_file()}
    expect(set(files)==used, f'主工程引用和实际文件清单不一致 {sorted(set(files)^used)[:4]}')
    for name,path in files.items():
        if name.lower().endswith('.png'):
            with Image.open(path) as im:
                im.verify()
    for f in model.filemap:
        expect(f.read_bytes()==(model.target/'Files'/f.name).read_bytes(), f'文件内容不符 {f.name}')
    main = ET.parse(project)
    expect([v.text for v in main.findall('layout-folder/layout')]==[l[0]+'.xml' for l in model.layouts], '布局列表顺序不符')
    expect([v.text for v in main.findall('event-folder/event-sheet')]==[s[0]+'.xml' for s in model.sheets], '事件表顺序不符')
    for row in model.layouts:
        saved = ET.parse(model.target/'Layouts'/(row[0]+'.xml'))
        layers = saved.findall('layers/layer')
        expect([n.get('name') for n in layers] == [e[0] for e in row[6]], f'{row[0]} 图层顺序不符')
        for n,layer in zip(layers,row[6]):
            expect([int(v.get('uid')) for v in n.findall('instances/instance')] == [i[2] for i in layer[14]],
                   f'{row[0]} / {layer[0]} 实例顺序不符')
    return report,files


def make_archive(dest, entries):
    expect(len(entries)==len({key.casefold() for key in entries}), '压缩包存在同名文件。')
    with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
        for name,file in sorted(entries.items()):
            archive.write(file,name)
    with zipfile.ZipFile(dest) as archive:
        expect(set(archive.namelist())==set(entries),f'{dest.name} 文件数校验失败。')
        for name,file in entries.items():
            with archive.open(name) as stream, file.open('rb') as src:
                while True:
                    block = src.read(1024*1024)
                    expect(stream.read(1024*1024)==block,f'{dest.name} 成员内容不匹配 {name}')
                    if not block:
                        break
    return len(entries)


def existing_c2(file, options, stage, body, log):
    log('正在检查已有 C2 工程的文件、事件和实例…')
    with c2_check.project_files(file) as (name, read):
        check, used = c2_check.check(name, read, options.compare_source)
        title = options.name or Path(name).stem
        summary = {k: check[k] for k in ('objects', 'families', 'layouts', 'instances', 'frames')}
        summary['sheets'] = check['event_sheets']
        body.update(title=title, validation=check, summary=summary, source_events=check['project_events'],
                    warnings=check['review'])
        if options.inspect:
            body['status'] = 'inspect'
            return
        # Preserve the edited XML and every referenced asset byte-for-byte.
        slug = clean_file(title)
        root = stage/slug
        files = {}
        for key in sorted(used):
            path = root/relative(key)
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open('xb') as dest:
                dest.write(read(key))
            files[key] = path
        with c2_check.project_files(root/name) as (saved, reread):
            expect(c2_check.check(saved, reread, options.compare_source) == (check, used)
                   and all(read(k) == reread(k) for k in used), 'C2 工程副本与输入不一致。')
    body.update(project=(root/name).relative_to(stage).as_posix(), status='ok')
    package_c2(options, stage, body, slug, files, None, log)


def package_c2(options, stage, body, slug, files, model, log):
    if options.capx:
        log('正在打包并回读 CAPX…')
        dest = stage/(slug+'.capx')
        body['capx_members'] = make_archive(dest,files)
        body['capx'] = dest.name
    if options.archive:
        body['zip'] = slug+'-Recovered.zip'
        log('正在打包并回读 ZIP…')
        reports(stage,body,model)
        release = {slug+'/'+name:path for name,path in files.items()}
        for name in ('Objects.csv','Variables.csv','恢复报告.txt','report.json','reference-map.json','unresolved-events.json','TilePolygons.json'):
            if (stage/name).is_file():
                release[name] = stage/name
        make_archive(stage/body['zip'],release)


def format_report(body):
    header = {'ok':'已恢复并通过结构校验','inspect':'已完成静态分析，未生成工程','failed':'恢复未完成，未发布工程'}
    header['partial']='部分恢复，已对保留的事件和资源完成结构校验'
    lines = [f'ConstructRecover  {VERSION}',header[body['status']], '', '输入  '+body['source']]
    if body.get('matches'):
        lines+=['','压缩引用  reference-map.json']
        for kind,c in body['matches'].items():
            lines.append(f"{kind}  已确认 {c['resolved']}/{c['total']}  待核对 {c['ambiguous']}  未识别 {c['unknown']}")
    if body.get('errors'):
        lines += ['','需要处理']+['• '+str(x) for x in body['errors']]
    if body.get('project'):
        lines.extend(['打开  '+body['project']])
        if body.get('capx'):
            lines.append('单文件  '+body['capx'])
        if body.get('zip'):
            lines.append('分享包  '+body['zip'])
    existing = body.get('input_type') == 'project'
    if existing:
        lines += ['', '已有 C2 工程。仅核验并保留工程引用的文件，未重建事件或生成扩展。']
    if body.get('summary') and not existing:
        s = body['summary']
        lines += ['', '项目  '+body['title'], f"窗口  {body['window'][0]} × {body['window'][1]}    首布局  {body['first_layout'] or '默认'}",
                  f"对象  {s['objects']}    家族  {s['families']}    布局  {s['layouts']}    事件表  {s['sheets']}",
                  f"实例  {s['instances']}    全局实例  {s['global_instances']}    引用  {s['refs']}",
                  f"动画  {s.get('frames',0)} 帧    纹理  {s.get('textures',0)}    音频  {s.get('sounds',0)+s.get('music',0)}    项目文件  {s.get('files',0)}"]
        if 'inferred_object_names' in s:
            lines.append(f"推断命名  对象与家族 {s['inferred_object_names']} 个，变量 {s['inferred_variable_names']} 个。")
        if s.get('duplicate_downloads'):
            lines.append(f"依据离线清单和文件内容识别出 {s['duplicate_downloads']} 份重复下载的副本，未纳入工程。源文件保留。")
    if body.get('validation'):
        v = body['validation']
        lines += ['','校验结果', f"工程文件 {v['project_files']} 个，动作 {v['project_events']['actions']} 个。"]
        if 'source_event_ids_matched' in v:
            lines += [f"原始事件标识匹配 {v['source_event_ids_matched']} 个，事件变量匹配 {v['event_variables_matched']} 个。",
                      f"实例变量初值匹配 {v['values_matched']} 个。"]
        if body.get('capx') or body.get('zip'):
            lines.append('生成的压缩包已逐项回读并与目录内容比较。')
    if body.get('requires_addons'):
        lines += ['', 'Construct 2 需要另装的组件']
        for category, names in body['requires_addons'].items():
            lines.append({'plugins':'插件','behaviors':'行为','effects':'效果'}[category]+'  '+', '.join(names))
    if pack := body.get('addon_pack'):
        if pack.get('archive'):
            lines += ['', '兼容扩展包  '+pack['archive'],
                      '解压后按安装说明使用独立的 C2 副本。仅安装来自可信导出的组件。']
        elif pack['available']:
            lines += ['已识别可生成的兼容扩展，本次未打包。']
        for group,items in pack['missing'].items():
            lines.extend('需另行提供  '+key+'  '+why for key,why in items.items())
    if body.get('guards'):
        lines += ['','已为静态调用中可能缺参的函数加入 ParamCount 判断，缺参时返回 0。',
                  '、'.join(f'{name} × {n}' for name,n in body['guards'].items())]
    if body.get('warnings'):
        lines += ['','建议核对']+['• '+str(x) for x in body['warnings']]
    if body.get('summary') and not existing:
        lines += ['','可读名称、注释、禁用事件、原始图片质量和插件编辑期实现可能在导出时丢失。',
                  '结构检查无法验证所有表达式、动态回调和运行效果。请使用匹配的 C2 编辑器和扩展预览关键路径。']
    return '\n'.join(lines)+'\n'


def reports(folder,body,model):
    txt = c3.report(body) if body.get('engine') == 'C3' else format_report(body)
    (folder/'恢复报告.txt').write_text(txt,encoding='utf-8-sig')
    (folder/'report.json').write_text(json.dumps(body,ensure_ascii=False,indent=2),encoding='utf-8')
    if model and model.mapping_result:
        (folder/'reference-map.json').write_text(json.dumps(model.mapping_result,ensure_ascii=False,indent=2),encoding='utf-8')
        if model.original_sheets or body['status']=='failed':
            (folder/'unresolved-events.json').write_text(json.dumps({'omitted_blocks':model.omitted,'sheets':model.original_sheets or model.sheets},ensure_ascii=False),encoding='utf-8')
    elif model and model.refs:
        (folder/'references.json').write_text(json.dumps(model.refs,ensure_ascii=False,indent=2),encoding='utf-8')
    if model and model.imported:
        (folder/'addon-mapping.json').write_text(json.dumps(model.imported,ensure_ascii=False,indent=2),encoding='utf-8')
    if model and not model.mapping_result and body['status']!='ok' and isinstance(model.needed_refs,list) and model.needed_refs:
        indices = model.needed_refs
        template = {'refs':model.refs or ['']*(indices[-1]['index']+1), 'usage':indices}
        (folder/'references-needed.json').write_text(json.dumps(template,ensure_ascii=False,indent=2),encoding='utf-8')
    return txt


def process(options,log=print):
    src = Path(options.source).expanduser().resolve()
    expect(src.exists(),f'找不到输入 {src}')
    with ExitStack() as stack:
        try:
            file = stack.enter_context(open_input(src, allow_project=True))
            mode = 'c2-project' if file.suffix.lower() in ('.capx', '.caproj') else c3.detect(file)
        except Exception as exc:
            mode = 'project' if src.suffix.lower() in ('.c3p','.c3proj') else None
            return _process(options, log, src, None, mode, exc)
        return _process(options, log, src, file, mode)


def _process(options, log, src, file, mode, read_error=None):
    target = 'C3-Recovered' if mode in ('project','export') else 'C2-Recovered'
    default = (src.parent if src.is_dir() or src.suffix.lower() in ('.zip','.nw','.c3p','.capx') else src.parent.parent)/target
    out = Path(options.output).expanduser().resolve() if options.output else default
    try:
        out.mkdir(parents=True,exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix='.c2-build-',dir=out)
    except (PermissionError,OSError):
        if options.output:
            raise
        out = Path.home()/target
        out.mkdir(exist_ok=True,parents=True)
        temp = tempfile.TemporaryDirectory(prefix='.c2-build-',dir=out)
        log(f'默认目录不能写入，结果将保存在 {out}')
    model = None
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    body = {'source':src.name,'tool_version':VERSION,'status':'failed','errors':[],'engine':'C2'}
    with temp as td:
        stage = Path(td)/'new'
        stage.mkdir()
        try:
            if mode in ('project','export'):
                body.update(engine='C3', input_type=mode, warnings=[])
            if read_error:
                raise read_error
            if options.compare_source and mode != 'c2-project':
                raise ValueError('--compare-source 仅适用于已有 C2 工程。')
            if mode == 'c2-project':
                body['input_type'] = 'project'
                existing_c2(file, options, stage, body, log)
            elif mode:
                c3.recover(file, mode, options, stage, body, log)
                if not options.inspect:
                    root = (stage/body['project']).parent
                    files = {p.relative_to(root).as_posix():p for p in root.rglob('*') if p.is_file()}
                    body['c3p_members'] = make_archive(stage/body['c3p'], files)
                    for key, subfolder in (('compatibility', 'compat'), ('preview', 'preview')):
                        if body.get(key):
                            copy = stage.parent/subfolder
                            files = {p.relative_to(copy).as_posix():p for p in copy.rglob('*') if p.is_file()}
                            make_archive(stage/body[key]['c3p'], files)
                    if options.archive:
                        body['zip'] = root.name+'-Recovered.zip'
                        reports(stage,body,None)
                        make_archive(stage/body['zip'], {p.name:p for p in stage.iterdir() if p.is_file()})
            else:
                log('正在读取 C2 导出数据和引用表…')
                model = Project(file, refs_file=options.refs, reference=options.reference,addons=options.addons,
                                mapping=options.mapping,guards=options.guards,name=options.name,sdk=options.sdk)
                model.analyze()
                body.update(model.body())
                if not model.errors:
                    log(f'{model.title}  ·  {len(model.layouts)} 个布局，{len(model.sheets)} 张事件表')
                    if model.addons:
                        log('正在核对第三方插件、行为、效果和运行依赖…')
                        body['addon_pack'] = prepare_addons(model,stage,options.addon_pack and not options.inspect)
                    if options.inspect:
                        body['status'] = 'inspect'
                    else:
                        project = model.write(stage,log)
                        log('正在逐项比对源数据、工程引用、图片和实例初值…')
                        validation, files = verify_folder(model,project)
                        body.update(model.body())
                        body.update(project=project.relative_to(stage).as_posix(),validation=validation)
                        if any(o[13] for o in model.objects):
                            poly = {model.names[i]:o[13] for i,o in enumerate(model.objects) if o[13]}
                            (stage/'TilePolygons.json').write_text(json.dumps(poly,ensure_ascii=False),encoding='utf-8')
                        body['status'] = 'partial' if model.omitted else 'ok'
                        package_c2(options, stage, body, model.slug, files, model, log)
        except Exception as exc:
            if model:
                body.update(model.body())
            body['status'] = 'failed'
            message = str(exc) or type(exc).__name__
            if isinstance(exc,(KeyError,IndexError,TypeError,AttributeError)):
                message = f'当前导出格式或映射不兼容，{type(exc).__name__} {message}'
            body['errors'].append((model.location+'  ' if model else '')+message)
        if body['status']=='failed':
            for key in ('project','capx','c3p','zip','capx_members','c3p_members','validation','addon_pack','compatibility','preview'):
                body.pop(key,None)
            stage = Path(td)/'diagnostic'
            stage.mkdir()
        txt = reports(stage,body,model)
        label = {'failed':'需核对','ok':'恢复','partial':'部分恢复','inspect':'分析'}[body['status']]
        title = model.slug if model else clean_file(body.get('title') or src.stem)
        final = out/f'{title}-{label}-{stamp}'
        expect(not final.exists(),f'输出目录已存在 {final}')
        stage.rename(final)
    log(f'{label}结果已写入 {final}')
    return Result(body['status'] in ('ok','inspect'),final,txt,body)
