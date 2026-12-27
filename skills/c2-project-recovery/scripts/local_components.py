"""Select matching local editor components without running add-on code."""
from pathlib import Path
import json, sys, re
from events import children
from reader import expect
from addons import parse_addon, editor_text, TOKEN
from functools import lru_cache


def component_root():
    return (Path(sys.executable).parent if getattr(sys,'frozen',False)
            else Path(__file__).resolve().parents[1])/'C2Components'


@lru_cache(maxsize=1024)
def read_definition(path, stamp, common_stamp):
    return parse_addon(editor_text(path))


def installed(sdk):
    for group in ('plugins','behaviors'):
        for path in sorted((sdk/group).glob('*/edittime.js')):
            try:
                if not path.resolve().is_relative_to(sdk) or not path.with_name('runtime.js').is_file():
                    continue
                common=path.with_name('common.js')
                kind,key,spec=read_definition(path,path.stat().st_mtime_ns,
                                              common.stat().st_mtime_ns if common.exists() else None)
                if kind==group:
                    yield group,key,spec,path.parent
            except (ValueError,IndexError,TypeError,OSError):
                continue


def load_installed(model):
    from minified import sdk_folder
    if str(model.sdk)=='builtin':
        return
    source=model.sdk or model.addon_source
    config=component_root()/'sdk.txt'
    if not source and config.is_file():
        source=config.read_text('utf-8-sig').strip()
    if not source:
        return
    sdk=sdk_folder(source)
    if not sdk:
        return
    sdk=sdk.resolve()
    if sdk.parent.name.lower()=='exporters':
        model.effects_root=sdk.parent.parent/'effects'
    found={}
    for group,key,spec,folder in installed(sdk):
        if key in model.db[group]:
            continue
        pair=group,key
        if pair in found:
            found[pair]=None
        else:
            found[pair]=(spec,folder)
    for (group,key),item in found.items():
        if item:
            spec,folder=item
            model.db[group][key]=dict(spec,custom=True,installed=True)
            model.local_components[group,key]=folder



def repair_numbers(model):
    slots = []
    for sheet in model.sheets:
        for event in children(sheet[1]):
            if event[0] == 0:
                slots.append((event,4))
                if not event[1]:
                    slots.extend((c,7) for c in event[5])
                slots.extend((a,3) for a in event[6])
            elif event[0] == 1:
                slots.append((event,6))
    for label,rows,start in [('SID',slots,910000000000000),
                             ('UID',[(x,2) for x in model.instances],0)]:
        used = {r[i] for r,i in rows}
        seen = set()
        number = start or max(used,default=-1)+1
        for row,index in rows:
            value = row[index]
            if value in seen:
                while number in used:
                    number += 1
                row[index] = number
                model.warn(f'重复 {label} {value} 已重新编号为 {number}，请核对按编号引用的事件。')
                number += 1
            seen.add(value)


def select_components(model):
    root = component_root()
    definitions = root/'definitions.json'
    catalog = json.loads(definitions.read_bytes()) if definitions.is_file() else {}
    for group in ('plugins','behaviors'):
        for key in model.components[group]:
            if not re.fullmatch(r'[A-Za-z0-9_-]+',key):
                continue
            spec = catalog.get(group,{}).get(key)
            current = model.db[group].get(key,{})
            if not spec:
                continue
            folder = root/group/key
            if not (folder/'edittime.js').is_file() or not (folder/'runtime.js').is_file():
                continue
            if key == 'lunarray_LiteTween':
                sizes = {len(a[5]) for sh in model.sheets for e in children(sh[1])
                         if e[0]==0 for a in e[6] if len(a)>5 and
                         model.ref(a[1])==key+'.acts.SetTarget'}
                if sizes and sizes!={3}:
                    continue
                if not sizes and not re.search(r'Exps\.prototype\.Value\s*=\s*function\s*\(\s*ret\s*\)',
                                               model.runtime_code):
                    continue
            if key=='SpriteFontPlus':
                counts = {len(x[5]) for x in model.instances if model.ref(model.objects[x[1]][1])==key}
                if counts and counts!={14}:
                    continue
            if current.get('custom') and any(current.get(k)!=spec.get(k) for k in ('props','acts','cnds','exps')):
                continue
            if current and not current.get('custom') and not current.get('compat'):
                continue
            model.db[group][key]=dict(spec,custom=True)
            model.local_components[group,key]=folder
            if key=='lunarray_LiteTween':
                model.component_ids[group,key]='GTT_LiteTween17'
                model.warn('已匹配无 Tag 的 LiteTween 1.7，请安装扩展包中的 GTT_LiteTween17。')
    if model.addon_source:
        source=Path(model.addon_source)
        for file in ([source] if source.is_file() else source.rglob('edittime.js')):
            if file.name.lower()!='edittime.js' or not (file.parent/'runtime.js').is_file():
                continue
            try:
                group,key,parsed=parse_addon(editor_text(file))
            except (ValueError,IndexError,TypeError):
                continue
            spec=model.db[group].get(key,{})
            if spec.get('custom') and all(spec.get(k)==parsed.get(k) for k in ('props','acts','cnds','exps')):
                model.local_components.setdefault((group,key),file.parent)


def package(model,group,key):
    folder=model.local_components[group,key]
    alias=model.component_ids.get((group,key),key)
    expect(re.fullmatch(r'[A-Za-z0-9_-]+',alias),'无效扩展 ID')
    files={}
    edit=(folder/'edittime.js').read_text('utf-8-sig')
    edit_tokens=' '.join(m[0] for m in TOKEN.finditer(edit) if not m[0].startswith(('//','/*')))
    deps=re.findall(r'"dependency"\s*:\s*"([^"]+)"',edit_tokens)
    names={'edittime.js','runtime.js','common.js','PluginIcon.ico','font.png'}
    for dep in deps:
        for name in dep.split(';'):
            name=name.strip()
            if not name:
                continue
            expect(re.fullmatch(r'[\w .+-]+',name) and (folder/name).is_file(),'缺少扩展依赖 '+name)
            names.add(name)
    for name in sorted(names):
        f=folder/name
        if f.is_file() and f.resolve().parent==folder.resolve():
            data=f.read_bytes()
            if alias!=key and name.endswith('.js'):
                data=data.replace(key.encode(),alias.encode())
                if name=='edittime.js':
                    data=re.sub(rb'("name"\s*:\s*)"[^"]+"',rb'\1"GTT LiteTween 1.7"',data,count=1)
            files[name]=data
    expect(files.get('runtime.js') and files.get('edittime.js'),'缺少运行或编辑器文件')
    expect(alias.encode() in files['runtime.js'] and alias.encode() in files['edittime.js'],'扩展 ID 与文件不符')
    return {f'exporters/html5/{group}/{alias}/{n}':b for n,b in files.items()}


def select_effects(model):
    import xml.etree.ElementTree as ET
    from addons import parse_effect
    root=getattr(model,'effects_root',None)
    if not root or not root.is_dir() or not model.fxids:
        return
    pairs={}
    for xml in root.rglob('*.xml'):
        fx=xml.with_suffix('.fx')
        if not fx.is_file() or not all(f.resolve().is_relative_to(root) for f in (xml,fx)):
            continue
        try:
            _,key,spec=parse_effect(xml.read_text('utf-8-sig'))
        except (OSError,ValueError,ET.ParseError):
            continue
        if key in model.fxids:
            pairs[key]=(spec,xml) if key not in pairs else None
    for key,item in pairs.items():
        if item is None:
            model.warn(f'本机存在重复特效 {key}，请核对版本。')
            continue
        spec,xml=item
        current=model.db['effects'].get(key,{})
        if current.get('custom') and any(current.get(k)!=spec.get(k) for k in spec):
            continue
        if current and not current.get('custom') and current.get('params')==spec['params']:
            continue
        model.db['effects'][key]=dict(spec,custom=True)
        model.local_components['effects',key]=xml


def local_effect_files(xml):
    return {'effects/'+f.name:f.read_bytes() for f in (xml,xml.with_suffix('.fx'))}
