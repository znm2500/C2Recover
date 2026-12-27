"""Resolve object, family, variable and asset identities for an individual export."""
from __future__ import annotations
import json
import re
from pathlib import Path, PurePosixPath
from collections import defaultdict
from c2_check import instances
from events import EventWriter, children
from addons import import_addons
from addon_export import resolve_effects, runtime_text
from reader import (compressed_refs, RecoveryError, catalog, check_model, clean_file, expect, identifier, load_reference,
                    load_refs, path_part, read_json, read_text, relative, source_files)

AUDIO = {'.ogg','.m4a','.wav','.mp3','.webm','.aac','.opus','.flac'}
EXTERNAL = {'.txt','.csv','.json','.xml','.ini','.tsv','.tmx','.tsx','.scml','.scon','.webvtt','.vtt',
            '.srt','.mp4','.ogv','.ttf','.otf','.woff','.woff2','.fnt','.atlas','.bin','.dat','.webmanifest'}
IMAGE = {'.png','.jpeg','.jpg','.webp','.gif','.bmp'}
EXCLUDE = {'data.js','data.json','package.json','manifest.json','manifest.webmanifest',
           'objrefs.json','c2runtime.js','objrefs.js','offline.js','offline.json','config.xml'}


def download_copies(files, data, project):
    """Exclude numbered browser copies only if a C2 offline list and file contents agree."""
    manifest = files.get('offline.js') or files.get('offline.json')
    if not manifest:
        return set()
    try:
        if manifest.stat().st_size>16*1024*1024:
            return set()
        info = read_json(read_text(manifest))
        if not isinstance(info,dict) or not isinstance(info.get('fileList'),list):
            return set()
        listed = {relative(v).casefold() for v in info['fileList']}
        if data.name.casefold() not in listed or not listed.issubset(files):
            return set()
        # Some shell files are deliberately omitted by the C2 offline cache.
        listed.update(('appmanifest.json','sw.js','offline.js','offline.json','index.html'))
        copies = set()
        source = json.dumps(project,ensure_ascii=False).casefold()
        for name in files.keys()-listed:
            original = re.sub(r' [(][0-9]+[)](?=[.][^/]+$)', '', name,count=1)
            if original not in listed or original not in files or files[name].stem.casefold() in source:
                continue
            a,b = files[name],files[original]
            if a.stat().st_size!=b.stat().st_size:
                continue
            with a.open('rb') as first, b.open('rb') as second:
                if all(chunk==second.read(len(chunk)) for chunk in iter(lambda:first.read(1024*1024),b'')):
                    copies.add(name)
        return copies
    except (ValueError,OSError,RecursionError):
        return set()


class Model(EventWriter):
    def __init__(self, data, *, refs_file=None, reference=None, mapping=None, guards=True, name=None, addons=None, sdk=None):
        self.data = Path(data).resolve()
        self.root = self.data.parent
        self.p = p = check_model(read_json(read_text(self.data)))
        self.objects, self.groups, self.layouts, self.sheets = p[3:7]
        self.title = str(name or self.option(26, '') or p[0] or self.root.name or 'Game')
        self.slug = clean_file(self.title)
        self.guards = guards
        self.instances = list(instances(p))
        self.files = source_files(self.root)
        self.reference,self.sdk=reference,sdk
        self.saved=self.mapping_result=self.original_sheets=None
        self.match_counts,self.omitted={},[]
        self.tag_defaults=set()
        if refs_file and Path(refs_file).suffix.lower()=='.json':
            payload=json.loads(read_text(Path(refs_file)))
            if isinstance(payload,dict) and ('fingerprint' in payload or 'format' in payload):
                self.saved=payload
        self.refs,self.runtime=([],None) if self.saved is not None else load_refs(self.root,refs_file)
        self.ref_objects, self.ref_vars = load_reference(reference)
        self.db = catalog(mapping)
        self.addon_source, self.imported = addons, {}
        self.runtime_code, self.shaders = '', {}
        self.notices, self.errors, self.components, self.addons = {}, {}, {}, {}
        self.local_components,self.component_ids={},{}
        from local_components import load_installed
        load_installed(self)
        self.needed_refs = {}
        self.filemap, self.images, self.asset_names = {}, {}, {}
        self.locations = defaultdict(list)
        self.names, self.name_sources = {-1:'System'}, {}
        self.vnames, self.vtypes, self.var_sources = {}, {}, {}
        self.parents = defaultdict(list)
        self.families = {}
        self.plugs, self.behs, self.fxids = set(),set(),set()
        self.entered, self.guarded, self.event_total = False, {}, {}
        self.source_var_names = {}
        self.music, self.sounds, self.file_params = set(),set(),set()
        self.location = '项目数组'
        self.frames, self.textures = 0,0
        self.stats = {'objects':sum(not o[2] for o in self.objects),'families':len(self.groups),
                      'layouts':len(self.layouts),'sheets':len(self.sheets),'instances':len(self.instances),
                      'global_instances':sum(len(o)>14 for o in self.objects),'refs':len(self.refs)}

    def option(self, idx, default):
        return self.p[idx] if idx < len(self.p) and self.p[idx] is not None else default

    def warn(self,message):
        self.notices[message] = True

    def block(self,message,location=''):
        self.errors.setdefault(message,location or self.location)

    def diagnostics(self):
        return [f'{key}  [{value}]' if value else key for key,value in self.errors.items()]

    def references_needed(self):
        def remember(idx, kind, where):
            if isinstance(idx,int) and 0<=idx<=100000:
                row=self.needed_refs.setdefault(idx,{'index':idx,'kind':kind,'first_use':where,'uses':0})
                row['uses']+=1
        def expressions(x,where):
            if not isinstance(x,list) or not x:return
            if isinstance(x[0],int) and x[0] in (19,20,22):
                index={19:1,20:2,22:3}[x[0]]
                if len(x)>index:remember(x[index],'expression',where)
            for child in x:
                if isinstance(child,list):expressions(child,where)
        for i,o in enumerate(self.objects):
            remember(o[1],'plugin',f'object {i} ({o[0]})')
            for behavior in o[8]:remember(behavior[1],'behavior',f'object {i} / {behavior[0]}')
        for row in self.p[2]:
            if row[0] not in self.needed_refs:remember(row[0],'plugin','project[2]')
        for sheet,items,*_ in self.sheets:
            for e in children(items):
                if e[0]!=0:continue
                for cond,rows in [(True,e[5]),(False,e[6])]:
                    for row in rows:
                        where=f'{sheet} / SID {row[7 if cond else 3]} / object {row[0]}'
                        remember(row[1],'condition' if cond else 'action',where)
                        pos=9 if cond else 5
                        if len(row)>pos:expressions(row[pos],where)
        self.needed_refs = [self.needed_refs[k] for k in sorted(self.needed_refs)]

    def combined(self,obj,field):
        return [row for index in self.parents[obj]+[obj] for row in self.objects[index][field]]

    def type_for(self,sid,kind):
        old = self.vtypes.get(sid)
        if old and old != kind:
            self.block(f'变量 SID {sid} 同时呈现 {old} 和 {kind} 类型。请检查引用表和变量下标。')
        self.vtypes[sid] = kind

    def body(self):
        required = {group:[self.component_ids.get((group,k),k) for k in keys]
                    for group,keys in self.addons.items()}
        return {'title':self.title,'format':'Construct 2 HTML5','reference_table':self.runtime,'matches':self.match_counts,'omitted_blocks':self.omitted,
                'window':self.p[10:12], 'first_layout':self.p[1], 'summary':self.stats,
                'source_events':self.event_total,'components':self.components, 'requires_addons':required,
                'guards':self.guarded,'warnings':list(self.notices),'errors':self.diagnostics()}

    def analyze(self):
        if self.entered:
            return
        self.entered = True
        from local_components import repair_numbers
        repair_numbers(self)
        for i,o in enumerate(self.objects):
            self.location = f'对象 {i}'
            if o[6]:
                self.textures += 1
                self.image(o[6][0])
            for anim in o[7] or []:
                expect(path_part(anim[0]), f'动画名无法用作文件名 {anim[0]}')
                for frame in anim[7]:
                    self.frames += 1
                    self.image(frame[0])
            for fx in o[12]:
                self.fxids.add(fx[0])
        for layout in self.layouts:
            for fx in layout[8]:
                self.fxids.add(fx[0])
            for layer in layout[6]:
                self.fxids.update(fx[0] for fx in layer[15])
        self.stats.update({'source_images':len(self.images),'frames':self.frames,'textures':self.textures})
        self.references_needed()
        if not self.refs and (self.objects or self.p[2] or any(e[0] == 0 and (e[5] or e[6]) for s in self.sheets for e in children(s[1]))):
            from minified import resolve
            if not resolve(self):
                if self.saved is not None:
                    self.block('无法匹配当前运行库的压缩映射。','引用表')
                    return
                self.block('找不到可读引用表。请保留原始 objrefs.js 或 c2runtime.js。','引用表')
                return
            if self.errors:
                return
        if self.needed_refs and self.needed_refs[-1]['index']>=len(self.refs):
            self.block(f'引用表长度为 {len(self.refs)}，导出数据使用了下标 {self.needed_refs[-1]["index"]}。请核对版本。','引用表')
            return
        try:
            self.components_check()
            self.build_names()
            self.scan_events()
            self.assign_variables()
            self.assets()
        except RecoveryError as err:
            self.block(str(err))

    def components_check(self):
        self.location = '组件映射'
        self.plugs = {self.ref(row[0]) for row in self.p[2]}
        self.plugs.update(self.ref(o[1]) for o in self.objects)
        self.behs = {self.ref(row[1]) for o in self.objects for row in o[8]}
        for category, values in [('plugins', self.plugs),('behaviors',self.behs),('effects',self.fxids)]:
            self.components[category] = sorted(values)
        if self.addon_source:
            imported = import_addons(self.addon_source,self.db,self.components,self.warn)
            for category,specs in imported.items():
                self.imported.setdefault(category,{}).update(specs)
                for key in specs:
                    self.local_components.pop((category,key),None)
        from compat import select_extended_behaviors
        select_extended_behaviors(self)
        if any(key not in self.db[group] or self.db[group][key].get('compat') or self.db[group][key].get('custom')
               for group,values in self.components.items() for key in values):
            self.runtime_code = runtime_text(self)
        from local_components import select_components, select_effects
        select_components(self)
        select_effects(self)
        resolve_effects(self)
        for category, values in self.components.items():
            for key in values:
                meta = self.db[category].get(key)
                if meta is None:
                    source = '原效果 XML' if category=='effects' else '原版 .c2addon 或 edittime.js'
                    self.block(f'缺少 {category} 映射 {key}，请在高级选项选择{source}或匹配的映射 JSON。')
                elif meta.get('custom') or meta.get('compat'):
                    self.addons.setdefault(category,[]).append(key)
        for row in self.groups:
            parent,*members = row
            expect(0 <= parent < len(self.objects) and self.objects[parent][2],f'无效家族索引 {parent}')
            self.families[parent] = members
            for member in members:
                expect(0 <= member < len(self.objects) and not self.objects[member][2],f'家族成员索引无效 {member}')
                self.parents[member].append(parent)
        for group in self.option(28,[]):
            expect(all(0<=i<len(self.objects) for i in group),f'容器内的对象索引无效 {group}')

    def build_names(self):
        self.location = '对象名称'
        used = {'system','true','false','and','or','not','newline'} | {
            e[1].casefold() for sheet in self.sheets for e in children(sheet[1]) if e[0]==1}
        candidates = []
        for i,o in enumerate(self.objects):
            plugin = self.ref(o[1])
            info = self.ref_objects.get(o[11])
            original = o[0] or ''
            if original and not re.fullmatch(r't\d+',original,re.I):
                rank,name,source = 0,original,'export'
            elif info and info[0] == plugin and info[1]:
                rank,name,source = 1,info[1],'reference_sid'
            elif o[2]:
                rank,name,source = 3,'Family' + str(i),'family_index'
            elif o[6] or (o[7] and o[7][0][7]):
                image = (o[6] or o[7][0][7][0])[0]
                file = PurePosixPath(image.replace('\\','/')).stem
                stem = re.split(r'-sheet\d*|-[^-]+-\d{3,}$', file,flags=re.I)[0]
                rank,name,source = 2,stem[:1].upper()+stem[1:],'image'
            else:
                rank,name,source = 1,{'Arr':'Array','NodeWebkit':'NWjs'}.get(plugin,plugin),'plugin'
            candidates.append((rank,i,name,source))
        for rank,i,name,source in sorted(candidates):
            self.names[i] = identifier(name,'Object'+str(i),used)
            self.name_sources[i] = source
        for item in self.instances:
            _,i,uid,values = item[:4]
            self.location = f'实例 UID {uid}'
            expect(0 <= i < len(self.objects),f'无效对象索引 {i}')
            self.locations[i].append(uid)
            expect(len(self.objects[i][3])==len(values),f'{self.names[i]} 的变量数量与实例不符，UID {uid}')
            for sid,raw in zip(self.objects[i][3],values):
                if isinstance(raw[0],str):
                    self.type_for(sid,'string')
                elif isinstance(raw[0],bool):
                    self.type_for(sid,'boolean')
                if len(raw)>1 and isinstance(raw[1],str) and raw[1]:
                    self.source_var_names.setdefault(sid,raw[1])

    def assign_variables(self):
        self.location = '变量声明'
        # A family variable's name must not collide with a second family on any shared member.
        occupied = defaultdict(set)
        order = sorted(range(len(self.objects)),key=lambda i: not self.objects[i][2])
        for i in order:
            o = self.objects[i]
            targets = [i]+self.families.get(i,[])
            used = set().union(*(occupied[m] for m in targets))
            for index,sid in enumerate(o[3]):
                if sid in self.vnames:
                    continue
                ref_name,ref_type = self.ref_vars.get(sid,(None,None))
                if sid in self.source_var_names:
                    name,source = self.source_var_names[sid],'export'
                elif ref_name:
                    name,source = ref_name,'reference_sid'
                else:
                    name,source = f'V{i}_{index:02}','index'
                name = identifier(name, f'V{i}_{index:02}',used)
                self.vnames[sid],self.var_sources[sid] = name,source
                for target in targets:
                    occupied[target].add(name.casefold())
                self.vtypes.setdefault(sid,ref_type if ref_type in ('boolean','number','string') else 'number')
        self.stats['variable_declarations'] = len(self.vnames)
        self.stats['inferred_variable_names'] = sum(s=='index' for s in self.var_sources.values())
        self.stats['inferred_object_names'] = sum(s not in ('export','reference_sid') for s in self.name_sources.values())

    def image(self,raw):
        name = relative(raw)
        if raw in self.images:
            return
        for candidate in [name,'images/'+name, str(self.p[8] or '').strip('/')+'/'+name]:
            path = self.files.get(candidate.casefold())
            if path:
                self.images[raw] = path
                return
        self.block('缺少图片 '+name)

    def assets(self):
        self.location = '项目文件'
        used = set(self.images.values())
        copies = download_copies(self.files,self.data,self.p)
        if copies:
            self.stats['duplicate_downloads'] = len(copies)
        for key, file in sorted(self.files.items()):
            if file == self.data or file in used or key in EXCLUDE or key in copies:
                continue
            filename = file.name.casefold()
            ext = file.suffix.lower()
            parts = PurePosixPath(key).parts
            if not (len(parts)==1 or parts[0] in ('sounds','music','media','files','icons','audio','fonts','video','videos','data','assets')
                    or key in self.file_params or filename in self.file_params or (self.p[8] and key.startswith(self.p[8].casefold()))):
                continue
            if ext in AUDIO:
                folder = 'music' if ('music' in parts[:-1] or file.stem.casefold() in self.music) else 'sounds'
            elif ext in IMAGE and (parts[0]=='icons' or re.fullmatch(r'(?:icon-\d+|loading-logo)\.png',filename)):
                folder = 'icons'
            elif ext in EXTERNAL or ext in IMAGE or (filename in self.file_params and ext not in ('.exe','.dll','.js','.bat','.cmd','.ps1')):
                folder = 'files'
            else:
                continue
            if filename in self.asset_names:
                prev = self.asset_names[filename]
                if folder == 'icons' and self.filemap[prev] == 'icons':
                    if prev.read_bytes() != file.read_bytes():
                        self.warn(f'同名图标 {filename} 优先使用 icons 目录中的版本。')
                    if parts[0] == 'icons':
                        del self.filemap[prev]
                        self.asset_names[filename], self.filemap[file] = file, folder
                    continue
                if prev.read_bytes() != file.read_bytes():
                    self.block(f'源文件重名且内容不同 {prev.relative_to(self.root)} 与 {file.relative_to(self.root)}，请先区分文件名。')
                continue
            self.filemap[file] = folder
            self.asset_names[filename] = file
            if len(parts) > 1 and parts[0] not in ('icons','media','music','sounds','files','audio'):
                self.warn(f'文件 {key} 已放在 Files 根目录，请核对运行时引用路径。')
        audio_stems = {f.stem.casefold() for f,group in self.filemap.items() if group in ('music','sounds')}
        for name in sorted((self.music | self.sounds)-audio_stems):
            self.warn(f'未找到名称为 {name} 的音频，保留事件引用。')
        for name in sorted(self.file_params):
            if PurePosixPath(name).name not in self.asset_names:
                self.warn(f'事件引用的文件未找到 {name}')
        for category in ('music','sounds','icons','files'):
            self.stats[category] = sum(v==category for v in self.filemap.values())
