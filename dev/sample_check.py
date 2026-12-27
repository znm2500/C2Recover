"""Independent round-trip fixture derived in memory from the user's local SDK sample.
Only the resulting temporary HTML5 model and assets are passed to the executable.
"""
import json, re, sys, zipfile, tempfile, subprocess, shutil
from pathlib import Path
import xml.etree.ElementTree as ET
from PIL import Image
import io

base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/'tests'))
from examples import project,layer,obj,block,act,cnd,save


def test(sample,exe):
    with tempfile.TemporaryDirectory(prefix='check_c2_') as temp, zipfile.ZipFile(sample) as archive:
        work=Path(temp);folder=work/'export'; folder.mkdir()
        xml=ET.fromstring(archive.read('New project.caproj'))
        layout=ET.fromstring(archive.read('Layouts/Layout 1.xml'))
        sheet=ET.fromstring(archive.read('Event sheets/Event sheet 1.xml'))
        for file in archive.namelist():
            if file.startswith('Files/') and file.endswith('.png'):
                (folder/'icons').mkdir(exist_ok=True)
                (folder/'icons'/Path(file).name).write_bytes(archive.read(file))
        (folder/'ground.png').write_bytes(archive.read('Textures/TiledBackground.png'))
        (folder/'piece.png').write_bytes(archive.read('Animations/Sprite/Default/000.png'))
        refs=['cr.plugins_.Touch','cr.plugins_.Text','cr.plugins_.TiledBg','cr.plugins_.Sprite',
              'cr.plugins_.Touch.prototype.cnds.OnTouchStart','cr.plugins_.Touch.prototype.cnds.OnTouchEnd',
              'cr.system_object.prototype.cnds.CompareVar','cr.system_object.prototype.cnds.EveryTick',
              'cr.system_object.prototype.acts.SetVar','cr.system_object.prototype.acts.Scroll',
              'cr.plugins_.Text.prototype.acts.SetText','cr.plugins_.Touch.prototype.exps.X',
              'cr.plugins_.Touch.prototype.exps.Y','cr.plugins_.Touch.prototype.exps.TouchID',
              'cr.system_object.prototype.exps.scrollx','cr.system_object.prototype.exps.scrolly',
              'cr.system_object.prototype.exps.layerscale']
        objects=[];names=[]
        for n in xml.iter('object-type'):
            key=n.get('name');names.append(key);pid=n.find('plugin').get('id')
            o=obj(key,refs.index('cr.plugins_.'+pid),int(n.get('sid')))
            if pid=='Touch':o.append([1])
            if pid=='TiledBg':o[6]=['ground.png',0,0]
            if pid=='Sprite':
                a=n.find('.//animation'); frame=a.find('frame'); poly=[]
                for point in frame.findall('collision-poly/point'):
                    poly.extend([float(point.get('x'))-0.5,float(point.get('y'))-0.5])
                o[7]=[['Default',5,False,1,0,False,int(a.get('sid')),[['piece.png',0,0,0,0,0,1,0.5,0.5,[],poly,0]]]]
            objects.append(o)
        layers=[]
        for j,n in enumerate(layout.iter('layer')):
            insts=[]
            for v in n.iter('instance'):
                kind=v.get('type');w=v.find('world')
                pos=[float(w.findtext(k)) for k in 'x y z width height depth angle opacity hotspotX hotspotY'.split()]+[0,0,[]]
                props={'TiledBackground':[0,0],'Sprite':[0,'Default',0,1],'Text':['Text',0,'Arial,-16',65535,0,0,0,0,0]}
                insts.append([pos,names.index(kind),int(v.get('uid')),[],[],props[kind]])
            row=layer(n.get('name'),j,int(n.get('sid')),insts)
            row[4]=[255,255,255];row[6:8]=[float(n.findtext('parallax/'+key)) for key in ('x','y')]
            layers.append(row)
        l=['Layout 1',640,480,True,'Event sheet 1',int(layout.findtext('sid')),layers,[],[]]
        items=[[1,v.get('name'),0,int(v.text),False,False,int(v.get('sid')),False] for v in sheet.iter('variable')]
        tid=names.index('Touch'); touchid=[20,tid,13,False,None]
        def position(j):return [20,tid,11+j,False,None,[[2,'UI']]]
        def scroll(j):return [5,[19,14+j],[7,[5,position(j),[23,'TouchLast'+'XY'[j]]],[19,16,[[2,'Main']]]]]
        def val(s):
            if s=='-1':return [0,-1]
            if s=='Touch.TouchID':return touchid
            if s.startswith('Touch.'):return position(0 if s[6]=='X' else 1)
            raise ValueError(s)
        for b in sheet.iter('event-block'):
            cs=[];acts=[]
            for c in b.findall('conditions/condition'):
                sig=int(c.get('id'));sid=int(c.get('sid'));p=[n.text for n in c.findall('param')]
                if c.get('type')=='Touch':cs.append(cnd(tid,4+sig,sid))
                elif sig==-14:cs.append(cnd(-1,6,sid,[[11,p[0]],[8,int(p[1])],[7,val(p[2])]]))
                else:cs.append(cnd(-1,7,sid))
            for a in b.findall('actions/action'):
                sig=int(a.get('id'));sid=int(a.get('sid'));p=[n.text for n in a.findall('param')]
                if sig==-9:acts.append(act(-1,8,sid,[[11,p[0]],[7,val(p[1])]]))
                elif sig==-7:acts.append(act(-1,9,sid,[[0,scroll(0)],[0,scroll(1)]]))
                elif sig==0:acts.append(act(names.index('Text'),10,sid,[[7,[10,[2,p[0].split('"')[1]],[23,'TouchPanID']]]]))
            items.append(block(int(b.get('sid')),cs,acts))
        model=project('Independent','Layout 1',[[i,i==0,i!=0,False,False,False,False,False,False,False] for i in range(4)],objects,[l],[['Event sheet 1',items]])
        model['project'][10:12]=[640,480]
        save(folder,model,refs)
        alone=work/'ConstructRecover.exe';shutil.copyfile(exe,alone)
        result=subprocess.run([alone,'--quiet',folder,'--zip'],cwd=work,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise RuntimeError(next(work.rglob('恢复报告.txt')).read_text('utf-8-sig'))
        with zipfile.ZipFile(next(work.rglob('*.capx'))) as restored:
            saved=ET.fromstring(restored.read('Event sheets/Event sheet 1.xml'))
            norm=lambda s:re.sub(r'[()\s]','',s or '').casefold()
            def ace(t):return [(e.tag,e.get('sid'),e.get('id'),e.get('type'),[(p.get('id'),norm(p.text)) for p in e.findall('param')]) for e in t.iter() if e.tag in ('action','condition')]
            assert ace(saved)==ace(sheet),(ace(saved),ace(sheet))
            new=ET.fromstring(restored.read('Layouts/Layout 1.xml'))
            def props(t):return [(v.get('uid'),v.get('type'),[(p.tag,p.text) for p in v.find('properties')]) for v in t.iter('instance')]
            assert props(new)==props(layout),(props(new),props(layout))
            for name in ['Animations/Sprite/Default/000.png','Textures/TiledBackground.png']:
                with Image.open(io.BytesIO(archive.read(name))) as a, Image.open(io.BytesIO(restored.read(name))) as b:
                    assert a.size==b.size and a.convert('RGBA').tobytes()==b.convert('RGBA').tobytes()
            print('SDK sample fixture OK',len(ace(saved)), 'condition/action records,',len(props(new)),'instances, two image pixel comparisons')


if __name__=='__main__':test(Path(sys.argv[1]),base/'ConstructRecover.exe')
