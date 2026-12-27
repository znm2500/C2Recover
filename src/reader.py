"""Static readers for classic Construct 2 exports. Game JavaScript is never executed."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import json
import re
import shutil
import tempfile
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

from c2_check import project_files
from compat import SPECS, add_builtin, metadata


class RecoveryError(ValueError):
    pass


def expect(condition, message):
    if not condition:
        raise RecoveryError(message)


def path_part(name):
    return (name not in ('', '.', '..') and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            and not re.match(r'^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)', name, re.I)
            and name == name.rstrip('. '))


def clean_file(name, default='Game'):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name or '')).strip()[:84].rstrip('. ')
    return value if path_part(value) else default


def relative(name):
    expect(isinstance(name, str) and name, '遇到空文件名')
    name = name.replace('\\', '/')
    while name.startswith('./'):
        name = name[2:]
    expect(all(path_part(v) for v in name.split('/')), f'文件名或相对路径无效 {name!r}')
    return name


def read_text(path):
    return path.read_text(encoding='utf-8-sig')


def read_json(text):
    # JSON, assignment of a literal, or a single function call with a literal argument.
    text = text.lstrip('\ufeff \r\n\t')
    prefix = re.match(r'(?:(?:var|const|let)\s+)?[\w$.]+\s*(?:=|\()\s*(?=\{)', text)
    if prefix:
        text = text[prefix.end():]
    try:
        data, end = json.JSONDecoder().raw_decode(text)
    except json.JSONDecodeError as err:
        raise RecoveryError(f'data.js 不是可静态读取的 C2 JSON。第 {err.lineno} 行，第 {err.colno} 列。') from err
    expect(text[end:].strip().rstrip(';').strip() in ('', ')'), '数据中包含额外的脚本，请提供原始 JSON 导出。')
    return data


def check_model(data):
    p = data.get('project') if isinstance(data, dict) else None
    expect(isinstance(p, list) and len(p) >= 12 and all(isinstance(p[k], list) for k in (2, 3, 4, 5, 6)),
           '未识别到经典 C2 project 数组，请核对导出版本。')
    expect(p[5] and all(isinstance(l, list) and len(l) >= 8 and isinstance(l[6], list)
                         and all(len(layer) >= 15 for layer in l[6]) for l in p[5]), '布局记录与当前 C2 格式不兼容。')
    expect(all(isinstance(s, list) and len(s) >= 2 and isinstance(s[1], list) for s in p[6]), '事件表格式不兼容。')
    expect(all(len(o) >= 12 and isinstance(o[3], list) and isinstance(o[8], list) for o in p[3]),
           '对象记录与当前 C2 格式不兼容。')
    expect(len({o[11] for o in p[3]}) == len(p[3]), '对象表有重复 SID。')
    for o in p[3]:
        while len(o) < 14:
            o.append([] if len(o) == 12 else None)
    for l in p[5]:
        if len(l) == 8:
            l.append([])
        for layer in l[6]:
            if len(layer) == 15:
                layer.append([])
    for table in (p[5], p[6]):
        names = [t[0] for t in table]
        expect(all(isinstance(n, str) and path_part(n) for n in names), '布局名或事件表名无法用作 Windows 文件名。')
        expect(len({v.casefold() for v in names}) == len(names), '布局名或事件表名冲突。')
    return p


def find_data(src, allow_project=False):
    if allow_project:
        if src.is_file() and (src.name.lower() == 'project.c3proj' or src.suffix.lower() in ('.capx', '.caproj')):
            return src
        if src.is_dir() and (src/'project.c3proj').is_file():
            return src/'project.c3proj'
    if src.is_file():
        if src.name.lower() in ('index.html','c2runtime.js','objrefs.js'):
            src = src.parent
        else:
            expect(src.suffix.lower() in ('.js', '.json'), '请选 C2 导出目录、data.js 或 HTML5 导出 ZIP。')
            return src
    expect(src.is_dir(), f'输入不存在 {src}')
    found = []
    for sub in ('', 'www', 'resources/app/www', 'resources/app', 'package.nw', 'assets/www', 'html5'):
        for name in ('data.js', 'data.json'):
            f = src / sub / name
            if f.is_file() and f.resolve().is_relative_to(src):
                found.append(f)
                if name=='data.js':break
    if allow_project and not found:
        projects = [p for pat in ('*.caproj', '*/*.caproj') for p in src.glob(pat)
                    if p.is_file() and p.resolve().is_relative_to(src)]
        if projects:
            expect(len(projects) == 1, '发现多个 C2 工程，请直接选择一个 .caproj 文件。')
            return projects[0]
    if not found:
        for pat in ('*/data.js', '*/*/data.js', '*/*/*/data.js', '*/data.json', '*/*/data.json', '*/*/*/data.json'):
            found += [x for x in src.glob(pat) if x.is_file() and x.resolve().is_relative_to(src)]
        found = [f for f in found if f.suffix.lower()=='.js' or f.with_name('data.js') not in found]
    found = sorted(set(found))
    if allow_project and not found:
        found = [f for f in src.glob('*/project.c3proj') if f.is_file() and f.resolve().is_relative_to(src)]
    expect(found, '没有找到 data.js 或 data.json，请选择完整导出目录或 ZIP。')
    expect(len(found) == 1, '发现多个工程。请直接选择其中的 data.js。\n' + '\n'.join(str(x) for x in found[:8]))
    return found[0]


@contextmanager
def open_input(path, *, allow_project=False):
    src = Path(path).expanduser().resolve()
    if src.is_file() and (src.suffix.lower() in ('.zip', '.nw') or (allow_project and src.suffix.lower()=='.c3p')):
        with zipfile.ZipFile(src) as archive, tempfile.TemporaryDirectory(prefix='c2-input-') as td:
            seen = set()
            root = Path(td).resolve()
            items = archive.infolist()
            expect(len(items) < 150000 and sum(i.file_size for i in items) <= 8 * 1024**3,
                   '压缩包过大，请先将游戏解压后选择文件夹。')
            for item in items:
                rel = relative(item.filename.rstrip('/') if item.is_dir() else item.filename)
                expect(rel.casefold() not in seen, f'压缩包重名 {rel}')
                seen.add(rel.casefold())
                if item.is_dir():
                    continue
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as stream, dst.open('xb') as dest:
                    shutil.copyfileobj(stream, dest, 1024 * 1024)
            yield find_data(root, allow_project)
    else:
        yield find_data(src, allow_project)


def normalize_ref(entry):
    s = re.sub(r'''\[\s*['"]([\w$]+)['"]\s*\]''', r'.\1', str(entry))
    s = re.sub(r'\s+', '', s).replace('.prototype.', '.')
    s = re.sub(r'^(?:cr\.)?system_object\.', 'System.', s)
    return re.sub(r'^(?:cr\.)?(?:plugins_|behaviors)\.', '', s)


def reference_table(text):
    # Member accesses only. Comments are skipped at token boundaries, never inside strings.
    item = r'''[A-Za-z_$][\w$]*(?:\s*(?:\.\s*[\w$]+|\[\s*['"][\w$]+['"]\s*\]))*'''
    space = r'(?:\s|/\*.*?\*/|//[^\r\n]*)*'
    pattern = re.compile(space + '(' + item + ')' + space + r'([,\]])',re.S)
    end = re.compile(space+r'\]',re.S)
    heads = list(re.finditer(r'''getObjectRefTable(?:["']\s*\])?\s*(?:=|:)?\s*(?:function\s*)?\(\s*\)\s*(?:=>\s*)?\{?\s*(?:return\s*)?\[''', text))
    if not heads:
        heads = list(re.finditer(r'''\breturn\s*\[(?=\s*[\w$]+\s*(?:\.|\[)\s*["']?(?:plugins_|behaviors|system_object))''', text))
    choices = []
    for match in heads:
        pos, refs = match.end(), []
        while True:
            token = pattern.match(text,pos)
            if not token:
                if end.match(text,pos):
                    choices.append(refs)
                break
            entry=normalize_ref(token.group(1))
            entry=re.sub(r'^[\w$]+\.(?:plugins_|behaviors)\.', '', entry)
            entry=re.sub(r'^[\w$]+\.system_object\.', 'System.', entry)
            refs.append(entry)
            pos = token.end()
            if token.group(2) == ']':
                choices.append(refs)
                break
    return max(choices, key=len, default=[])


def compressed_refs(root, usage, *, with_path=False):
    """Derive group symbols from typed call sites. Never execute the runtime."""
    if not usage:
        return []
    member = re.compile(r'([\w$]+)\.prototype\.([\w$]+)(?:\.|\[["\x27])([\w$]+)(?:["\x27]\])?')
    for name in ('c2runtime.js','scripts/c2runtime.js','objrefs.js','scripts/objrefs.js'):
        path = root/name
        if not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        text = read_text(path)
        for match in re.finditer(r'\breturn\s*\[([^;{}]+)\]',text):
            raw = re.sub(r'\s+', '', match[1]).split(',')
            if len(raw)<=usage[-1]['index'] or '.prototype.' not in match[1]:
                continue
            groups = {}
            for row in usage:
                value = raw[row['index']]
                kind = row['kind']
                if kind in ('plugin','behavior'):
                    if not re.fullmatch(r'[\w$]+',value):
                        break
                else:
                    token = member.fullmatch(value)
                    if not token or groups.setdefault(kind,token[2]) != token[2]:
                        break
            else:
                if len(set(groups.values()))==len(groups):
                    return (raw,path) if with_path else raw
    return []


def load_refs(root, override=None):
    options = [Path(override).resolve()] if override else [root/n for n in
               ('objrefs.js','c2runtime.js','scripts/objrefs.js','scripts/c2runtime.js','objrefs.json')]
    for f in options:
        if not f.is_file() or (not override and not f.resolve().is_relative_to(root)):
            continue
        if f.suffix.lower() == '.json':
            entries = json.loads(read_text(f))
            if isinstance(entries,dict):
                entries = entries.get('refs')
            expect(isinstance(entries, list), '引用表 JSON 应为按下标排列的字符串数组。')
            refs = [normalize_ref(x) for x in entries]
        else:
            refs = reference_table(read_text(f))
        if refs and (override or not any('.' in v and not any(k in v for k in ('.acts.','.cnds.','.exps.')) for v in refs)):
            return refs, f.name
    return [], None


def load_reference(file):
    if not file:
        return {}, {}
    with project_files(Path(file)) as (name, read):
        project = ET.fromstring(read(name))
    objects, variables = {}, {}
    for node in [*project.iter('object-type'), *project.iter('family')]:
        key = node.get('sid')
        if not key:
            continue
        plugin = node.get('plugin-id') or node.find('plugin').get('id')
        objects[int(key)] = (plugin, node.get('name'))
        for var in node.findall('instance-variables/instance-variable'):
            if var.get('sid'):
                variables[int(var.get('sid'))] = (var.get('name'), var.get('type'))
    return objects, variables


def catalog(extra=None):
    db = json.loads(read_text(Path(__file__).with_name('catalog.json')))
    add_builtin(db)
    db['system'] = {'acts': {'WaitForSignal': [-41, 'Wait for signal', [[0, 'Tag']]], 'Signal': [-42, 'Signal', [[0, 'Tag']]], 'SetFullscreenQuality': [-40, 'Set fullscreen scaling', [[0, 'Quality']]]}, 'cnds': {'IsValueType': [-42, 'Is value type', [[0, 'Value'], [1, 'Type']]], 'IsNaN': [-37, 'Is number NaN', [[0, 'Number']]]}}
    db['common'] = {'acts': {}, 'cnds': {}}
    if extra:
        data = json.loads(read_text(Path(extra)))
        expect(isinstance(data, dict), '映射文件应为 JSON 对象。')
        for category, specs in data.items():
            expect(category in db and isinstance(specs, dict), f'未知映射类别 {category}')
            if category in ('system', 'common'):
                for k,v in specs.items():
                    db[category][k].update(v)
            else:
                for ident, meta in specs.items():
                    expect(isinstance(meta, dict), f'{ident} 缺少组件定义')
                    # A saved extended variant does not replace the standard behavior
                    # in exports that never call its additional action.
                    if category=='behaviors' and SPECS.get(ident,{}).get('extension') and meta==metadata(ident):
                        continue
                    base = db[category].get(ident, {})
                    # Only an unchanged, exported compatibility definition may reuse its
                    # generated editor. Even a partial external definition replaces it.
                    if base.get('compat'):
                        base = {} if meta != base else base
                    compatible = bool(base.get('compat'))
                    for key, value in meta.items():
                        if key in ('acts','cnds'):
                            expect(isinstance(value,dict), f'{ident}.{key} 应为 JSON 对象。')
                            base.setdefault(key, {}).update(value)
                        else:
                            base[key] = value
                    # Shader declarations are checked against this export in resolve_effects.
                    if category=='effects' and meta.get('compat') is True and meta.get('author')=='C2Recover':
                        compatible = True
                    if not compatible:
                        base.pop('compat',None)
                    base['custom'] = True
                    db[category][ident] = base
    return db


def identifier(value, fallback, used):
    clean = re.sub(r'[^\w]', '', unicodedata.normalize('NFKC', str(value or '')))
    clean = clean[:90] or fallback
    clean = clean if not clean[0].isdigit() else 'Obj' + clean
    if not path_part(clean):
        clean = 'Obj' + clean
    candidate, index = clean, 2
    while candidate.casefold() in used:
        candidate = clean + str(index)
        index += 1
    used.add(candidate.casefold())
    return candidate


def source_files(root):
    index = {}
    for f in root.rglob('*'):
        if not f.is_file() or not f.resolve().is_relative_to(root):
            continue
        name = f.relative_to(root).as_posix()
        if any(k.startswith('.') or k.lower() in ('node_modules','c2-recovered','c3-recovered','__macosx') for k in PurePosixPath(name).parts):
            continue
        key = name.casefold()
        expect(key not in index, f'同名源文件冲突 {name}')
        index[key] = f
    return index
