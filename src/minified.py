"""Combine static evidence and call-site constraints for a single C2 export."""
from collections import defaultdict
from hashlib import sha256
import os
from pathlib import Path

from reader import compressed_refs, expect, normalize_ref, read_text
from sidmatch import calls, expressions, evidence, definition, ace_id, SECTIONS, COMMON_VALUES, SYSTEM_VALUES


def portable_sdks():
    from local_components import component_root
    config=component_root()/'sdk.txt'
    if config.is_file():
        value=config.read_text('utf-8-sig').strip()
        if value:
            sdk=sdk_folder(value)
            if sdk:
                yield sdk
    if os.name != 'nt':
        return
    import ctypes
    api = ctypes.windll.kernel32
    drives = api.GetLogicalDrives()
    for i in range(26):
        if not drives & (1 << i):
            continue
        root = Path(chr(65+i) + ':/')
        if api.GetDriveTypeW(str(root)) != 3:
            continue
        try:
            for folder in sorted(root.glob('*Construct*2*')):
                html = folder/'exporters/html5'
                if all((html/f).is_file() for f in ('system.js','commonace.js','plugins/sprite/runtime.js')) and (html/'behaviors').is_dir():
                    yield html
        except OSError:
            continue


def sdk_folder(source):
    paths=[source,os.environ.get('C2_HTML5')]
    if not source:
        paths.extend(Path(os.environ[key])/'Construct 2' for key in ('ProgramFiles','ProgramFiles(x86)') if key in os.environ)
    for value in paths:
        if value:
            for path in (Path(value),Path(value)/'exporters/html5'):
                if (path/'plugins').is_dir() and (path/'behaviors').is_dir():
                    return path
    if not source:
        return next(portable_sdks(), None)


def constraints(m):
    owners=defaultdict(set)
    shapes=defaultdict(set)
    locations=defaultdict(list)
    def receiver(i,obj,behavior):
        if obj==-1:
            owners[i].add('System')
        elif not behavior:
            owners[i].add(m.objects[obj][1])
        else:
            targets=[obj]+[g[0] for g in m.groups if obj in g[1:]]
            owners[i].update(b[1] for j in targets for b in m.objects[j][8] if b[0]==behavior)
    for sheet,bid,kind,sid,row,args in calls(m.sheets):
        idx=row[1]
        receiver(idx,row[0],row[2])
        shapes[idx].add(tuple(a[0] for a in args))
        site=[sheet,bid,sid]
        locations[idx].append(site)
        for pos,param in enumerate(args):
            for ref,x in expressions(param):
                receiver(ref,-1 if x[0]==19 else x[1],x[2] if x[0]==22 else None)
                locations[ref].append(site+[pos])
    return owners,shapes,locations


def prune(m):
    # A missing condition must never become an unconditional action. Keep the
    # complete source tree separately, including children and Else dependencies.
    def filtered(items):
        result=[]
        gap=False
        for e in items:
            if e[0]!=0:
                result.append(e)
                continue
            ids={r[1] for r in e[5]+e[6]}
            for pos,start in ((5,9),(6,5)):
                for row in e[pos]:
                    ids.update(i for i,_ in expressions(row[start:]))
            if any(not m.refs[i] for i in ids) or (gap and any(m.refs[r[1]]=='System.cnds.Else' for r in e[5])):
                m.omitted.append(e[4])
                gap=True
                continue
            gap=False
            copy=e[:]
            if len(e)>7:
                copy[7]=filtered(e[7])
            result.append(copy)
        return result
    m.original_sheets=m.sheets
    m.sheets=[[s[0],filtered(s[1]),*s[2:]] for s in m.sheets]
    m.p=m.p[:]
    m.p[6]=m.sheets
    m.warn(f'部分恢复。隔离 {len(m.omitted)} 个事件块及其子树，校验仅覆盖保留部分。原始事件见 unresolved-events.json。')


def resolve(m):
    rows=m.needed_refs
    table=compressed_refs(m.root,rows,with_path=True)
    if not table:
        return False
    symbols,path=table
    text=read_text(path)
    runtime=next((m.files.get(n) for n in ('c2runtime.js','scripts/c2runtime.js') if m.files.get(n)),path)
    if runtime!=path:
        text=read_text(runtime)+'\n'+text
    m.runtime=path.relative_to(m.root).as_posix()
    m.stats['refs']=len(symbols)
    fingerprint={'runtime_sha256':sha256(runtime.read_bytes()).hexdigest(), 'table_sha256':sha256(path.read_bytes()).hexdigest(),
                 'data_sha256':sha256(m.data.read_bytes()).hexdigest(),
                 'symbols_sha256':sha256('\n'.join(symbols).encode()).hexdigest()}
    manual={}
    if m.saved is not None:
        expect(m.saved.get('fingerprint')==fingerprint,'压缩映射与当前运行库、数据或符号表不匹配。')
        values=m.saved.get('refs')
        expect(isinstance(values,list) and len(values)==len(symbols) and all(isinstance(v,str) for v in values),'引用映射长度或类型不符。')
        manual={i:normalize_ref(v) for i,v in enumerate(values) if v}
    m.refs=['']*len(symbols)
    m.mapping_result={'format':'C2Recover-1.3','fingerprint':fingerprint,'refs':m.refs,'usage':rows}
    owners,shapes,locations=constraints(m)
    for row in rows:
        i=row['index']
        row.update(runtime_symbol=symbols[i],parameter_types=sorted(shapes[i]),locations=locations[i])
    sdk=None if str(m.sdk)=='builtin' else sdk_folder(m.sdk or m.addon_source)
    if not sdk and m.addon_source and not m.sdk:
        sdk=sdk_folder(None)
    from jsmatch import match
    js=match(text,rows,m.db,sdk)
    if sdk:
        m.mapping_result['sdk']=str(sdk)
    m.mapping_result['bundled_signatures']=True
    if sdk and ('lunarray_LiteTween' in manual.values() or any('lunarray_LiteTween' in v for v in js.values())):
        from addons import parse_addon
        for file in (sdk/'behaviors').glob('*tween*/edittime.js'):
            try:
                category,key,spec=parse_addon(read_text(file))
            except (ValueError,OSError):
                continue
            if key=='lunarray_LiteTween' and category=='behaviors' and m.db[category][key].get('compat'):
                m.db[category][key]=dict(spec,custom=True)
                m.imported.setdefault(category,{})[key]=spec
                break
    sid=evidence(m)
    constructors={r['index']:r['kind'] for r in rows if r['kind'] in ('plugin','behavior')}
    counts={}
    for row in sorted(rows,key=lambda r:r['index'] not in constructors):
        i,kind=row['index'],row['kind']
        stats=counts.setdefault(kind,dict(total=0,resolved=0,ambiguous=0,unknown=0))
        stats['total']+=1
        sources={k:sorted(set(v)) for k,v in [('AST',js.get(i,[])),('SID',sid.get(i,{})),('mapping',[manual[i]] if i in manual else [])] if v}
        options=sorted({name for values in sources.values() for name in values})
        certain={v[0] for v in sources.values() if len(v)==1}
        conflicts=[]
        if len(options)>1:
            conflicts.append('候选不一致')
        if i in manual:
            choice=manual[i]
        elif len(certain)==1:
            choice=next(iter(certain))
            if any(choice not in v for v in sources.values()):
                choice=''
        else:
            choice=''
        editor=None
        if choice and i in constructors:
            if choice not in m.db[kind+'s']:
                conflicts.append('缺少编辑器定义')
                choice=''
        elif choice:
            parts=choice.split('.')
            expected={m.refs[o] if type(o)==int else o for o in owners[i]}
            if len(parts)!=3 or SECTIONS[kind]!=parts[1] or expected!={parts[0]}:
                conflicts.append('类别或调用对象不符')
                choice=''
            else:
                owner,section,fn=parts
                behavior=any(constructors.get(o)=='behavior' for o in owners[i])
                if section=='exps':
                    valid=SYSTEM_VALUES if owner=='System' else list(m.db['behaviors' if behavior else 'plugins'][owner].get('exps',[]))+([] if behavior else COMMON_VALUES)
                    if fn not in valid:
                        conflicts.append('缺少表达式定义')
                        choice=''
                else:
                    spec=definition(m.db,owner,section,behavior).get(fn)
                    editor=ace_id(spec)
                    addon=m.db['behaviors' if behavior else 'plugins'].get(owner,{})
                    if fn in addon.get('variants',{}).get(section,{}):
                        from addons import variant
                        try:
                            entries=[variant(addon,section,fn,shape) for shape in shapes[i]]
                        except ValueError:
                            entries=[]
                        if entries:
                            ids={entry[0] for entry in entries}
                            editor=next(iter(ids)) if len(ids)==1 else None
                            row['editor_ids']=sorted(ids)
                            spec=None
                        else:
                            editor=None
                    if (owner=='lunarray_LiteTween' and section=='acts' and fn in ('Start','SetParameter')
                            and isinstance(spec,list) and spec[2] and spec[2][-1][1].lower()=='tag'
                            and shapes[i]=={(3,3) if fn=='Start' else (3,3,1,0,3)}
                            and len(spec[2])==len(next(iter(shapes[i])))+1):
                        m.tag_defaults.add(i)
                        shapes[i]={shape+(1,) for shape in shapes[i]}
                        m.warn(f'{choice} 旧版本缺少 Tag，按编辑器定义在末尾补空字符串，对应默认补间。')
                    if (editor is None and not row.get('editor_ids')) or (isinstance(spec,list) and spec[2] is not None and any(len(s)!=len(spec[2]) for s in shapes[i])):
                        conflicts.append('编辑器 ID 或参数数量不符')
                        choice=''
                        editor=None
        m.refs[i]=choice
        state='resolved' if choice else 'ambiguous' if options else 'unknown'
        stats[state]+=1
        row.update(result=choice,editor_id=editor,candidates=options,evidence=sources,sid_votes=dict(sid.get(i,{})),
                   conflicts=conflicts,status=state,confidence=('manual' if i in manual else 'high') if choice else 'unconfirmed')
    m.match_counts=counts
    if any(row['conflicts'] for row in rows):
        m.warn('候选冲突已记录在 reference-map.json 的 conflicts 和 evidence 字段，请核对。')
    missing=[i for i in constructors if not m.refs[i]]
    if missing:
        if not sdk:
            m.warn('内置特征未能确认全部组件，可补充匹配的 C2 运行库或参考工程。')
        m.block(f'组件引用待核对 {missing}。请补充 reference-map.json 中的 refs。','引用表')
    elif any(not m.refs[row['index']] for row in rows):
        prune(m)
    return True

