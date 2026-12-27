"""Create editor XML, PNGs and project resources from a resolved C2 model."""
from __future__ import annotations
import csv
import hashlib
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image
from model import Model
from events import as_text, sub
from reader import RecoveryError, expect


def property_key(name):
    key = re.sub('[^a-z0-9_-]', '', name.lower().replace(' ', '-'))
    expect(key and re.match('[a-z_]',key), f'不能生成 XML 属性名 {name!r}。请核对组件映射。')
    return key


def save_xml(path, node):
    path.parent.mkdir(exist_ok=True, parents=True)
    expect(not path.exists(), f'项目文件重名 {path.name}')
    ET.indent(node,space='    ')
    data = ET.tostring(node,encoding='utf-8',xml_declaration=True).replace(b'\r',b'&#13;')
    try:
        ET.fromstring(data)
    except ET.ParseError as e:
        raise RecoveryError(f'{path.name} XML 无效，{e}') from e
    path.write_bytes(data+b'\n')


def table(path, columns, rows):
    with path.open('w', encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        for row in rows:
            writer.writerow(["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v for v in row])


def tilemap_values(width,height,raw):
    limit = width*height
    expect(0 < limit <= 16000000, f'无效或过大的 Tilemap 尺寸 {width} × {height}')
    result = []
    for token in raw.split(','):
        match = re.fullmatch(r'(?:(\d+)x)?(-?\d+)([hvd]*)',token.strip())
        expect(match,f'无法解析 Tilemap 单元 {token[:64]}')
        count, tile, flags = match.groups()
        n, tile = int(count or 1), int(tile)
        expect(0<n<=limit-len(result), 'Tilemap 数据量超出地图尺寸。')
        if tile != -1:
            for key, bit in (('h',31),('v',30),('d',29)):
                if key in flags:
                    tile |= 1<<bit
            if tile>=2**31:
                tile -= 2**32
        result.extend([str(tile)]*n)
    expect(len(result) == limit, f'Tilemap 应有 {limit} 个单元，实际 {len(result)} 个。')
    return ','.join(result)


class Project(Model):
    def settings(self, root):
        p = self.p
        token = hashlib.sha256(self.data.read_bytes()).hexdigest()[:12]
        for key, value in [('name',self.title),('description','Recovered from a Construct 2 HTML5 export'),
                           ('version',self.option(16,'1.0.0.0') or '1.0.0.0'), ('author',''),('author-email',''),
                           ('author-website',''),('app-id','local.recovered.g'+token),('unique-id','r'+token),
                           ('saved-with-version',28000)]:
            sub(root,key,value)
        for kind in ('plugin','behavior','effect'):
            entries = sub(root, 'used-'+kind+'s')
            for key in self.components[kind+'s']:
                spec = self.db[kind+'s'][key]
                item = sub(entries,kind,spec.get('name',key),id=self.component_ids.get((kind+'s',key),key),author=spec.get('author',''))
                if kind!='effect':
                    item.set('version',str(spec.get('version','1.0')))
        sub(sub(root,'configurations'),'configuration',name='HTML5',**{'exporter-id':'html5','exporter-descname':'HTML5'})
        size = sub(root,'window-size')
        sub(size,'width',p[10]); sub(size,'height',p[11]); sub(root,'pixel-rounding',p[9])
        sub(root,'preview-effects',1)
        if p[1]:
            sub(root,'first-layout',p[1])
        sub(root,'use-loader-layout',self.option(18,False))
        cs = sub(root,'configuration-settings')
        def select(i, choices, default=0):
            index = self.option(i,default)
            if not isinstance(index,int) or not 0 <= index < len(choices):
                self.warn(f'配置下标 {i} 的值 {index} 未知，使用默认值。')
                index = default
            return choices[index]
        def yes(i,default=True):
            return 'Yes' if self.option(i,default) else 'No'
        settings = {
            'Clear background':yes(15),
            'Downscaling':select(24,['Low quality','Medium quality','High quality'],1),
            'Enable WebGL':'On' if self.option(13,True) else 'Off',
            'Fullscreen in browser':select(12,['Off','Crop','Scale inner','Scale outer','Letterbox scale','Letterbox integer scale'],4),
            'Fullscreen scaling':select(23,['Low quality','High quality'],1),
            'Loader style':select(19,['Progress bar & logo','Progress bar only','Percentage text','Nothing (not recommended)','Construct 2 splash']),
            'Orientations':select(20,['Any','Portrait','Landscape']),
            'Pause on unfocus':yes(22,False),'Preload sounds':yes(25,False),'Preview browser':'(default)',
            'Sampling':'Linear' if self.option(14,True) else 'Point','Use high-DPI display':yes(17)}
        for name,value in settings.items():
            sub(cs,'prop',value,name=name)

    def properties(self,parent,category,ident,values):
        values = list(values or [])
        specs = self.db[category][ident].get('props',[])
        expected = sum(p[0]!=7 for p in specs)
        if ident=='Audio' and expected==9 and len(values) in (9,10,11):
            # Older SDKs put speed-of-sound and Doppler after the six positioning fields.
            # Check the panning/distance enums and listener height before realigning the prefix.
            prefix = len(values)-8
            if (values[prefix] in (0,1) and values[prefix+1] in (0,1,2) and
                    isinstance(values[prefix+2],(int,float)) and abs(values[prefix+2])>2 and
                    isinstance(values[-2],(int,float)) and values[-2]>2):
                self.warn(f'旧版 Audio 已补齐缺少的默认选项。当前映射不含音速 {values[-2]} 和多普勒系数 {values[-1]}，请核对定位音频。')
                values = values[:prefix] + [0]*(3-prefix) + values[prefix:-2]
        if ident=='Spritefont2' and len(values)==13 and expected==12:
            expect(values[4]==values[5],f'{self.location} 字体横纵缩放不同，需提供带双轴缩放的 Spritefont2 映射。')
            values.pop(5)
        if len(values)>expected:
            raise RecoveryError(f'{self.location} {ident} 有 {len(values)} 个属性，映射只定义 {expected} 个。请提供匹配版本的映射。')
        if len(values)<expected:
            self.warn(f'{ident} 的导出属性有 {len(values)} 项，映射有 {expected} 项。缺少的尾项由编辑器取默认值，请核对插件版本。')
        if not values:
            return
        target, index = sub(parent,'properties'),0
        for entry in specs:
            kind, name = entry[:2]
            key = property_key(name)
            if kind==7:
                sub(target,key)
                continue
            if index==len(values):
                break
            value = values[index]
            index += 1
            if kind==5:
                if isinstance(value,int) and 0<=value<len(entry[2]):
                    value = entry[2][value]
                else:
                    expect(value in entry[2], f'{self.location} {ident}.{name} 枚举值 {value!r} 不在映射中。')
            if kind==3 and isinstance(value,int):
                value = ','.join(str((value>>shift)&255) for shift in (0,8,16))
            elif kind==3 and isinstance(value,str) and value.startswith('rgb(') and value.endswith(')'):
                value = value[4:-1].replace(' ','')
            sub(target,key,value)

    def effect(self,parent,key,name,values):
        params = sub(sub(parent,'effect-instance',type=name),'parameters')
        labels = self.db['effects'][key].get('params',[])
        expect(len(labels)==len(values), f'{self.location} 效果 {key} 的参数数量与映射不符。')
        for label, value in zip(labels,values):
            sub(params,property_key(label),value)

    def effect_types(self,parent,rows):
        group = sub(parent,'effects')
        for key,name,*args in rows:
            node = sub(group,'effect-type',name=name)
            sub(node,'effect',id=key)
            if args:
                self.effect(node,key,name,args[0])

    def instance(self,parent,row):
        world,i,uid,vs,bs,props = row[:6]
        obj = self.objects[i]
        self.location = f'{self.names[i]} UID {uid}'
        node = sub(parent,'instance',type=self.names[i],uid=uid)
        self.properties(node,'plugins',self.ref(obj[1]),props)
        if vs:
            variables = sub(node,'instance-variables')
            for sid,value in zip(obj[3],vs,strict=True):
                val = value[0]
                if self.vtypes[sid]=='boolean':
                    expect(val in (0,1),f'{self.location} 布尔变量 {sid} 值无效 {val}')
                    val = 'true' if val else 'false'
                sub(variables,self.vnames[sid],val)
        behaviors = self.combined(i,8)
        expect(len(behaviors)==len(bs), f'{self.location} 行为数量与定义不符。')
        if bs:
            group = sub(node,'behavior-instances')
            for (name,idx,*_),values in zip(behaviors,bs):
                self.properties(sub(group,'behavior-instance',type=name),'behaviors',self.ref(idx),values)
        if not world:
            return
        if len(world)>12 and world[12]:
            group = sub(node,'effect-instances')
            fx = self.combined(i,12)
            expect(len(fx)==len(world[12]), f'{self.location} 效果数量与定义不符。')
            for (key,name,*_),values in zip(fx,world[12]):
                self.effect(group,key,name,values)
        sub(node,'blend-mode',world[10]); sub(node,'effect-fallback',world[11])
        coords = sub(node,'world')
        for key,index in zip('x y z width height depth hotspotX hotspotY angle opacity'.split(),[0,1,2,3,4,5,8,9,6,7]):
            sub(coords,key,world[index])
        if len(world)>13 and world[13]:
            width,height,raw = world[13][:3]
            tm = sub(node,'tilemap-data')
            for label,val in [('width',width),('height',height),('max-width',width),('max-height',height),
                              ('data',tilemap_values(width,height,raw))]:
                sub(tm,label,val)

    def layout(self,row):
        self.location = row[0]
        root = ET.Element('c2layout')
        sub(root,'name',row[0]);sub(root,'sid',row[5]);sub(root,'event-sheet',row[4] or '')
        size = sub(root,'size'); sub(size,'width',row[1]);sub(size,'height',row[2])
        margin = sub(root,'margins');sub(margin,'horizontal',500);sub(margin,'vertical',500)
        sub(root,'unbounded-scrolling',row[3])
        layers = sub(root,'layers')
        for layer in row[6]:
            node = sub(layers,'layer',name=layer[0],sid=layer[2])
            sub(node,'initially-visible',layer[3]); sub(node,'background-color',','.join(map(str,layer[4])))
            sub(node,'transparent',layer[5]);para = sub(node,'parallax')
            sub(para,'x',layer[6]);sub(para,'y',layer[7])
            for key,index in [('zoom-rate',11),('opacity',8),('force-own-texture',9),('use-render-cells',10),('blend-mode',12),('effect-fallback',13)]:
                sub(node,key,layer[index])
            owner = sub(node,'instances')
            for inst in layer[14]:
                self.instance(owner,inst)
            self.effect_types(node,layer[15])
        nonworld = sub(root,'nonworld-instances')
        for inst in row[7]:
            self.instance(nonworld,inst)
        self.effect_types(root,row[8])
        return root

    def write_object(self,parent,i,o):
        name,plugin = self.names[i],self.ref(o[1])
        self.location = name
        node = sub(parent, 'family' if o[2] else 'object-type',name=name,sid=o[11])
        if o[2]:
            node.set('plugin-id',plugin)
            members = sub(node,'members')
            for member in self.families.get(i,[]):
                sub(members,'member',self.names[member])
        else:
            sub(node,'plugin',id=plugin)
            if o[9]:
                node.set('global','1')
        inherited = {s for owner in self.parents[i] for s in self.objects[owner][3]}
        own = [s for s in o[3] if s not in inherited]
        if own:
            group = sub(node,'instance-variables')
            for sid in own:
                sub(group,'instance-variable',name=self.vnames[sid],type=self.vtypes[sid],sid=sid)
        if o[8]:
            group = sub(node,'behaviors')
            for bname,index,sid,*_ in o[8]:
                sub(sub(group,'behavior-type',name=bname,sid=sid),'behavior',id=self.component_ids.get(('behaviors',self.ref(index)),self.ref(index)))
        if o[12]:
            self.effect_types(node,o[12])
        for row in self.option(28,[]):
            if i in row:
                group = sub(node,'container')
                for j in row:
                    sub(group,'type',self.names[j])
        if o[6]:
            sub(node,'texture')
            dest = self.target/'Textures'/(name+'.png')
            with Image.open(self.images[o[6][0]]) as image:
                if image.format=='PNG':
                    image.verify()
                    shutil.copyfile(self.images[o[6][0]],dest)
                else:
                    image.convert('RGBA').save(dest,compress_level=3)
        if plugin=='Tilemap' and not o[2]:
            sub(node,'tiles')
            if o[13] and any(o[13]):
                self.warn(f'{name} 带有自定义图块碰撞数据。已另存 TilePolygons.json，需在编辑器核对。')
        if not o[7]:
            return
        group = sub(node,'animation-folder')
        current = None
        image = None
        for anim in o[7]:
            aname,speed,loop,repeat,to,pingpong,sid,frames = anim[:8]
            dest = self.target/'Animations'/name/aname
            dest.mkdir(parents=True,exist_ok=False)
            an = sub(group,'animation',name=aname,speed=speed,loop=loop,repeatcount=repeat,repeatto=to,
                     pingpong=pingpong,sid=sid,framecount=len(frames))
            for frame_index, entry in enumerate(frames):
                file,_,left,top,width,height,duration,hx,hy,points,poly = entry[:11]
                node = sub(an,'frame',duration=duration,hotspotX=hx,hotspotY=hy)
                for label,px,py in points or []:
                    sub(node,'image-point',name=label,x=px,y=py)
                if poly:
                    expect(len(poly)%2==0,f'{name} 碰撞点不完整。')
                    cp = sub(node,'collision-poly')
                    for x,y in zip(poly[::2],poly[1::2]):
                        sub(cp,'point',x=x+hx,y=y+hy)
                if file != current:
                    if image is not None:
                        image.close()
                    current = file
                    with Image.open(self.images[file]) as src:
                        image = src.convert('RGBA')
                if width==0 and height==0:
                    left,top,width,height = 0,0,*image.size
                expect(left>=0 and top>=0 and width>0 and height>0 and left+width<=image.width and top+height<=image.height,
                       f'图片裁切越界 {file}，对象 {name}，动画 {aname}，帧 {frame_index}')
                image.crop((left,top,left+width,top+height)).save(dest/f'{frame_index:03}.png',compress_level=3)
        if image is not None:
            image.close()

    def write_resources(self,root):
        groups = {k:sub(root,k+'-folder') for k in ('sounds','music','files')}
        if 'icons' in self.filemap.values():
            groups['icons'] = sub(groups['files'],'file-folder',name='Icons')
        folder = self.target/'Files'
        for src,category in self.filemap.items():
            sub(groups[category],'file',name=src.name)
            shutil.copyfile(src,folder/src.name)
        if 'icon-114.png' not in self.asset_names and 'icon-256.png' in self.asset_names and 'icons' in groups:
            sub(groups['icons'],'file',name='icon-114.png')
            with Image.open(self.asset_names['icon-256.png']) as img:
                img.resize((114,114),Image.Resampling.LANCZOS).save(folder/'icon-114.png')
            self.warn('已用 256 像素图标补齐编辑器所需的 114 像素图标。')

    def project(self):
        root = ET.Element('c2project')
        self.settings(root)
        objs,families = sub(root,'object-folder'),sub(root,'families')
        for index,o in enumerate(self.objects):
            self.write_object(families if o[2] else objs,index,o)
        for folder,kind,entries in [('layout-folder','layout',self.layouts),('event-folder','event-sheet',self.sheets)]:
            group = sub(root,folder)
            for row in entries:
                sub(group,kind,row[0]+'.xml')
        group = sub(root,'global-instances')
        uid = max(self.option(21,0), max((i[2] for i in self.instances),default=-1)+1)
        for i,o in enumerate(self.objects):
            if len(o)>14:
                self.location = self.names[i]
                node = sub(group,'global-instance',type=self.names[i],uid=uid)
                self.properties(node,'plugins',self.ref(o[1]),o[14]);uid+=1
        self.write_resources(root)
        return root

    def write(self,stage,log):
        self.target = stage/self.slug
        for folder in ('Layouts','Event sheets','Textures','Files'):
            (self.target/folder).mkdir(parents=True,exist_ok=True)
        log('正在生成布局和事件表…')
        for row in self.layouts:
            save_xml(self.target/'Layouts'/(row[0]+'.xml'),self.layout(row))
        for row in self.sheets:
            save_xml(self.target/'Event sheets'/(row[0]+'.xml'),self.sheet(row))
        log(f'正在还原 {self.frames} 帧动画、{self.textures} 张纹理，整理音频和外部文件…')
        path = self.target/(self.slug+'.caproj')
        save_xml(path,self.project())
        table(stage/'Objects.csv',['Index','Export','SID','Object','Naming','Plugin','Family','Instances'],
              ([i,o[0],o[11],self.names[i],self.name_sources[i],self.ref(o[1]),o[2],len(self.locations[i])+int(len(o)>14)] for i,o in enumerate(self.objects)))
        table(stage/'Variables.csv',['Object','Index','SID','Name','Naming','Type'],
              ([self.names[i],j,sid,self.vnames[sid],self.var_sources[sid],self.vtypes[sid]]
               for i,o in enumerate(self.objects) for j,sid in enumerate(o[3])))
        return path
