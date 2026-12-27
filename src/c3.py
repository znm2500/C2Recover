"""Construct 3 HTML5 export reconstruction and folder project verification."""
from collections import Counter, defaultdict
from contextlib import nullcontext
import json
import mimetypes
from pathlib import Path
import re
import shutil
from uuid import uuid4
import zipfile

from PIL import Image
from c3_events import Events, entry, refs_from, stats, walk
from reader import clean_file, expect, open_input, path_part, read_json, read_text, relative, source_files

SECTIONS = ('objectTypes', 'families', 'layouts', 'eventSheets')
MEDIA = dict(sound='sounds', music='music', font='fonts', video='videos', icon='icons', general='files', script='scripts')
FULLSCREEN = ('off', 'crop', 'scale-inner', 'integer-scale-inner', 'scale-outer', 'integer-scale-outer',
              'letterbox-scale', 'letterbox-integer-scale')
BLEND = ('normal', 'additive', 'xor', 'copy', 'destination-over', 'source-in', 'destination-in',
         'source-out', 'destination-out', 'source-atop', 'destination-atop')
TARGET_RELEASE = 49502


def detect(file):
    if file.name.lower() == 'project.c3proj':
        return 'project'
    if file.suffix.lower() != '.json':
        return None
    data = read_json(read_text(file))
    p = data.get('project') if isinstance(data, dict) else None
    if isinstance(p, list) and len(p) > 6 and isinstance(p[5], list) and p[5]:
        first = p[5][0]
        if isinstance(first, list) and len(first) > 10 and isinstance(first[10], list) and not isinstance(first[6], list):
            return 'export'
    return None


def folder(items=()):
    return dict(items=list(items), subfolders=[])


def add_file(tree, name, item):
    parts = relative(name).split('/')
    for part in parts[:-1]:
        child = next((v for v in tree['subfolders'] if v['name'] == part), None)
        if child is None:
            child = dict(name=part, **folder())
            tree['subfolders'].append(child)
        tree = child
    tree['items'].append(dict(name=parts[-1], **item))


def contents(tree, prefix=''):
    for item in tree['items']:
        name = item if isinstance(item, str) else item['name']
        yield relative(prefix + name), item
    for child in tree['subfolders']:
        expect(path_part(child['name']), '工程子文件夹名无效')
        yield from contents(child, prefix + child['name'] + '/')


def grouping(rows, reference, meta, section):
    """Reuse only editor folder positions, keeping the exported set of items."""
    remaining = {r['name']: r for r in rows}

    def visit(tree):
        result = folder()
        for name in tree['items']:
            if name not in remaining:
                continue
            if section != 'eventSheets' and meta[section, name]['sid'] != remaining[name]['sid']:
                continue
            result['items'].append(name)
            del remaining[name]
        for sub in tree['subfolders']:
            child = visit(sub)
            if child['items'] or child['subfolders']:
                result['subfolders'].append(dict(name=sub['name'], **child))
        return result

    result = visit(reference.get(section, folder()))
    result['items'].extend(remaining)
    return result


def dump(file, data):
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)


def manifest(file):
    doc = json.loads(read_text(file))
    expect(doc.get('runtime') == 'c3' and all(s in doc for s in SECTIONS), '不是支持的 C3 目录工程。')
    return doc


def documents(file, doc):
    root = file.parent
    for section in SECTIONS:
        seen = set()
        for rel, name in contents(doc[section]):
            expect(path_part(name), f'工程条目名称无效 {name}')
            path = root / section / (rel + '.json')
            expect(path.resolve().is_relative_to(root) and path.is_file(), f'工程文件缺失 {section}/{rel}.json')
            item = json.loads(read_text(path))
            expect(item['name'] == name and name.casefold() not in seen, f'工程条目重名或名称不符 {name}')
            seen.add(name.casefold())
            yield section, item


def images(obj):
    if 'image' in obj:
        yield obj['name'].lower(), obj['image']
    for _, animation in contents(obj.get('animations', folder())):
        for n, frame in enumerate(animation['frames']):
            yield f"{obj['name']}-{animation['name']}-{n:03d}".lower(), frame


def layers(rows):
    for row in rows:
        yield row
        yield from layers(row.get('subLayers', []))


def runtime_layers(rows):
    for row in rows:
        yield row
        yield from runtime_layers(row[21])


def match_events(source, restored):
    expect(len(source) == len(restored), '事件层级不一致')
    matched = 0
    for row, node in zip(source, restored):
        kind = row[0]
        expect(entry(('block', 'variable', 'include', 'group', 'function-block', 'script'), kind) == node['eventType'],
               '事件类型或顺序不符')
        if kind == 2:
            expect(row[1] == node['includeSheet'], '包含的事件表不符')
        if kind in (0, 1, 3, 4):
            expect(row[6 if kind == 1 else 4] == node['sid'], '事件 SID 不符')
            matched += 1
        if kind in (0, 4):
            for key, idx, sid in (('conditions', 6, 7), ('actions', 7, 3)):
                expect([x[sid] for x in row[idx]] == [x['sid'] for x in node[key]], f'{key} 标识或顺序不符')
                matched += len(row[idx])
        if kind in (0, 3, 4):
            matched += match_events(row[8] if len(row) > 8 else [], node.get('children', []))
    return matched


def compare_source(file, model, check):
    matched = values = 0
    original = {q[0]: q for q in model.p[5]}
    sheets = dict(model.p[6])
    for section, item in documents(file, manifest(file)):
        if section == 'eventSheets' and not model.omitted:
            matched += match_events(sheets[item['name']], item['events'])
        if section != 'layouts':
            continue
        layout = original[item['name']]
        groups = [(layout[11], item['nonworld-instances'])]
        for a, b in zip(runtime_layers(layout[10]), layers(item['layers']), strict=True):
            expect(a[2] == b['sid'] and a[0] == b['name'], '图层标识或顺序不符')
            groups.append((a[14], b['instances']))
        for raw, saved in groups:
            for row, inst in zip(raw, saved, strict=True):
                obj = model.objects[row[1]]
                expect(row[2] == inst['uid'] and obj[0] == inst['type'], '实例 UID 或对象类型不符')
                for variable, value in zip(obj[3], row[3], strict=True):
                    expect(inst['instanceVariables'][variable[2]] == value, f'实例变量初值不符 {variable[2]}')
                    values += 1
    check.update(source_event_ids_matched=matched, values_matched=values)


def event_counts(rows, counts):
    for row in rows:
        kind = row['eventType']
        if kind in ('block', 'function-block'):
            counts.update(blocks=1, conditions=len(row['conditions']), actions=len(row['actions']))
        if kind in ('script', 'variable'):
            counts[kind + 's'] += 1
        event_counts(row.get('children', []), counts)


def validate(file):
    doc = manifest(file)
    files = source_files(file.parent)
    counts, events = Counter(), Counter()
    text_types = set()
    names = {s: {name for _, name in contents(doc[s])} for s in SECTIONS}
    expect(not doc.get('firstLayout') or doc['firstLayout'] in names['layouts'], '首布局不存在')
    for section, item in documents(file, doc):
        if section == 'objectTypes':
            counts['global_instances'] += int('singleglobal-inst' in item)
            if item['plugin-id'] == 'Text' and doc['savedWithRelease'] == TARGET_RELEASE:
                text_types.add(item['name'])
            for name, frame in images(item):
                ext = {'image/jpeg': '.jpg', 'image/webp': '.webp'}.get(frame.get('fileType'), '.png')
                key = ('images/' + name + ext).casefold()
                expect(key in files, f'工程缺少图片 {key}')
                with Image.open(files[key]) as im:
                    expect(im.size == (frame['width'], frame['height']), f'图片尺寸不符 {key}')
                    im.verify()
                counts['textures' if 'image' in item else 'frames'] += 1
        elif section == 'families':
            expect(set(item['members']) <= names['objectTypes'], f"家族成员缺失 {item['name']}")
        elif section == 'layouts':
            expect(not item.get('eventSheet') or item['eventSheet'] in names['eventSheets'], '布局事件表缺失')
            for group in [item['nonworld-instances'], *(layer['instances'] for layer in layers(item['layers']))]:
                for inst in group:
                    expect(inst['type'] in names['objectTypes'], f"实例类型缺失 {inst['type']}")
                    # The language file also lists 'auto'. The actual r495.2 Text
                    # property accepts only ltr/rtl and fails during preview export.
                    if inst['type'] in text_types:
                        direction = inst.get('properties', {}).get('text-direction', 'ltr')
                        expect(direction in ('ltr', 'rtl'),
                               f"{item['name']} / {inst['type']} UID {inst['uid']} 的 text-direction 值 {direction!r} "
                               '无法在 r495.2 预览。请从原导出重新恢复，或在副本中选择 ltr 或 rtl。')
                    counts['instances'] += 1
        else:
            event_counts(item['events'], events)
    for kind, tree in doc.get('rootFileFolders', {}).items():
        for rel, _ in contents(tree):
            path = MEDIA[kind] + '/' + rel
            expect(path.casefold() in files, f'项目资源缺失 {path}')
            counts[{'sound': 'sounds', 'music': 'music'}.get(kind, 'files')] += 1
    for item in doc.get('usedAddons', []):
        if item.get('bundled'):
            name = f"addons/{item['type']}/{item['id']}.c3addon"
            expect(name.casefold() in files, f'工程缺少内嵌扩展 {name}')
    summary = dict(zip(('objects', 'families', 'layouts', 'sheets'), (len(names[k]) for k in SECTIONS)))
    summary.update({k: counts[k] for k in ('frames', 'textures', 'instances', 'global_instances', 'sounds', 'music', 'files')})
    return dict(summary=summary, project_files=len(files), project_events=dict(events))


def normalize_legacy(p, refs, files, root, db, body):
    """Normalize older exports in memory. Early exports list only plugins in slot 2."""
    version = len(p)
    expect(p[45] in ('flat', 'folders') and isinstance(p[37], str) and refs, '旧版 C3 目录格式或引用表不受支持。')
    if version == 46:
        for plugin in p[2]:
            expect(len(plugin) == 17, '未知的早期 C3 插件结构')
            plugin.extend([False, False, 1])
        behavior_refs = sorted({b[1] for obj in p[3] for b in obj[8]})
        p[2] = [p[2], [[ref, 1] for ref in behavior_refs]]
        p.extend([1, 10000, False, []])
    expect(len(p[2]) == 2, 'C3 插件或行为表结构不符。')
    for rows, prefix, length in zip(p[2], ('Plugins.', 'Behaviors.'), (20, 2)):
        for row in rows:
            ref = entry(refs, row[0])
            name = ref.removeprefix(prefix)
            expect(len(row) == length and ref.startswith(prefix) and re.fullmatch(r'[\w$]+', name),
                   f'旧版 C3 扩展引用不符 {ref}')
            row.append(name)
            if length == 20:
                row.extend(['', False, row[2]])

    uids = set()

    def instance(row):
        expect(len(row) == 6, '未知的旧版实例结构')
        row.append('')
        uids.add(row[2])
        if row[0]:
            expect(len(row[0]) == 17 and isinstance(row[0][12], list), '未知的旧版世界实例结构')
            row[0].insert(12, 0)  # sampling was added just before the effects array

    def layer(row):
        if version == 46:
            expect(len(row) == 20 and isinstance(row[19], list), '未知的早期 C3 图层结构')
            row.insert(19, False)
        expect(len(row) == 21, '未知的旧版图层结构')
        row.insert(20, 'auto')
        for inst in row[14]:
            instance(inst)
        for child in row[21]:
            layer(child)

    for layout in p[5]:
        expect(len(layout) == 12, '未知的旧版布局结构')
        layout.insert(7, 'auto')
        for item in layout[10]:
            layer(item)
        for inst in layout[11]:
            instance(inst)
    single = {v[0] for v in p[2][0] if v[1]}
    uid = max(uids, default=-1) + 1
    generated = {}
    for obj in p[3]:
        if obj[1] in single:
            expect(len(obj) == 17, '未知的旧版全局实例结构')
            obj.append(uid)
            generated[obj[0]] = uid
            uid += 1

    # Collect project-file parameters, never every file in an NW.js game folder.
    paths = {p[8] + stem + ext for stem, formats, _ in p[7] for _, ext, *_ in formats}
    paths.update(font[1] for font in p[29])
    for _, rows in p[6]:
        for event in walk(rows):
            if event[0] not in (0, 4):
                continue
            for group, pos in ((event[6], 9), (event[7], 6)):
                for ace in group:
                    for param in ace[pos] if len(ace) > pos else []:
                        if param[0] == 12 and param[1]:
                            path = relative(param[1])
                            expect(path.casefold() not in ('data.json', 'package.json', 'index.html') and
                                   Path(path).suffix.lower() not in ('.exe', '.dll', '.bat', '.cmd', '.ps1'),
                                   f'无法作为工程资源导入 {path}')
                            paths.add(path)
    if p[39]:
        if p[28] and p[39].casefold() not in files and (p[28] + p[39]).casefold() in files:
            p[39] = p[28] + p[39]
        paths.add(p[39])
    if p[28]:
        paths.update(src.relative_to(root).as_posix() for key, src in files.items()
                     if key.startswith(p[28].casefold()) and src.suffix.lower() in ('.png', '.svg', '.webp', '.jpg', '.ico'))
    p[45] = [dict(name=path) for path in sorted(paths)]
    p[37] = [p[37], 60]
    p[12] = entry((0, 1, 2, 4, 6, 7), p[12])
    p.extend(['auto', TARGET_RELEASE])
    # Earlier runtimes used word/character. CJK was later inserted at index 1.
    for ident in ('plugin.Text', 'plugin.Spritefont2'):
        db['properties'][ident][1]['wrapping'] = {'0': 'word', '1': 'character'}
    # Combo ordinals changed when 3D tween properties and integer scaling were added.
    def choices(key, field, values):
        db['ace'][key][2][field] = {str(i): name for i, name in enumerate(values)}
    choices('Behaviors.Tween.Acts.TweenOneProperty', 'property',
            ('offsetX', 'offsetY', 'offsetWidth', 'offsetHeight', 'offsetAngle', 'offsetOpacity',
             'offsetColor', 'offsetZElevation', 'offsetScaleX', 'offsetScaleY'))
    choices('Plugins.Browser.Acts.RequestFullScreen', 'mode',
            ('centered', 'stretch-crop', 'stretch-scale-outer', 'stretch-letterbox-scale',
             'stretch-integer-letterbox-scale', 'stretch-scale-inner'))
    body.update(export_schema=f'legacy-{version}', target_release=TARGET_RELEASE, generated_global_uids=generated)
    body['warnings'].append('旧版导出未标明原编辑器版本，按 r495.2 写入。全局单例 UID 重新分配，布局实例 UID 保留。')


def local_addons(path, kinds):
    """Read only manifests from explicitly selected C3 packages, never unpack code."""
    found = {}
    if not path:
        return found
    path = Path(path).expanduser().resolve()
    if not path.is_dir() and path.suffix.lower() != '.c3addon':
        return found  # C2-only option in a mixed batch
    candidates = path.rglob('*.c3addon') if path.is_dir() else [path]
    for src in candidates:
        if not src.is_file() or (path.is_dir() and not src.resolve().is_relative_to(path)):
            continue
        with zipfile.ZipFile(src) as package:
            expect(package.namelist().count('addon.json') == 1 and package.getinfo('addon.json').file_size <= 2**20,
                   f'C3 扩展清单无效 {src.name}')
            meta = json.loads(package.read('addon.json').decode('utf-8-sig'))
            kind, ident = meta.get('type'), meta.get('id')
            expect(meta.get('is-c3-addon') is True and isinstance(ident, str) and path_part(ident),
                   f'C3 扩展标识无效 {src.name}')
            if ident not in kinds.get(kind, set()):
                continue
            expect((kind, ident) not in found, f'有多个同 ID 的 C3 扩展，请指定单一文件 {ident}')
            for item in package.infolist():
                relative(item.filename.rstrip('/'))
            expect(all(f in package.namelist() for f in meta.get('file-list', [])), f'C3 扩展文件不完整 {ident}')
            addon = {k: meta[k] for k in ('type', 'id', 'name', 'author', 'version')}
            found[kind, ident] = (dict(addon, bundled=True), src)
    if not path.is_dir():
        expect(found, f'指定的 C3 扩展与工程依赖不匹配 {path.name}')
    return found


class Export:
    def __init__(self, file, reference, body, options):
        self.p = p = read_json(read_text(file))['project']
        self.files = source_files(file.parent)
        self.db = json.loads(read_text(Path(__file__).with_name('c3_catalog.json')))
        runtime = self.script('scripts/c3runtime.js')
        refs = refs_from(self.script('scripts/objRefTable.js') or runtime)
        if len(p) in (46, 50):
            normalize_legacy(p, refs, self.files, file.parent, self.db, body)
        expect(len(p) >= 52 and type(p[51]) is int, '暂不支持这个版本的 C3 导出结构。')
        expect(len(p[2]) == 2, 'C3 插件或行为表结构不符。')
        self.report = body
        self.title = options.name or p[0]
        self.objects = p[3]
        self.plugins = {x[0]: x for x in p[2][0]}
        self.behaviors = {x[0]: x[2] for x in p[2][1]}
        self.members = {r[0]: r[1:] for r in p[4]}
        self.parents = defaultdict(list)
        for family, members in self.members.items():
            expect(entry(self.objects, family)[2], '家族索引无效')
            for obj in members:
                expect(not entry(self.objects, obj)[2], '家族嵌套不受支持')
                self.parents[obj].append(self.objects[family])
        self.next_id = 100000000000000
        self.used = set(relevant_ids(p))
        self.frame_id = 0
        self.reference, self.ref_files, self.meta = {}, {}, {}
        if reference:
            self.reference = manifest(reference)
            expect(p[31] and p[31] == self.reference.get('uniqueId'), '参考 C3 工程的 uniqueId 与导出不符。')
            self.ref_files = source_files(reference.parent)
            self.meta = {(s, v['name']): v for s, v in documents(reference, self.reference)}
            version = self.reference['properties']['version']
            body['reference'] = dict(source=Path(options.reference).name, version=version)
            if version != p[16]:
                body['warnings'].append(f'参考工程 {version} 与导出 {p[16]} 版本不同。事件、实例和素材以导出为准。')
        self.media = {k: folder() for k in MEDIA}
        self.media_paths = {}
        self.media_files()
        self.addons = self.addon_list(options.addons)
        self.events = Events(p, self.db, refs, runtime, self.script('scripts/project/javaScriptInEvents.js'),
                             self.sid, self.reference.get('functionsName', 'Functions'))
        self.sheets = [self.events.sheet(*pair) for pair in p[6]]
        self.omitted = self.events.omitted
        self.unknown = set()
        self.images = []
        self.annotations = {}
        docs = {s: [] for s in SECTIONS}
        for i, row in enumerate(self.objects):
            docs['families' if row[2] else 'objectTypes'].append(self.object(i, row))
        docs['layouts'] = [self.layout(q) for q in p[5]]
        docs['eventSheets'] = self.sheets
        self.docs = docs
        for section, rows in docs.items():
            names = [x['name'] for x in rows]
            expect(all(path_part(n) for n in names) and len({n.casefold() for n in names}) == len(names),
                   f'{section} 存在不安全或重复的名称。')
        summary = dict(objects=len(docs['objectTypes']), families=len(docs['families']), layouts=len(p[5]),
                       sheets=len(p[6]), refs=len(refs), instances=sum(len(q[11]) + sum(len(y[14]) for y in runtime_layers(q[10])) for q in p[5]),
                       global_instances=sum('singleglobal-inst' in x for x in docs['objectTypes']),
                       textures=sum(bool(x[6]) for x in p[3]), frames=sum(len(a[7]) for x in p[3] for a in x[7] or []),
                       sounds=sum(not x[2] for x in p[7]), music=sum(bool(x[2]) for x in p[7]), files=len(p[45])-len(p[7]))
        body.update(title=self.title, window=p[10:12], first_layout=p[1], summary=summary, version=p[16],
                    release=None if body.get('target_release') else p[51], unique_id=p[31], source_events=stats(p[6]), omitted_blocks=len(self.omitted),
                    expression_pool=len(self.events.expressions.pool), unknown_properties=sorted(self.unknown))
        if self.omitted:
            body['warnings'].append(f'有 {len(self.omitted)} 个事件节点无法可靠解析，未写入工程。')
        if self.unknown:
            body['warnings'].append('未映射的属性使用编辑器默认值，原始值见 unresolved-properties.json。')
        if any(p[i] for i in (33, 35, 44, 49, 52) if i < len(p)):
            body['warnings'].append('导出含暂未支持的附加数据，请核对时间轴、脚本和其他资源。')
            body['extra_data'] = True

    def script(self, name):
        path = self.files.get(name.casefold())
        return read_text(path) if path else ''

    def sid(self):
        self.next_id += 1
        while self.next_id in self.used:
            self.next_id += 1
        return self.next_id

    def media_files(self):
        p = self.p
        audio = {}
        for stem, formats, music in p[7]:
            for mime, ext, *_ in formats:
                audio[(p[8] + stem + ext).casefold()] = ('music' if music else 'sound', stem + ext, mime)
        for record in p[45]:
            path = relative(record['name'])
            key = path.casefold()
            expect(key in self.files, f'缺少导出资源 {path}')
            src = self.files[key]
            # C3 may recompress PNG icons after recording their original sizes.
            if src.stat().st_size != record.get('size', src.stat().st_size):
                expect(p[28] and path.startswith(p[28]), f'资源大小不符 {path}')
                with Image.open(src) as image:
                    image.verify()
                self.report.setdefault('recompressed_icons', []).append(path)
            mime = {'.js': 'application/javascript', '.ttf': 'application/font-sfnt', '.csv': 'text/csv',
                    '.webm': 'video/webm'}.get(src.suffix.lower()) or mimetypes.guess_type(path)[0] or 'application/octet-stream'
            if key in audio:
                kind, name, mime = audio[key]
            elif p[32] and path.startswith(p[32]):
                kind, name = 'font', path[len(p[32]):]
            elif p[28] and path.startswith(p[28]):
                kind, name = 'icon', path[len(p[28]):]
            elif p[8] and path.startswith(p[8]) and mime.startswith('video/'):
                kind, name = 'video', path[len(p[8]):]
            else:
                kind, name = 'general', path
            item = dict(type=mime, sid=self.sid())
            if kind == 'icon':
                item['icon-info'] = {'purpose': 'loading-logo' if path == p[39] else 'app-icon'}
            else:
                item['file-info'] = {'purpose': 'none'}
            add_file(self.media[kind], name, item)
            dest = MEDIA[kind] + '/' + relative(name)
            expect(dest not in self.media_paths, f'项目资源重名 {dest}')
            self.media_paths[dest] = src
        expect(set(audio) <= {r['name'].casefold() for r in p[45]}, 'C3 资源清单缺少工程音频')

    def addon_list(self, addon_path):
        kinds = dict(plugin={v[20] for v in self.plugins.values()}, behavior=set(self.behaviors.values()),
                     effect={fx[0] for obj in self.objects for fx in obj[12]})
        for layout in self.p[5]:
            for group in [layout[12], *(row[15] for row in runtime_layers(layout[10]))]:
                kinds['effect'].update(fx[0] for fx in group)
        known = {(a['type'], a['id']): a for a in self.reference.get('usedAddons', [])}
        local = local_addons(addon_path, kinds)
        result, missing, bundled = [], [], []
        for kind, ids in kinds.items():
            for ident in sorted(ids):
                expect(path_part(ident), '无效的扩展 ID')
                custom = ident not in self.db['known'][kind] or ident in self.db['external'][kind]
                meta = dict(known.get((kind, ident), dict(type=kind, id=ident, name=ident,
                                                          author='' if custom else 'Scirra', bundled=False)))
                rel = f'addons/{kind}/{ident}.c3addon'
                if (kind, ident) in local:
                    meta, self.media_paths[rel] = local[kind, ident]
                    bundled.append(ident)
                    self.report.setdefault('local_addons', {})[ident] = meta['version']
                elif meta.get('bundled') and rel.casefold() in self.ref_files:
                    self.media_paths[rel] = self.ref_files[rel.casefold()]
                    bundled.append(ident)
                elif custom:
                    meta['bundled'] = False
                    missing.append(ident)
                result.append(meta)
        self.report.update(bundled_addons=bundled, missing_addons=missing)
        if missing:
            self.report['warnings'].append(f'有 {len(missing)} 个扩展需要在 C3 中另装，可指定 .c3addon 或含扩展的同源 C3P。')
        return result


    def frame(self, row, name, old=None):
        expect(path_part(name), f'无效的图像名 {name}')
        atlas = relative(row[0]).casefold()
        expect(atlas in self.files, f'缺少图集 {atlas}')
        self.images.append((self.files[atlas], name.lower() + '.png', row[2:7]))
        self.frame_id += 1
        frame = dict(width=row[4], height=row[5], originX=0.5, originY=0.5, originalSource='',
                     exportFormat='lossless', exportQuality=0.8, fileType='image/png',
                     imageSpriteId=self.frame_id, useCollisionPoly=True, tag='')
        if len(row) > 7:
            frame.update(duration=row[7], originX=row[8], originY=row[9], tag=row[12] if len(row) > 12 else '')
            if row[10]:
                frame['imagePoints'] = [dict(name=n, x=x, y=y) for n, x, y in row[10]]
            if row[11]:
                frame['collisionPoly'] = dict(points=[v + row[8 + j % 2] for j, v in enumerate(row[11])])
        elif old:
            frame.update({k: old[k] for k in ('originX', 'originY', 'imagePoints', 'collisionPoly') if k in old})
        return frame

    def object(self, index, row):
        name, ref, family, variables = row[:4]
        plug = self.plugins[ref]
        obj = {'name': name, 'plugin-id': plug[20], 'sid': row[11]}
        old = self.meta.get(('families' if family else 'objectTypes', name), {})
        if old.get('sid') != row[11]:
            old = {}
        if plug[1]:
            obj['singleglobal-inst'] = dict(type=name, properties=self.properties('plugin', plug[20], row[16]),
                                            uid=row[17], sid=self.sid(), tags='')
            return obj
        if family:
            obj['members'] = [self.objects[i][0] for i in self.members[index]]
        else:
            obj.update(isGlobal=row[9], editorNewInstanceIsReplica=True)
        inherited = {v[0] for parent in self.parents[index] for v in parent[3]}
        obj['instanceVariables'] = [dict(name=v[2], type=entry(('boolean', 'number', 'string'), v[1]),
                                         desc='', show=True, sid=v[0]) for v in variables if v[0] not in inherited]
        if plug[2] or row[8]:
            obj['behaviorTypes'] = [dict(behaviorId=self.behaviors[b[1]], name=b[0], sid=b[2]) for b in row[8]]
        if plug[8] or row[12]:
            obj['effectTypes'] = [dict(effectId=f[0], name=f[1]) for f in row[12]]
        if row[6]:
            obj['image'] = self.frame(row[6], name, old.get('image'))
        if row[7]:
            animations = []
            for anim, speed, loop, repeat, start, ping, sid, frames in row[7]:
                items = [self.frame(fr, f'{name}-{anim}-{j:03d}') for j, fr in enumerate(frames)]
                animations.append(dict(frames=items, sid=sid, name=anim, isLooping=loop, isPingPong=ping,
                                       repeatCount=repeat, repeatTo=start, speed=speed))
            obj['animations'] = folder(animations)
        return obj

    def properties(self, kind, ident, data):
        key = kind + '.' + ident
        keys, enums = self.db['properties'].get(key, ([], {}))
        if self.report.get('export_schema') == 'legacy-46':
            # Properties added since this schema. Insert at their editor positions.
            if key == 'plugin.Audio' and len(data) == 10:
                data = [*data[:4], False, *data[4:]]
            elif key == 'plugin.Text' and len(data) == 13:
                data = [*data[:11], 0, -1, *data[11:], False]
            elif key == 'plugin.Spritefont2' and len(data) == 14:
                data = [*data, False]
            elif key == 'plugin.NinePatch' and len(data) == 9:
                data = [*data[:6], 1, 1, *data[6:]]
            elif key == 'plugin.Particles' and len(data) == 20:
                data = [*data[:4], True, *data[4:]]
            elif key == 'plugin.TiledBg' and len(data) == 9:
                keys = keys[:9]  # use the editor defaults for tile randomization
            elif key == 'effect.skymen_BetterOutline' and len(data) == 4:
                data = [*data, 1]
        if key == 'behavior.Rotate' and len(data) == 3:
            data = [*data[:2], 0, data[2]]
        if key == 'behavior.solid' and len(data) == 2:
            data = [data[0], False, data[1]]
        if kind == 'effect' and key not in self.db['properties']:
            keys, enums = self.db['properties'].get(key.lower(), ([], {}))
        values = {}
        if len(data) != len(keys):
            self.unknown.add(key)
            self.annotations.setdefault(key, []).append(data)
            return values
        for name, val in zip(keys, data):
            if name in enums:
                if str(val) not in enums[name]:
                    self.unknown.add(key + '.' + name)
                    self.annotations.setdefault(key, []).append(data)
                    continue
                val = enums[name][str(val)]
            if isinstance(val, list) and len(val) == 3:
                val = val + [1]
            values[name] = val
        if key in ('plugin.Sprite', 'behavior.Fade', 'behavior.Rotate', 'behavior.Sin', 'behavior.Orbit'):
            values['live-preview'] = False
        return values

    def instance(self, row):
        w, index, uid, values, behaviors, props, tags = row[:7]
        obj = entry(self.objects, index)
        plugin = self.plugins[obj[1]]
        expect(len(values) == len(obj[3]), f'实例 {uid} 的变量数量不符')
        out = dict(type=obj[0], properties=self.properties('plugin', plugin[20], props), uid=uid, sid=self.sid(),
                   tags=tags, instanceVariables={v[2]: bool(val) if v[1] == 0 else val for v, val in zip(obj[3], values)})
        sources = self.parents[index] + [obj]
        be = [b for t in sources for b in t[8]]
        expect(len(be) == len(behaviors), f'实例 {uid} 行为数量不符')
        if be or w:
            out['behaviors'] = {b[0]: dict(properties=self.properties('behavior', self.behaviors[b[1]], data))
                                for b, data in zip(be, behaviors)}
        if w:
            fx = [f for t in sources for f in t[12]]
            expect(len(fx) == len(w[13]), f'实例 {uid} 效果数量不符')
            if fx:
                out['effects'] = {name: dict(isEnabled=val[0], parameters=self.properties('effect', ident, val[1:]))
                                  for (ident, name), val in zip(fx, w[13])}
            world = dict(x=w[0], y=w[1], width=w[3], height=w[4], originX=w[8], originY=w[9], color=w[7])
            if plugin[23]:
                world['z'] = w[2]
            if plugin[5]:
                world['angle'] = w[6]
            if w[11]:
                world['blendMode'] = entry(BLEND, w[11])
            if w[12]:
                world['sampling'] = entry(('auto', 'nearest', 'bilinear', 'trilinear'), w[12])
            out.update(showing=True, locked=False, world=world)
        return out

    def scene_effects(self, group):
        result = []
        for ident, name, values in group:
            instance = dict(isEnabled=values[0], parameters=self.properties('effect', ident, values[1:]))
            result.append(dict(effectId=ident, name=name, instance=instance))
        return result

    def layer(self, row):
        return dict(name=row[0], overriden=0, subLayers=[self.layer(x) for x in row[21]],
                    instances=[self.instance(i) for i in row[14]],
                    sid=row[2], effectTypes=self.scene_effects(row[15]), isInitiallyVisible=row[3], isInitiallyInteractive=row[13],
                    isHTMLElementsLayer=row[19], color=[1, 1, 1, row[8]], backgroundColor=[v/255 for v in row[4]]+[1],
                    isTransparent=row[5], sampling=row[20], parallaxX=row[6], parallaxY=row[7], scaleRate=row[11],
                    forceOwnTexture=row[9], renderingMode='3d' if row[17] else '2d',
                    drawOrder='camera-distance' if row[18] else 'z-order',
                    useRenderCells=row[10], blendMode=entry(BLEND, row[12]), zElevation=row[16], **{'global': False})

    def layout(self, row):
        out = dict(name=row[0], layers=[self.layer(x) for x in row[10]], sid=row[9], effectTypes=self.scene_effects(row[12]),
                   width=row[1], height=row[2], unboundedScrolling=row[3], sampling=row[7], vpX=row[5], vpY=row[6],
                   projection='orthographic' if row[4] else 'perspective', eventSheet=row[8])
        out['nonworld-instances'] = [self.instance(i) for i in row[11]]
        return out

    def project(self):
        p = self.p
        info = json.loads(self.script('appmanifest.json') or '{}')
        props = dict(description=info.get('description', ''), autoIncrementVersion=False, author='', authorEmail='',
                     authorWebsite='', viewportFit='auto', backgroundColor=[0, 0, 0, 0], splashColor=[1, 1, 1, 0],
                     useThemeColor=False, themeColor=[1, 1, 1, 0], orientations=info.get('orientation', 'any'),
                     webgpu='auto', renderingMode='auto', anisotropicFiltering='auto', maxSpriteSheetSize=2048,
                     loaderStyle='splash', uidAllocationMode='increment', cordovaiOSScheme='app',
                     cordovaAndroidScheme='https', exportFileStructure='folders', scriptsType='module')
        meta = self.reference.get('properties', {})
        props.update({k: meta[k] for k in props if k in meta})
        props.update(version=p[16], appId=p[38], pixelRounding=p[9], useLoaderLayout=p[18],
                     fullscreenMode=entry(FULLSCREEN, p[12]), fullscreenQuality='high' if p[23] else 'low',
                     downscaling='high' if p[24] else 'low', preloadSounds=p[25], fov=p[26], zAxisScale=p[30],
                     gpuPreference=p[34], framerateMode=p[37][0], fixedFramerate=p[37][1], sampling=p[14],
                     zNear=p[46], zFar=p[47], multitexturing=p[50])
        doc = dict(projectFormatVersion=1, savedWithRelease=p[51], name=self.title, runtime='c3', useWorker='auto',
                   bundleAddons=bool(self.report['bundled_addons']), usedAddons=self.addons, uniqueId=p[31],
                   functionsName=self.reference.get('functionsName', 'Functions'), autosaveData=None,
                   containers=[dict(members=[entry(self.objects, i)[0] for i in members]) for members in p[27]],
                   rootFileFolders=self.media, timelines=dict(items=[], subfolders=[folder()]), flowcharts=folder(),
                   models3d=folder(), properties=props, viewportWidth=p[10], viewportHeight=p[11], firstLayout=p[1])
        for section, rows in self.docs.items():
            doc[section] = grouping(rows, self.reference, self.meta, section)
        return doc

    def write(self, root):
        project = self.project()
        dump(root/'project.c3proj', project)
        for section, items in self.docs.items():
            index = {i['name']: i for i in items}
            for rel, name in contents(project[section]):
                dump(root/section/(rel + '.json'), index[name])
        for name, src in self.media_paths.items():
            target = root / relative(name)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(src, target)
        atlases = defaultdict(list)
        for src, name, box in self.images:
            atlases[src].append((name, box))
        (root/'images').mkdir(exist_ok=True)
        for src, frames in atlases.items():
            with Image.open(src) as atlas:
                for name, (x, y, width, height, rotated) in frames:
                    w, h = (height, width) if rotated else (width, height)
                    expect(0 <= x < x+w <= atlas.width and 0 <= y < y+h <= atlas.height, f'图集裁切越界 {name}')
                    image = atlas.crop((x, y, x+w, y+h))
                    if rotated:
                        image = image.transpose(Image.Transpose.ROTATE_90)
                    with (root/'images'/name).open('xb') as out:
                        image.save(out, 'PNG')


def relevant_ids(data):
    if type(data) is int and data > 0:
        yield data
    if isinstance(data, list):
        for value in data:
            yield from relevant_ids(value)


def event_actions(nodes):
    for node in nodes:
        yield from node.get('actions', [])
        yield from event_actions(node.get('children', []))


def uses_dynamic_effect(model):
    """Allow only recognized effect setters with a literal name in every call."""
    setters = set()
    for ref in model.events.refs:
        if 'effect' not in ref.casefold():
            continue
        if not re.fullmatch(r'Plugins\.\w+\.Acts\.Set(?:Layout|Layer)?Effect(?:Param|Enabled)', ref):
            return True
        ace = model.events.catalog.get(ref)
        if not ace or 'effect' not in ace[1]:
            return True
        setters.add(ace[0])
    for sheet in model.sheets:
        for action in event_actions(sheet['events']):
            if action.get('id') in setters:
                name = action.get('parameters', {}).get('effect')
                if not isinstance(name, str) or not re.fullmatch(r'"[^"\r\n]+"', name):
                    return True
    return False


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf8')


def preview_copy(model, root, dest):
    """Disable URL requests in a separate fork, keeping local project file actions."""
    blocked = {
        'AJAX': {'request-url', 'post-to-url', 'post-binary'},
        'Browser': {'go-to-url', 'open-url-in-new-window'},
    }
    plugins = {obj['name']: obj['plugin-id'] for obj in model.docs['objectTypes']}
    shutil.copytree(root, dest)
    project = dest/'project.c3proj'
    doc = manifest(project)
    doc['name'] += ' (Local preview)'
    doc['uniqueId'] = 'p' + uuid4().hex[:10]
    save_json(project, doc)
    disabled = Counter()
    for rel, _ in contents(doc['eventSheets']):
        path = dest/'eventSheets'/(rel + '.json')
        sheet = json.loads(read_text(path))
        for action in event_actions(sheet['events']):
            plugin = plugins.get(action.get('objectClass'))
            if action.get('id') in blocked.get(plugin, ()):
                action['disabled'] = True
                disabled[action['id']] += 1
        save_json(path, sheet)
    check = validate(project)
    compare_source(project, model, check)
    expect(check == model.report['validation'], '预览副本资源、实例或事件核对失败')
    return dict(unique_id=doc['uniqueId'], disabled_actions=dict(disabled), validation=check)


def compatibility_copy(model, root, dest):
    """Omit unreferenced, unavailable behaviors/effects only in a separate copy."""
    missing = set(model.report['missing_addons'])
    if not missing or model.omitted or model.report['source_events']['scripts']:
        return None
    if model.p[35] or any(k.startswith('scripts/project/') and k.endswith('.js') for k in model.files):
        return None
    if any(timeline[5] for timeline in model.p[33] if isinstance(timeline, list) and len(timeline) > 5):
        return None
    addons = {(a['type'], a['id']) for a in model.addons if a['id'] in missing and not a.get('bundled')}
    if any(kind not in ('behavior', 'effect') for kind, _ in addons):
        return None
    for ref in model.events.refs:
        if any(ref.startswith('Behaviors.' + ident + '.') for kind, ident in addons if kind == 'behavior'):
            return None
    if any(kind == 'effect' for kind, _ in addons) and uses_dynamic_effect(model):
        return None

    types = (('behavior', 'behaviorTypes', 'behaviorId', 'behaviors'),
             ('effect', 'effectTypes', 'effectId', 'effects'))
    removals = defaultdict(lambda: defaultdict(set))
    events = json.dumps(model.sheets, ensure_ascii=False).casefold()
    for section in ('objectTypes', 'families'):
        for obj in model.docs[section]:
            for kind, key, field, group in types:
                for component in obj.get(key, []):
                    if (kind, component[field]) not in addons:
                        continue
                    name = component['name']
                    if section == 'families' or name.casefold() in events or component[field].casefold() in events:
                        return None
                    removals[obj['name']][group].add(name)
    for layout in model.docs['layouts']:
        for scene in [layout, *layers(layout['layers'])]:
            for fx in scene['effectTypes']:
                if ('effect', fx['effectId']) in addons:
                    if fx['name'].casefold() in events or fx['effectId'].casefold() in events:
                        return None

    shutil.copytree(root, dest)
    project = dest/'project.c3proj'
    doc = manifest(project)
    doc['usedAddons'] = [a for a in doc['usedAddons'] if (a['type'], a['id']) not in addons]
    doc['name'] += ' (Compatibility)'
    # The compatibility project is an independent, editable fork. Never share
    # its identity with the source project or use it as a same-source reference.
    doc['uniqueId'] = 'c' + uuid4().hex[:10]

    save_json(project, doc)
    counts = Counter()
    for section in ('objectTypes', 'layouts'):
        for rel, name in contents(doc[section]):
            if section == 'objectTypes' and name not in removals:
                continue
            path = dest/section/(rel + '.json')
            item = json.loads(read_text(path))
            if section == 'objectTypes':
                for _, key, _, group in types:
                    if group in removals[name]:
                        item[key] = [c for c in item[key] if c['name'] not in removals[name][group]]
            else:
                for scene in [item, *layers(item['layers'])]:
                    old = scene['effectTypes']
                    scene['effectTypes'] = [f for f in old if ('effect', f['effectId']) not in addons]
                    if len(old) != len(scene['effectTypes']):
                        counts['scene_effects'] += len(old) - len(scene['effectTypes'])
                for instances in [item['nonworld-instances'], *(y['instances'] for y in layers(item['layers']))]:
                    for inst in instances:
                        for group, names in removals.get(inst['type'], {}).items():
                            for component in names:
                                del inst[group][component]
                                counts[group] += 1
            save_json(path, item)
    saved = manifest(project)
    expect(saved['uniqueId'] != model.p[31], '兼容副本与原稿项目 ID 重复')
    expect(not any(a['id'] in missing for a in saved['usedAddons']), '兼容副本仍声明缺失的扩展')
    for section, obj in documents(project, saved):
        if section == 'layouts':
            for scene in [obj, *layers(obj['layers'])]:
                expect(not any(('effect', f['effectId']) in addons for f in scene['effectTypes']), '仍引用缺失的场景效果')
        if section in ('objectTypes', 'families'):
            for kind, key, field, _ in types:
                expect(not any((kind, c[field]) in addons for c in obj.get(key, [])), '兼容副本仍引用缺失的扩展')
    check = validate(project)
    compare_source(project, model, check)
    expect(check == model.report['validation'], '兼容副本资源、实例或事件核对失败')
    return dict(unique_id=saved['uniqueId'], removed_addons=sorted(missing), affected_instances=dict(counts), validation=check)


def copy_project(file, root, archive_input, name):
    # Do not pull neighboring files into a package from an unpacked directory.
    folders = {*SECTIONS, *MEDIA.values(), 'addons', 'images', 'flowcharts', 'models3d', 'timelines'}
    for src in source_files(file.parent).values():
        rel = src.relative_to(file.parent)
        if not archive_input and (rel.parts[0] not in folders and src != file and not src.name.endswith('.uistate.json')):
            continue
        target = root / relative(rel.as_posix())
        target.parent.mkdir(parents=True, exist_ok=True)
        if src == file and name:
            dump(target, dict(manifest(file), name=name))
        else:
            shutil.copyfile(src, target)


def recover(file, mode, options, stage, body, log):
    body.update(engine='C3', input_type=mode, warnings=[])
    ref = open_input(options.reference, allow_project=True) if options.reference and mode == 'export' else nullcontext()
    with ref as reference:
        if mode == 'project':
            log('正在校验现有 C3 工程…')
            doc = manifest(file)
            check = validate(file)
            body.update(title=options.name or doc['name'], version=doc['properties']['version'], unique_id=doc.get('uniqueId'),
                        release=doc['savedWithRelease'], window=[doc['viewportWidth'], doc['viewportHeight']],
                        first_layout=doc.get('firstLayout'), summary=check['summary'], source_events=check['project_events'],
                        bundled_addons=[a['id'] for a in doc.get('usedAddons', []) if a.get('bundled')])
        else:
            log('正在分析 C3 引用表、事件表达式和图集…')
            model = Export(file, reference, body, options)
            if model.omitted:
                dump(stage/'unresolved-events.json', model.omitted)
            if model.annotations:
                dump(stage/'unresolved-properties.json', model.annotations)
            if body.get('extra_data'):
                dump(stage/'extra-data.json', {str(i): model.p[i] for i in (33,35,44,49,52) if i < len(model.p) and model.p[i]})
        if options.inspect:
            body['status'] = 'inspect'
            return
        slug = clean_file(body['title'])
        root = stage / slug
        if mode == 'project':
            copy_project(file, root, Path(options.source).suffix.lower() in ('.zip', '.c3p'), options.name)
        else:
            log('正在重建 C3 对象、布局、事件表，并拆分图集…')
            model.write(root)
        project = root/'project.c3proj'
        log('正在回读 C3 工程并核对引用、事件数量和图片尺寸…')
        check = validate(project)
        if mode == 'export':
            compare_source(project, model, check)
        for key, value in check['summary'].items():
            expect(value == body['summary'][key], f'工程统计不符 {key}')
        if not body.get('omitted_blocks'):
            expect(Counter(check['project_events']) == Counter(body['source_events']), '生成的 C3 事件计数不符。')
        body.update(project=project.relative_to(stage).as_posix(), c3p=slug+'.c3p', validation=check)
        if mode == 'export' and body.get('missing_addons'):
            compat = compatibility_copy(model, root, stage.parent/'compat')
            if compat:
                body['compatibility'] = dict(c3p=slug+'-兼容版.c3p', **compat)
        if mode == 'export' and options.local_preview:
            source = stage.parent/'compat' if body.get('compatibility') else root
            preview = preview_copy(model, source, stage.parent/'preview')
            body['preview'] = dict(c3p=slug+'-本地预览.c3p', **preview)
        partial = any(body.get(k) for k in ('omitted_blocks', 'unknown_properties', 'extra_data'))
        body['status'] = 'partial' if partial else 'ok'


def report(body):
    existing = body['input_type'] == 'project'
    lines = [f"ConstructRecover  {body['tool_version']}  ·  Construct 3",
             {'failed':'未生成工程', 'inspect':'仅分析', 'ok':'已通过结构检查', 'partial':'部分恢复'}[body['status']],
             '输入  ' + body['source'], '处理方式  ' + ('已有工程校验及重新打包' if existing else '从 HTML5 导出重建工程')]
    if 'summary' in body:
        s, e = body['summary'], body['source_events']
        release = f"目标 C3 {body['target_release']}" if body.get('target_release') else f"C3 {body['release']}"
        lines += [f"项目  {body['title']}  {body['version']}  ·  {release}",
                  f"对象 {s['objects']}  家族 {s['families']}  布局 {s['layouts']}  事件表 {s['sheets']}",
                  f"实例 {s['instances']}  全局实例 {s['global_instances']}  动画帧 {s['frames']}  单图 {s['textures']}",
                  f"音频 {s['sounds']+s['music']}  其他文件 {s['files']}",
                  f"输入条件 {e.get('conditions',0)}  动作 {e.get('actions',0)}  脚本事件 {e.get('scripts',0)}"]
    if body.get('reference'):
        lines.append('同源参考工程  '+body['reference']['source']+'  用于扩展、目录分组、项目设置和单图原点。')
    if body.get('bundled_addons'):
        lines.append('内嵌扩展  '+', '.join(body['bundled_addons']))
    if body.get('missing_addons'):
        lines.append('需另装或核对的扩展  '+', '.join(body['missing_addons']))
    if body.get('compatibility'):
        lines += ['缺少扩展时请从本地文件打开  '+body['compatibility']['c3p'],
                  '兼容版独立项目 ID  '+body['compatibility']['unique_id'],
                  '兼容版保留事件，移除了缺失的行为与效果，画面或动画可能有差异。原恢复稿仍保留扩展声明。']
    if body.get('preview'):
        lines += ['本地预览副本  '+body['preview']['c3p'],
                  f"副本禁用了 {sum(body['preview']['disabled_actions'].values())} 个 AJAX 请求或浏览器跳转动作。保留工程文件读取。",
                  '该选项仅针对已识别的 URL 动作，脚本、扩展或其他功能仍可能联网。']
    if body.get('project'):
        label = '原恢复稿  ' if body.get('compatibility') or body.get('preview') else '打开  '
        lines += [label+body['c3p'], '目录工程  '+body['project'], f"已回读工程文件 {body['validation']['project_files']} 个。"]
        if not existing:
            v = body['validation']
            lines.append(f"匹配事件标识 {v['source_event_ids_matched']} 个，核对实例变量初值 {v['values_matched']} 个。")
        if body.get('zip'):
            lines.append('分享包  '+body['zip'])
    if body.get('omitted_blocks'):
        lines.append('未转换的事件见 unresolved-events.json。')
    lines += body['errors'] + body['warnings']
    if not existing:
        lines.append('导出可能省略禁用事件、注释、编辑器设置与原图。表达式由运行代码推断，请在 C3 中检查预览。')
    lines.append('仅对可信工程启用脚本与第三方扩展。工具未执行游戏或扩展代码。')
    return '\n'.join(lines)+'\n'
