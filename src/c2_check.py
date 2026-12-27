"""Inspect classic Construct 2 JSON exports, check editable projects, or pack a checked CAPX."""
import argparse
import json
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def rel(name):
    require(isinstance(name, str) and name, 'Empty resource name')
    parts = name.replace('\\', '/').split('/')
    require(all(x and x not in {'.', '..'} and ':' not in x for x in parts), f'Invalid relative path {name!r}')
    return '/'.join(parts)


def child(root, name):
    f = (root / rel(name)).resolve()
    require(f.is_relative_to(root), f'Resource outside root: {name}')
    return f


def load_data(path):
    if path.is_dir():
        choices = [path / 'data.js', path / 'www/data.js']
        choices = [f for f in choices if f.is_file()]
        require(len(choices) == 1, 'Point to one data.js or its parent directory')
        path = choices[0]
    try:
        data = json.loads(path.read_text('utf-8-sig'))
    except json.JSONDecodeError as exc:
        raise ValueError(f'Expected JSON. Do not execute data.js. Inspect wrapper or export version ({exc})') from exc
    p = data.get('project') if isinstance(data, dict) else None
    require(isinstance(p, list) and len(p) >= 12 and all(isinstance(p[i], list) for i in (3, 4, 5, 6)),
            'Unrecognized project array. Inspect its runtime before mapping fields')
    require(all(isinstance(o, list) and len(o) >= 12 and isinstance(o[3], list) for o in p[3]),
            'Unrecognized object table')
    require(all(isinstance(l, list) and len(l) >= 8 for l in p[5]), 'Unrecognized layout table')
    return path.resolve(), p


def instances(p):
    for layout in p[5]:
        for layer in layout[6]:
            yield from layer[14]
        yield from layout[7]


def events(items):
    for event in items:
        yield event
        if event[0] == 0 and len(event) > 7:
            yield from events(event[7])


def inspect_export(source):
    file, p = load_data(source)
    runtime = next((file.parent / n for n in ('c2runtime.js', 'objrefs.js') if (file.parent / n).is_file()), None)
    refs = []
    if runtime:
        code = runtime.read_text('utf-8-sig')
        match = re.search(r'getObjectRefTable\s*=\s*function\s*\(\s*\)\s*\{\s*return\s*\[(.*?)\]\s*;?\s*\}', code, re.S)
        if match:
            refs = [r.strip() for r in match[1].split(',') if r.strip()]
    objs = p[3]
    all_events = [event for sheet in p[6] for event in events(sheet[1])]
    blocks = [event for event in all_events if event[0] == 0]
    images, plugins, behaviors = set(), set(), set()
    for obj in objs:
        plugins.add(obj[1])
        if obj[6]:
            images.add(rel(obj[6][0]))
        for anim in obj[7] or []:
            images.update(rel(frame[0]) for frame in anim[7])
        if obj[8]:
            behaviors.update(b[1] for b in obj[8])
    def reference(i):
        return refs[i] if 0 <= i < len(refs) else f'#{i}'
    return {'file': str(file), 'first_layout': p[1], 'size': p[10:12],
            'object_types': sum(not obj[2] for obj in objs), 'families': len(p[4]),
            'layouts': [l[0] for l in p[5]], 'sheets': [s[0] for s in p[6]],
            'instances': sum(1 for i in instances(p)), 'blocks_including_groups': len(blocks),
            'conditions_excluding_groups': sum(len(b[5]) for b in blocks if not b[1]),
            'actions': sum(len(b[6]) for b in blocks), 'event_variables': sum(e[0] == 1 for e in all_events),
            'runtime': str(runtime) if runtime else None,
            'reference_count': len(refs), 'plugins': [reference(i) for i in sorted(plugins)],
            'behaviors': [reference(i) for i in sorted(behaviors)], 'images': len(images),
            'missing_images': sorted(name for name in images if not child(file.parent, name).is_file())}


@contextmanager
def project_files(path):
    path = path.resolve()
    if path.is_dir():
        projects = list(path.glob('*.caproj'))
        require(len(projects) == 1, 'Pass the .caproj path or a directory with exactly one .caproj')
        path = projects[0]
    if path.suffix.lower() == '.caproj':
        yield path.name, lambda name: child(path.parent, name).read_bytes()
        return
    with zipfile.ZipFile(path) as archive:
        require(len(archive.infolist()) < 150000 and sum(i.file_size for i in archive.infolist()) <= 8 * 1024**3,
                'Archive is too large. Select an unpacked project instead.')
        members = {}
        seen = set()
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = rel(entry.filename)
            require(name.casefold() not in seen, f'Duplicate archive member {name}')
            seen.add(name.casefold())
            members[name] = entry
        projects = [n for n in members if n.lower().endswith('.caproj')]
        require(len(projects) == 1, 'Expected exactly one .caproj in the archive')
        prefix, _, project = projects[0].rpartition('/')
        require(path.suffix.lower() != '.capx' or not prefix, 'CAPX requires a root-level .caproj')
        def read(name):
            key = f'{prefix}/{rel(name)}' if prefix else rel(name)
            if key not in members:
                raise FileNotFoundError(key)
            return archive.read(members[key])
        require(archive.testzip() is None, 'Archive CRC mismatch')
        yield project, read


BLOCKS = ('event-block', 'event-group')
EVENT_TAGS = (*BLOCKS, 'condition', 'action', 'variable')


def xml_events(node, parent=None):
    """Keep the containing block or group even across XML wrapper elements."""
    yield node, parent
    if node.tag in BLOCKS:
        parent = int(node.get('sid')) if node.get('sid') else None
    for child_node in node:
        yield from xml_events(child_node, parent)


def source_events(items, parent=None):
    for event in items:
        if event[0] == 1:
            require(event[2] in (0, 1), f'Unexpected type for event variable {event[1]}')
            value = event[3]
            if isinstance(value, str):
                value = value.replace('\r\n', '\n').replace('\r', '\n')
            yield event[6], 'variable', parent, (event[1], ('number', 'text')[event[2]], value,
                                                  bool(event[4]), bool(event[5]))
        elif event[0] == 0:
            sid = event[4]
            yield sid, ('event-group' if event[1] else 'event-block'), parent, None
            if not event[1]:
                for c in event[5]:
                    yield c[7], 'condition', sid, None
            for a in event[6]:
                yield a[3], 'action', sid, None
            if len(event) > 7:
                yield from source_events(event[7], sid)
        else:
            require(event[0] == 2, f'Unrecognized event kind {event[0]}')


def variable_info(node):
    value = node.text or ''
    if node.get('type') == 'number':
        value = int(value) if re.fullmatch(r'[+-]?\d+', value) else float(value)
    flags = [node.get(key, '0') for key in ('static', 'constant')]
    require(all(v in ('0', '1', 'false', 'true') for v in flags), f'Invalid variable flags for SID {node.get("sid")}')
    return (node.get('name'), node.get('type'), value, *(v in ('1', 'true') for v in flags))


def event_totals(counts):
    return {'blocks_including_groups': sum(counts[k] for k in BLOCKS),
            'conditions_excluding_groups': counts['condition'], 'actions': counts['action'],
            'event_variables': counts['variable']}


def compare_source(p, records, recovered, names, layout_names, sheets, hints):
    checks = 0
    require(len(records) == sum(1 for _ in instances(p)), 'Layout instance count differs from source')
    require(set(names) == {o[11] for o in p[3]}, 'Object/family SID set differs from source')
    require({l[0] for l in p[5]} == layout_names, 'Layout names differ from source')
    require({s[0] for s in p[6]} == sheets, 'Event sheet names differ from source')
    for item in instances(p):
        _, idx, uid, values = item[:4]
        obj = p[3][idx]
        require(uid in records, f'Missing source UID {uid}')
        kind, actual = records[uid]
        require(kind == names[obj[11]], f'Object type changed for UID {uid}')
        for sid, raw in zip(obj[3], values, strict=True):
            require(sid in actual, f'Missing variable UID {uid}, SID {sid}')
            require(actual[sid] == raw[0], f'Initial value differs at UID {uid}, SID {sid}: {actual[sid]!r} vs {raw[0]!r}')
            checks += 1
    original = {}
    for sh in p[6]:
        for sid, tag, parent, details in source_events(sh[1]):
            require(sid not in original, f'Duplicate source event SID {sid}')
            original[sid] = (tag, sh[0], parent, details)
    missing = original.keys() - recovered.keys()
    require(not missing, f'Missing {len(missing)} source event/variable SIDs, e.g. {sorted(missing)[:8]}')
    moved, added = [], []
    for sid, (tag, sheet, parent, details) in recovered.items():
        if sid not in original:
            added.append({'sheet': sheet, 'kind': tag, 'sid': sid, 'parent_sid': parent})
            continue
        kind, old_sheet, old_parent, expected = original[sid]
        require(tag == kind, f'Event SID {sid} changed from {kind} to {tag} in {sheet}')
        if tag == 'variable':
            require((sheet, parent) == (old_sheet, old_parent), f'Event variable scope changed for SID {sid} in {sheet}')
            require(details == expected, f'Event variable differs at SID {sid} in {sheet}: {details!r} vs {expected!r}')
        if (sheet, parent) != (old_sheet, old_parent):
            moved.append({'sheet': sheet, 'kind': tag, 'sid': sid, 'parent_sid': parent,
                          'source_sheet': old_sheet, 'source_parent_sid': old_parent})
    if added:
        counts = Counter(entry['kind'] for entry in added)
        hints.append('Additional nodes: ' + ', '.join(f'{tag} +{n}' for tag, n in sorted(counts.items()))
                     + ' in ' + ', '.join(sorted({entry['sheet'] for entry in added})))
    if moved:
        hints.append(f'{len(moved)} source nodes changed parent or sheet. See moved_events.')
    totals = event_totals(Counter(v[0] for v in original.values()))
    return {'values_matched': checks, 'source_event_ids_matched': len(original) - totals['event_variables'],
            'event_variables_matched': totals['event_variables'], 'source_events': totals,
            'additional_sids': added, 'moved_events': moved}


def check(project, read, source=None):
    used, hints, sids = set(), [], set()
    def take(name):
        name = rel(name)
        used.add(name)
        return read(name)
    def xml(name, tag):
        doc = ET.fromstring(take(name))
        require(doc.tag == tag, f'Unexpected root {doc.tag} in {name}')
        return doc
    root = xml(project, 'c2project')
    frame_count = 0
    names, variables, records, members, kinds = {}, {}, {}, defaultdict(list), {}
    for node in [*root.iter('object-type'), *root.iter('family')]:
        name = node.get('name')
        require(name and name.casefold() not in kinds, f'Missing or duplicate object name {name}')
        kinds[name.casefold()] = name
        if 'sid' in node.attrib:
            sid = int(node.get('sid'))
            require(sid not in names, f'Duplicate object SID {sid}')
            names[sid] = name
        variables[name] = {}
        for var in node.findall('instance-variables/instance-variable'):
            dtype = var.get('type')
            require(dtype in ('number', 'boolean', 'string'), f'{name}.{var.get("name")}: invalid instance variable type {dtype}')
            variables[name][var.get('name')] = (dtype, int(var.get('sid')) if var.get('sid') else None)
        for member in node.findall('members/member'):
            members[member.text].append(name)
        if node.find('texture') is not None:
            require(take(f'Textures/{name}.png').startswith(b'\x89PNG\r\n\x1a\n'), f'Bad texture for {name}')
        for anim in node.iter('animation'):
            frames = anim.findall('frame')
            count = int(anim.get('framecount', len(frames)))
            # Some old projects only store framecount and the PNGs.
            require(count >= 0 and (not frames or len(frames) == count), f'Frame count mismatch on {name}')
            frame_count += count
            for index in range(count):
                frame = f'Animations/{name}/{anim.get("name")}/{index:03}.png'
                require(take(frame).startswith(b'\x89PNG\r\n\x1a\n'), f'Bad frame {frame}')
    for obj in members:
        require(obj in variables, f'Unknown family member {obj}')
    for section in ('files-folder', 'music-folder', 'sounds-folder'):
        for f in root.findall(f'{section}//file'):
            take('Files/' + f.get('name'))
    sheets, includes, layout_names, callbacks = set(), set(), set(), set()
    direct = Counter()
    function_types = {o.get('name') for o in root.iter('object-type') if o.find("plugin[@id='Function']") is not None}
    disabled = 0
    disabled_actions, recovered, counts = [], {}, Counter()
    for entry in root.findall('event-folder//event-sheet'):
        tree = xml('Event sheets/' + entry.text, 'c2eventsheet')
        sheet = tree.findtext('name')
        sheets.add(sheet)
        for node, parent in xml_events(tree):
            sid = int(node.get('sid')) if node.get('sid') else None
            if sid is not None:
                if sid in sids:
                    require(not source, f'Duplicate event SID {sid}')
                    hints.append(f'Duplicate event SID {sid} in {entry.text}')
                sids.add(sid)
            if node.tag in EVENT_TAGS:
                counts[node.tag] += 1
                if source:
                    require(sid is not None, f'Missing {node.tag} SID in {entry.text} for source comparison')
                    details = variable_info(node) if node.tag == 'variable' else None
                    recovered[sid] = (node.tag, sheet, parent, details)
            if node.tag == 'include':
                includes.add(node.text)
            if node.get('disabled') in ('1', 'true'):
                disabled += 1
                if node.tag == 'action':
                    info = {'sheet': sheet, 'parent_sid': parent, 'sid': sid,
                            'object': node.get('type'), 'action': node.get('name', node.get('id'))}
                    if node.get('type') in function_types and node.get('id') == '0':
                        info['function_expression'] = node.findtext("param[@id='0']", '')
                    disabled_actions.append(info)
                continue
            if node.tag == 'variable':
                require(node.get('type') in ('text', 'number'), f'Invalid event variable type in {entry.text}')
            if node.tag not in ('condition', 'action'):
                continue
            target = node.get('type', '')
            require(target == 'System' or target in variables, f'Unknown object {target} in {entry.text}')
            if target in function_types and node.get('id') == '0':
                value = node.findtext("param[@id='0']", '')
                if re.fullmatch(r'"[^"]*"', value):
                    key = value[1:-1].casefold()
                    if node.tag == 'condition':
                        callbacks.add(key)
                    else:
                        direct[key] += 1
    require(includes <= sheets, f'Unknown includes: {includes-sheets}')
    for entry in root.findall('layout-folder//layout'):
        tree = xml('Layouts/' + entry.text, 'c2layout')
        layout_names.add(tree.findtext('name'))
        sheet = tree.findtext('event-sheet')
        require(not sheet or sheet in sheets, f'Unknown event sheet {sheet} in {entry.text}')
        for instance in tree.iter('instance'):
            kind = instance.get('type')
            require(kind in variables, f'Missing type {kind}')
            if instance.get('uid') is None:
                require(not source, 'Missing UID for source comparison')
                uid = f'legacy-{len(records)}'
            else:
                uid = int(instance.get('uid'))
            require(uid not in records, f'Duplicate UID {uid}')
            definitions = {k: v for parent in [*members[kind], kind] for k, v in variables[parent].items()}
            actual = {}
            for value in instance.findall('instance-variables/*'):
                require(value.tag in definitions, f'Unknown variable {kind}.{value.tag}')
                dtype, sid = definitions[value.tag]
                text = value.text or ''
                if dtype == 'boolean':
                    require(text in ('true', 'false'), f'UID {uid} {value.tag} expects true or false')
                    actual[sid] = int(text == 'true')
                elif dtype == 'number':
                    actual[sid] = int(text) if re.fullmatch(r'[+-]?\d+', text) else float(text)
                else:
                    actual[sid] = text
            records[uid] = (kind, actual)
    first = root.findtext('first-layout')
    if any(isinstance(uid, str) for uid in records):
        hints.append('Some instances lack UIDs. Only structural checks performed.')
    if first and first not in layout_names:
        hints.append(f'Check first-layout setting {first!r}')
    if direct.keys() - callbacks:
        hints.append('Literal calls without obvious handlers: ' + ', '.join(sorted(direct.keys()-callbacks)))
    require(len(used) == len({f.casefold() for f in used}), 'Conflicting file names on Windows')
    if disabled:
        hints.append(f'{disabled} explicitly disabled nodes, including {len(disabled_actions)} actions. See disabled_actions.')
    result = {'project': project, 'layouts': len(layout_names), 'event_sheets': len(sheets), 'instances': len(records),
              'objects': sum(1 for _ in root.iter('object-type')), 'families': sum(1 for _ in root.iter('family')),
              'frames': frame_count,
              'project_files': len(used), 'project_events': event_totals(counts), 'disabled_nodes': disabled,
              'disabled_actions': disabled_actions, 'review': hints}
    if source:
        source_model = source if isinstance(source, list) else load_data(source)[1]
        result.update(compare_source(source_model, records, recovered, names, layout_names, sheets, hints))
    return result, used


def run(args):
    if args.command == 'inspect':
        return inspect_export(args.input)
    with project_files(args.input) as (name, read):
        report, files = check(name, read, args.source)
        if args.command == 'pack':
            dst = args.output.resolve()
            require(dst.suffix.lower() == '.capx' and not dst.exists(), 'Choose a new .capx path')
            dst.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
                stage = Path(temp) / dst.name
                with zipfile.ZipFile(stage, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
                    for key in sorted(files):
                        z.writestr(key, read(key))
                with project_files(stage) as (packed_name, packed_read):
                    second, packed_files = check(packed_name, packed_read, args.source)
                    require(second == report and packed_files == files and all(read(k) == packed_read(k) for k in files),
                            'Packed project differs from input')
                require(not dst.exists(), 'Output appeared while packing')
                stage.rename(dst)
            report['output'] = str(dst)
        return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='command', required=True)
    for action in ['inspect', 'check', 'pack']:
        cmd = sub.add_parser(action)
        cmd.add_argument('input', type=Path, help='data.js / www' if action == 'inspect' else '.caproj / .capx / project ZIP')
        if action != 'inspect':
            cmd.add_argument('--source', type=Path, help='Compare to the original data.js by SID and UID')
        if action == 'pack':
            cmd.add_argument('output', type=Path, help='New .capx file')
    try:
        report = run(cli.parse_args())
        print(json.dumps(report, indent=2, ensure_ascii=False))
    except (OSError, TypeError, IndexError, KeyError, ValueError, ET.ParseError, zipfile.BadZipFile) as exc:
        sys.exit(f'Check failed: {exc}')


if __name__ == '__main__':
    main()
