"""Static extraction of supported add-ons from a local, readable Construct 2 runtime.

Game code is data here. Only known editor declarations can be generated. Third-party
JavaScript goes in a separate optional archive, never the project or the app folder.
"""
from __future__ import annotations
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image, ImageDraw
from addons import TOKEN, parse_addon, parse_effect
from compat import SPECS, declarations
from reader import expect, path_part, read_text


SHADER_HEAD = re.compile(r'''(?m)^[ \t]*cr\.shaders\[(["'])([\w-]+)\1\]\s*=\s*\{\s*src\s*:\s*''')
SHADER_JOIN = re.compile(r'''\s*\.join\(\s*(["'])\\n\1\s*\)\s*,''')
SHADER_FIELD = re.compile(r'\s*([a-zA-Z]+)\s*:\s*(true|false|-?\d{1,6})\s*,')
SHADER_PARAMS = re.compile(r'\s*parameters\s*:\s*')
SHADER_FLAGS = {'extendBoxHorizontal','extendBoxVertical','crossSampling','preservesOpaqueness','animated','blendsBackground'}
START = re.compile(r'(?m)^[ \t]*cr\.(plugins_|behaviors)\.(\w+)\s*=\s*function\s*\(\s*runtime\s*\)')
FINISH = re.compile(r'(?m)^\}\s*(?:\(\s*\)\s*\)|\)\s*\(\s*\))\s*;[ \t]*$')
PREFIX = {
    'SkymenSFPlusPLus': ('jText',r'''^var\s+jText\s*=\s*['"]["']\s*;'''),
    'SkymenSFPPP': ('EasingFunctions',r'^var\s+EasingFunctions\s*=\s*\{'),
    'ValerypopoffEase': ('__CONSTRUCT2_RUNTIME2__',r'^var\s+__CONSTRUCT2_RUNTIME2__\s*=\s*true\s*;'),
    'ValerypopoffJSPlugin': ('__CONSTRUCT2_RUNTIME2__',r'^var\s+__CONSTRUCT2_RUNTIME2__\s*=\s*true\s*;'),
    'Tween': ('Tween.',r'^var\s+Tween\s*=\s*\[\s*\]\s*;'),
    'lunarray_LiteTween': ('TweenObject',r'^var\s+easeOutBounceArray\s*=\s*\[\s*\]\s*;')
}
TITLES = {'plugins':'插件','behaviors':'行为','effects':'效果'}
COMMON_EXPRESSIONS = set('X Y dt Width Height BBoxLeft BBoxTop BBoxRight BBoxBottom Angle Count PickedCount '
                         'UID IID AsJSON Opacity LayerNumber LayerName ZIndex'.split())


def runtime_text(model):
    # Do not collect code from a different project supplied as an external reference table.
    for name in ('c2runtime.js','scripts/c2runtime.js'):
        f = model.files.get(name)
        if f:
            try:
                return read_text(f)
            except (UnicodeError,OSError) as exc:
                model.warn(f'不能读取本地 {name}，兼容扩展可能不完整。{exc}')
    return ''


def shader_at(text,start,*,inactive=None):
    """Read one C2 array-of-lines declaration, without scanning into the next effect."""
    decoder = json.JSONDecoder()
    lines,pos = decoder.raw_decode(text,start)
    expect(isinstance(lines,list) and lines and all(isinstance(v,str) for v in lines),'着色器源码需要字符串数组。')
    join = SHADER_JOIN.match(text,pos)
    expect(join,'无法识别着色器换行符。')
    pos = join.end()
    flags = {}
    while field := SHADER_FIELD.match(text,pos):
        key,val = field.groups()
        expect(key in SHADER_FLAGS and key not in flags,'未知或重复的效果设置 '+key)
        expect(val.lstrip('-').isdecimal()==key.startswith('extendBox'),'错误的效果设置 '+key)
        flags[key] = val
        pos = field.end()
    head = SHADER_PARAMS.match(text,pos)
    expect(head,'缺少着色器参数列表。')
    params,pos = decoder.raw_decode(text,head.end())
    expect(isinstance(params,list) and re.match(r'\s*,?\s*\}',text[pos:pos+128]),'无法识别着色器结尾。')
    code = '\n'.join(lines)
    expect(re.search(r'\bvoid\s+main\s*\(',code) and '\x00' not in code,'着色器缺少可读入口。')
    flags.setdefault('blendsBackground',str(bool(re.search(r'\bsamplerBack\b',code))).lower())
    seen = set()
    missing = []
    for item in params:
        expect(isinstance(item,list) and len(item)==3 and isinstance(item[0],str) and
               re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',item[0]) and item[2] in (0,1),'不支持的效果参数格式。')
        name = item[0]
        uniform = r'\buniform\s+(?:(?:lowp|mediump|highp)\s+)?float\s+[^;{}]*\b'+name+r'\b[^;{}]*;'
        expect(name.casefold() not in seen,'效果参数重复 '+name)
        if not re.search(uniform,code):
            missing.append(name)
        seen.add(name.casefold())
    if missing:
        # Some exports pair a whole parameter table with a different shader. Preserve
        # the original, inactive controls, never rebind them to unrelated uniforms.
        declared = re.findall(r'\buniform\s+(?:(?:lowp|mediump|highp)\s+)?float\s+(\w+)\s*;',code)
        controls = set(declared) - {'pixelWidth','pixelHeight','seconds','layerScale','layerAngle'}
        identifiers = set(re.findall(r'\w+',code))
        expect(inactive is not None and len(missing)==len(params)==len(controls)>1 and
               all(name not in identifiers and not name.startswith('gl_') for name in missing),
               '效果参数未声明 '+missing[0])
        inactive.extend(missing)
        code += '\n' + '\n'.join('uniform mediump float '+name+';' for name in missing)
    return code,flags,params


def resolve_effects(model):
    """Recover uniform order for unknown shaders only. Explicit mappings always win."""
    model.shaders = {}
    model.inactive_effect_parameters = {}
    known = model.db['effects']
    wanted = {k for k in model.fxids if k not in known or known[k].get('compat') or known[k].get('custom')}
    if not wanted:
        return
    text = model.runtime_code
    found = defaultdict(list)
    for head in SHADER_HEAD.finditer(text):
        if head[2] in wanted:
            found[head[2]].append(head.end())
    for key,starts in found.items():
        try:
            expect(path_part(key) and re.fullmatch('[A-Za-z0-9_-]{1,96}',key),'效果 ID 不支持写入文件。')
            expect(len(starts)==1,'同一 ID 对应多份着色器。')
            inactive = []
            shader = shader_at(text,starts[0],inactive=inactive)
            spec = dict(name=key,author='C2Recover',compat=True,params=[p[0] for p in shader[2]])
            if key in known and known[key].get('custom'):
                # A saved compatibility mapping may be reused only with identical uniform order.
                if key=='seamlessmask' and not known[key].get('compat') and known[key].get('params')==spec['params']:
                    model.shaders[key]=shader
                    continue
                if not known[key].get('compat') or any(known[key].get(field)!=spec[field] for field in ('name','author','params')):
                    continue
            known[key] = spec
            model.shaders[key] = shader
            if inactive:
                model.inactive_effect_parameters[key] = inactive
                model.warn(f'效果 {key} 的参数表与着色器完全不匹配。保留原值并补充未使用的 uniform 声明，以下参数仍不生效：'+', '.join(inactive))
        except (ValueError,TypeError,RecursionError) as exc:
            model.warn(f'无法提取效果 {key}，请提供对应的 XML。{exc}')


def effect_files(key,shader,meta):
    code,flags,params = shader
    xml = ET.Element('c2effect')
    for k,v in [('id',key),('name',meta['name']),('category','C2Recover'),('description',key),('author',meta['author'])]:
        ET.SubElement(xml,k).text = v
    for field,value in flags.items():
        ET.SubElement(xml,re.sub('[A-Z]',lambda m:'-'+m[0].lower(),field)).text = value
    entries = ET.SubElement(xml,'parameters')
    for uniform,_,percent in params:
        item = ET.SubElement(entries,'param')
        for k,v in [('name',uniform),('description',uniform),('type','percent' if percent else 'float'),
                    ('initial','0'),('uniform',uniform)]:
            ET.SubElement(item,k).text = v
    ET.indent(xml)
    definition = ET.tostring(xml,encoding='utf-8',xml_declaration=True)
    group,ident,parsed = parse_effect(definition)
    expect(group=='effects' and ident==key and parsed['params']==meta['params'],'效果回读不匹配。')
    return {'effects/'+key+'.xml':definition,'effects/'+key+'.fx':code.encode('utf-8')}


def runtime_blocks(text):
    starts = list(START.finditer(text))
    results = defaultdict(list)
    for i,start in enumerate(starts):
        key = start[2]
        if key not in SPECS:
            continue
        category = 'plugins' if start[1]=='plugins_' else 'behaviors'
        prev = starts[i-1].end() if i else 0
        end = starts[i+1].start() if i+1<len(starts) else len(text)
        results[category,key].append((prev,start.start(),end))
    return results


def component_code(text,indices,key):
    expect(len(indices)==1,'未找到唯一的可读组件代码。')
    prev,start,end = indices[0]
    finish = FINISH.search(text,start,end)
    expect(finish,'未能确认组件脚本的结尾。')
    if key=='Rex_audio_helper' and '.TaskMgrKlass' in mask_literals(text[start:finish.end()]):
        # The task manager is a second registration closure, not a separate plugin.
        helper = re.compile(r'\s*\(function\s*\(\s*\)\s*\{\s*cr\.plugins_\.Rex_audio_helper\.TaskMgrKlass\s*=\s*function\b')
        head = helper.match(text,finish.end(),end)
        finish = head and FINISH.search(text,head.end(),end)
        expect(finish,'缺少完整的音频组件 TaskMgrKlass。')
    body = text[start:finish.end()]
    # These components all use the C2 constructor + registration closure convention.
    # Reject truncated sections rather than swallowing the end of another declaration.
    clean = mask_literals(body)
    expect(re.search(r'\}\s*;\s*\(function\s*\(\s*\)\s*\{',clean) and key+'.prototype' in clean
           and all(re.search(r'\.'+name+r'\s*=\s*function\b',clean) for name in ('Type','Instance')),
           '组件注册代码不完整。')
    expect(clean.count('{')==clean.count('}'),'组件代码不完整，无法确认作用域。')
    if key in PREFIX:
        marker,pattern = PREFIX[key]
        if marker in body:
            heads = list(re.compile(pattern,re.M).finditer(text,prev,start))
            expect(len(heads)==1,'未能确定共享代码 '+marker+' 的起点。')
            start = heads[0].start()
    script = text[start:finish.end()]+'\n'
    expect(len(START.findall(script))==1 and 'getObjectRefTable' not in script and 'cr.shaders[' not in script,
           '组件边界不明确。')
    return script


def mask_literals(script):
    # Keep whitespace and punctuation, but never accept a method found only in a comment/string.
    return TOKEN.sub(lambda m: ' ' if m[0].startswith(('//','/*',"'",'"')) else m[0],script)


def methods(script):
    script = mask_literals(script)
    result = {}
    for kind in ('cnds','acts','exps'):
        cls = kind.capitalize()
        pattern = r'\b(?:'+cls+r'\.prototype\.|'+kind+r'\.)(\w+)\s*=\s*function\b'
        names = set(re.findall(pattern,script))
        # Some plugins install all functions from a named object literal.
        obj = re.search(r'\bvar\s+'+cls+r'Object\s*=\s*\{',script)
        if obj:
            tail = re.split(r'\bfor\s*\(\s*var\s+\w+\s+in\s+'+cls+r'Object\b',script[obj.end():],1)[0]
            names.update(re.findall(r'\b(\w+)\s*:\s*function\b',tail))
        result[kind] = names
    return result


def plugin_files(model,category,key,meta,blocks):
    if (category,key) in getattr(model,'local_components',{}):
        from local_components import package
        return package(model,category,key)
    expect(key in SPECS and meta.get('compat'),'使用外部定义，仍需安装对应的原版组件。')
    script = component_code(model.runtime_code,blocks.get((category,key),[]),key)
    available = methods(script)
    spec = SPECS[key]
    editor_id = model.component_ids.get((category,key),key)
    if editor_id!=key:
        expect(editor_id==spec.get('alias') and category=='behaviors','未知行为别名。')
        script = re.sub(r'\bcr\.behaviors\.'+re.escape(key)+r'\b','cr.behaviors.'+editor_id,script)
    data = {'runtime.js':script.encode('utf-8'),'common.js':b'// C2Recover compatibility addon\n'}
    if spec.get('dependency'):
        dep = spec['dependency']
        f = model.files.get(dep) or model.files.get('scripts/'+dep)
        expect(f and 0<f.stat().st_size<=32*1024*1024,'缺少可用的组件依赖 '+dep+'，请保留原导出文件。')
        data[dep] = f.read_bytes()
        if key=='UT_MoblieKeyboard':
            expect(b'MCK' in data[dep] and b'attach' in data[dep] and b'onReady' in data[dep],
                   'controls.js 缺少可识别的移动键盘接口，请核对版本。')
    if spec.get('texture'):
        png = io.BytesIO()
        Image.new('RGBA',(16,16)).save(png,'PNG')
        data['font.png'] = png.getvalue()
    edit = declarations(key,available,editor_id=editor_id)
    cat,ident,parsed = parse_addon(edit)
    expect(cat==category and ident==editor_id and parsed['props']==meta['props'],'属性回读与映射不一致。')
    for record in model.needed_refs:
        ref = model.ref(record['index'])
        if not ref.startswith(key+'.'):
            continue
        parts = ref.split('.')
        if len(parts)!=3:
            continue
        _,kind,fn = parts
        if kind not in available:
            continue
        if kind=='exps':
            # Standard C2 expressions (e.g. Sprite.X) are supplied by the editor.
            if (fn not in COMMON_EXPRESSIONS or fn in meta[kind] or fn in available[kind] or
                    category=='behaviors' or meta.get('flags')==1):
                expect(fn in parsed[kind],'表达式未能匹配 '+fn)
        elif fn in meta[kind]:
            expect(parsed[kind].get(fn)==meta[kind][fn],'条件或动作未能匹配 '+fn)
    data['edittime.js'] = edit.encode('utf-8')
    icon = Image.new('RGBA',(48,48),'#17344e')
    draw = ImageDraw.Draw(icon)
    color = '#80dacc' if category=='plugins' else '#f3cb7b'
    draw.rounded_rectangle((6,6,41,41),radius=7,outline=color,width=3)
    draw.text((24,24),key[:2].upper(),anchor='mm',fill='white')
    out = io.BytesIO()
    icon.save(out,format='ICO',bitmap_format='bmp',sizes=[(16,16),(32,32),(48,48)])
    data['PluginIcon.ico'] = out.getvalue()
    return {f'exporters/html5/{category}/{editor_id}/{k}':v for k,v in data.items()}


def prepare_addons(model,stage,write_pack):
    """Verify each component separately. Missing runtimes cannot become placeholder addons."""
    blocks = runtime_blocks(model.runtime_code)
    included,missing,files = {},{},{}
    mapping = {}
    seen = set()
    for group,keys in model.addons.items():
        for key in keys:
            meta = model.db[group][key]
            editor_id = model.component_ids.get((group,key),key)
            mapping.setdefault(group,{})[key] = {k:v for k,v in meta.items() if k not in ('custom','installed')}
            try:
                if group=='effects' and (group,key) in model.local_components:
                    from local_components import local_effect_files
                    entries=local_effect_files(model.local_components[group,key])
                elif group=='effects':
                    expect(key in model.shaders,'需要提供对应的效果 XML 和 FX。')
                    entries = effect_files(key,model.shaders[key],meta)
                else:
                    entries = plugin_files(model,group,key,meta,blocks)
                names = {path.casefold() for path in entries}
                expect(len(names)==len(entries) and not names.intersection(seen),'兼容包组件文件名冲突。')
                seen.update(names)
                included.setdefault(group,[]).append(editor_id)
                if write_pack:
                    files.update(entries)
            except (ValueError,TypeError,OSError,IndexError,ET.ParseError) as err:
                missing.setdefault(group,{})[editor_id] = str(err)
    result = {'available':included,'missing':missing,'complete':not missing}
    if model.inactive_effect_parameters:
        result['inactive_effect_parameters'] = model.inactive_effect_parameters
    model.imported = mapping
    if not files:
        return result
    lines = ['Construct 2 兼容扩展包', '',
             '仅供与本次恢复的工程配套使用。包含从本地导出提取的运行代码，打开前请确认来源可信。',
             '这些编辑器定义根据导出接口重建，动作编号和原版扩展不一定一致。',
             '请使用单独的 Construct 2 副本，关闭该副本后再安装。',
             '将本包内的 exporters 和 effects 文件夹合并到 Construct2.exe 所在目录。',
             '如存在相同 ID 的插件、行为或效果，请先备份并移出旧版，避免同一 ID 重复加载。',
             '启动该副本，打开对应的 CAPX 或 CAPROJ，再按 F5 验证。',
             '请勿直接替换其他工程依赖的版本。某些组件的编辑器预览或未使用的操作可能有差异。',
             '', '本包包含']
    lines += [TITLES[group]+'  '+', '.join(keys) for group,keys in included.items()]
    if missing:
        lines += ['', '还需要另行提供'] + [key+'  '+reason for items in missing.values() for key,reason in items.items()]
    filenames = {name:hashlib.sha256(data).hexdigest() for name,data in sorted(files.items())}
    manifest = {'format':1,'included':included,'missing':missing,'sha256':filenames}
    if model.inactive_effect_parameters:
        manifest['inactive_effect_parameters'] = model.inactive_effect_parameters
        lines += ['', '以下效果参数在导出的着色器中没有对应绑定，仅保留原值。']
        lines += [key+'  '+', '.join(names) for key,names in model.inactive_effect_parameters.items()]
    files['安装说明.txt'] = ('\r\n'.join(lines)+'\r\n').encode('utf-8-sig')
    files['manifest.json'] = json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
    path = Path(stage)/(model.slug+'-Addons.zip')
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for name,data in sorted(files.items()):
            z.writestr(name,data)
    with zipfile.ZipFile(path) as z:
        expect(sorted(z.namelist())==sorted(files) and all(z.read(n)==v for n,v in files.items()),'兼容包回读失败。')
    result.update(archive=path.name,members=len(files))
    return result
