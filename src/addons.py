"""Read declarative C2 addon metadata without evaluating JavaScript or installing addons."""
from __future__ import annotations
import ast
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile
from reader import RecoveryError,expect,read_text

TOKEN=re.compile(r'''//[^\r\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[\w$]+|[^\s]''',re.S)
PROPERTIES={'ept_integer':0,'ept_float':1,'ept_text':2,'ept_color':3,'ept_font':4,'ept_combo':5,'ept_link':6,'ept_section':7}
CLOSING={'(':')','[':']','{':'}'}


def literal(tokens):
    # Only quoted literals and concatenations thereof. No call, eval, variable or template evaluation.
    if not tokens or len(tokens)%2==0 or any(t!='+' for t in tokens[1::2]):
        return None
    result=[]
    for token in tokens[::2]:
        if token[:1] not in ('"',"'"):
            return None
        try:
            s=json.loads(token) if token[0]=='"' else ast.literal_eval(token)
        except (ValueError,SyntaxError):
            return None
        result.append(s)
    return ''.join(result)


def enclosed(tokens,index):
    opening=tokens[index]
    stack=[CLOSING[opening]]
    args=[];part=[]
    for j in range(index+1,len(tokens)):
        tok=tokens[j]
        if tok==stack[-1]:
            stack.pop()
            if not stack:
                if part:args.append(part)
                return args,j
        elif tok in CLOSING:
            stack.append(CLOSING[tok])
        elif tok==',' and len(stack)==1:
            args.append(part);part=[];continue
        part.append(tok)
    raise RecoveryError('组件定义中的括号不完整。')


def number(tokens):
    text=''.join(tokens)
    expect(re.fullmatch(r'-?\d+',text), f'不支持动态 ACE 编号 {text[:40]}')
    return int(text)


def settings(tokens):
    for j,t in enumerate(tokens):
        if t in ('GetPluginSettings','GetBehaviorSettings'):
            typ='plugins' if t=='GetPluginSettings' else 'behaviors'
            for i in range(j+1,min(j+80,len(tokens)-1)):
                if tokens[i:i+2] == ['return','{']:
                    parts,_ = enclosed(tokens,i+1)
                    meta={}
                    for part in parts:
                        if len(part)<3 or part[1]!=':':continue
                        key=literal(part[:1]) or part[0]
                        if key in ('name','id','author','version','type'):
                            value=literal(part[2:])
                            if value is not None:meta[key]=value
                            elif key=='version' and re.fullmatch(r'[.\d]+',''.join(part[2:])):
                                meta[key]=''.join(part[2:])
                    expect(meta.get('id'),'组件 ID 不是静态字面量。')
                    return typ,meta
            break
    raise RecoveryError('未找到可静态读取的插件或行为声明。')


def editor_text(file):
    code=read_text(file)
    common=file.with_name('common.js')
    if 'easeNamesString' in code and common.is_file() and common.resolve().parent==file.resolve().parent:
        js=read_text(common)
        if re.search(r"easeNames\s*=\s*Object\.keys\(EasingFunctions\)",js) and "easeNames.join('|')" in js:
            tokens=[m[0] for m in TOKEN.finditer(js) if not m[0].startswith(('//','/*'))]
            for i,t in enumerate(tokens):
                if t=='EasingFunctions' and tokens[i+1:i+3]==['=','{']:
                    parts,_=enclosed(tokens,i+2)
                    if parts and all(len(a)>2 and a[1]==':' and a[0].isidentifier() for a in parts):
                        code=re.sub(r'\beaseNamesString\b',json.dumps('|'.join(a[0] for a in parts)),code)
                    break
    return code


def variant(spec,kind,name,shape):
    choices=spec.get('variants',{}).get(kind,{}).get(name)
    if not choices:
        return spec[kind][name]
    matches=[entry for entry,types in choices if len(types)==len(shape) and
             all(a is None or a==b for a,b in zip(types,shape))]
    expect(len(matches)==1,f'{name} 无法按参数 {shape} 唯一区分编辑器编号，请核对映射。')
    return matches[0]


def parse_addon(code):
    tokens=[m[0] for m in TOKEN.finditer(code) if not m[0].startswith(('//','/*'))]
    typ,meta=settings(tokens)
    key=meta.pop('id')
    meta.setdefault('name',key);meta.setdefault('author','');meta.setdefault('version','1.0')
    meta.update(cnds={},acts={},exps=[],props=[])
    params=[];i=0
    seen_ids={'cnds':set(),'acts':set()}
    deprecated=set()
    counters={}
    types=[]
    signatures={}
    param_types={'AddNumberParam':0,'AddStringParam':1,'AddComboParam':3,'AddObjectParam':4,
                 'AddLayoutParam':6,'AddAnyTypeParam':7,'AddCmpParam':8,'AddKeybParam':9,'AddVariadicParams':13}
    while i+1<len(tokens):
        t=tokens[i]
        if t in ('CreateIDEBehaviorType','CreateIDEObjectType'):
            break
        if t in ('cnd_id','act_id') and tokens[i+1]=='=':
            expect(i and tokens[i-1]=='var' and tokens[i+2].isdigit() and tokens[i+3]==';' and t not in counters,
                   '不支持动态修改的 ACE 计数器')
            counters[t]=int(tokens[i+2])
        if tokens[i+1]!='(' or not (t.startswith('Add') or t=='Property'):
            i+=1;continue
        args,end=enclosed(tokens,i+1);i=end+1
        if t=='AddComboParamOption':continue
        if t.endswith(('Param','Params')):
            index=number(args[3]) if len(args)>3 else len(params)
            types.append(param_types.get(t))
            params.append([index,literal(args[0]) or 'Value '+str(len(params)+1)])
        elif t in ('AddCondition','AddAction'):
            cat='cnds' if t=='AddCondition' else 'acts'
            counter=args[0][0]
            if counter in counters and args[0]==[counter,'+','+']:
                ident=counters[counter]
                counters[counter]+=1
            else:
                ident=number(args[0])
            name=literal(args[-1]) if len(args) in (6,7) else None
            expect(name and ident not in seen_ids[cat],f'{key} 含有动态或重复的 {cat} 声明。')
            expect(len({p[0] for p in params})==len(params),f'{key}.{name} 参数 ID 冲突。')
            seen_ids[cat].add(ident)
            entry=[ident,literal(args[2]) or name,params]
            old=any(token.endswith('_deprecated') for token in args[1])
            if name not in meta[cat] or ((cat,name) in deprecated and not old):
                meta[cat][name]=entry
                signatures[cat,name]=types
                if old:
                    deprecated.add((cat,name))
                else:
                    deprecated.discard((cat,name))
            elif not old:
                variants=meta.setdefault('variants',{}).setdefault(cat,{})
                variants.setdefault(name,[[meta[cat][name],signatures[cat,name]]]).append([entry,types])
            types=[];params=[]
        elif t=='AddExpression':
            name=literal(args[4]);expect(name,f'{key} 包含动态表达式名。')
            meta['exps'].append(name);params=[];types=[]
        elif t=='Property':
            kind=PROPERTIES.get(''.join(args[0]))
            if kind==6:continue
            name=literal(args[1]);expect(name and kind is not None,f'{key} 存在动态属性名称或类型。')
            prop=[kind,name]
            if kind==5:
                choices=literal(args[4]) if len(args)>4 else None
                expect(choices is not None,f'{key}.{name} 的选项需要单独映射。')
                prop.append(choices.split('|'))
            meta['props'].append(prop)
    return typ,key,meta


def parse_effect(text):
    root=ET.fromstring(text)
    expect(root.tag=='c2effect' and root.findtext('id'),'没有 C2 效果 ID。')
    return 'effects',root.findtext('id'),{'name':root.findtext('name'), 'author':root.findtext('author',''),
                                       'params':[p.findtext('name') for p in root.findall('parameters/param')]}


def candidates(source):
    path=Path(source).resolve()
    expect(path.exists(),f'扩展目录或文件不存在 {path}')
    if path.is_file():
        if path.suffix.lower() in ('.zip','.c2addon'):
            with zipfile.ZipFile(path) as z:
                for item in z.infolist():
                    name=Path(item.filename.replace('\\','/')).name.lower()
                    if name!='edittime.js' and not name.endswith('.xml'):continue
                    expect(item.file_size<=8*1024*1024,f'扩展元数据过大 {name}')
                    data=z.read(item).decode('utf-8-sig')
                    if name=='edittime.js' or '<c2effect' in data:
                        yield item.filename,data
        else:
            expect(path.name.lower()=='edittime.js' or path.suffix.lower()=='.xml','需要 edittime.js、效果 XML、.c2addon 或扩展目录。')
            yield path.name,editor_text(path) if path.suffix.lower()==".js" else read_text(path)
        return
    root=path/'exporters/html5'
    if (path/'Construct2.exe').is_file() and root.is_dir():
        locations=[root/'plugins',root/'behaviors',path/'effects']
    else:
        locations=[path]
    for folder in locations:
        for file in sorted(folder.rglob('*')):
            if not file.is_file() or not file.resolve().is_relative_to(path):continue
            if file.name.lower()!='edittime.js' and file.suffix.lower()!='.xml':continue
            if file.stat().st_size>8*1024*1024:continue
            try:text=editor_text(file) if file.name.lower()=="edittime.js" else read_text(file)
            except UnicodeDecodeError:continue
            if file.name.lower()=='edittime.js' or '<c2effect' in text:
                yield str(file.relative_to(path)),text


def import_addons(source,db,components,warn):
    count=0
    imported={}
    seen={}
    for filename,text in candidates(source):
        count+=1
        try:
            category,key,spec=parse_addon(text) if filename.lower().endswith('.js') else parse_effect(text)
        except (ValueError,IndexError,TypeError,ET.ParseError) as exc:
            warn(f'扩展定义未能静态读取 {filename}  {exc}')
            continue
        if key not in components.get(category,[]):continue
        current=db[category].get(key,{})
        if (category,key) in seen:
            expect(seen[category,key]==spec,f'扩展目录里有两份不同的 {category}/{key}。请仅选择匹配版本。')
            continue
        if current.get('custom') and not current.get('installed'):
            continue
        # Keep the parsed declaration separate from our internal 'custom' flag so
        # identical copies are not mistaken for different versions.
        seen[category,key]=spec
        changed=any(spec.get(k)!=current.get(k) for k in ('acts','cnds','props','params','exps'))
        if changed or current.get('compat') or not current:
            spec=dict(spec,custom=True)
            db[category][key]=spec
            imported.setdefault(category,{})[key]=spec
    expect(count, '选择的扩展位置没有可读取的 edittime.js 或效果 XML。')
    return imported
