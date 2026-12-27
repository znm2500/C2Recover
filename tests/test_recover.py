"""Regression tests. Run from ConstructRecover with python -B -m unittest discover -s tests."""
import copy, io, json, os, sys, tempfile, unittest, zipfile, xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image
from examples import banner, orbital, tile_demo, pack
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from recover_app import Options, process
from reader import *
from project import tilemap_values
import c2_check


class Cases(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.out=self.base/'result area'

    def recover(self,path,ok=True,**opts):
        r=process(Options(path,self.out,**opts),lambda msg:None)
        self.assertEqual(ok,r.ok,r.text)
        self.assertTrue((r.folder/'恢复报告.txt').is_file())
        self.assertEqual(json.loads((r.folder/'report.json').read_text('utf-8')),r.report)
        if not r.ok:
            self.assertFalse(list(r.folder.rglob('*.caproj')))
            self.assertFalse(list(r.folder.rglob('*.capx')))
            self.assertTrue(r.report['errors'])
        return r

    def mutate(self,src,fn):
        f=src/'data.js'
        d=json.loads(read_text(f));fn(d['project']);f.write_text(json.dumps(d),encoding='utf-8')

    def test_unicode_external_table_and_wrapped_json(self):
        src=banner(self.base/'中文 空格',wrapped=True)
        r=self.recover(src/'data.js',archive=True)
        self.assertEqual(r.report['reference_table'],'objrefs.js')
        with zipfile.ZipFile(r.folder/r.report['capx']) as z:
            self.assertEqual(set(z.namelist()),{'青空 Demo.caproj','Layouts/Intro.xml','Event sheets/Welcome.xml'})
            self.assertEqual(ET.fromstring(z.read('Layouts/Intro.xml')).findtext('.//color'),'52,159,215')
            e=ET.fromstring(z.read('Event sheets/Welcome.xml'))
            self.assertEqual(e.findtext('.//action/param'),'uppercase(caption)')
            self.assertEqual(e.findtext('.//variable'),'Say "Hello"')
        with zipfile.ZipFile(r.folder/r.report['zip']) as z:
            self.assertIsNone(z.testzip());self.assertIn('恢复报告.txt',z.namelist())
            self.assertFalse([n for n in z.namelist() if n.endswith(('.exe','.capx','.py','SKILL.md'))])

    def test_multiple_objects_families_events_and_frames(self):
        src=orbital(self.base/'game'/'www')
        originals={p:p.read_bytes() for p in src.rglob('*') if p.is_file()}
        r=self.recover(src.parent,archive=True)
        r2=self.recover(pack(src,self.base/'输入.zip'),archive=True)
        self.assertEqual(r.report['validation'],r2.report['validation'])
        self.assertEqual(r.report['guards'],{'glide':1})
        self.assertTrue(all(f.read_bytes()==b for f,b in originals.items()))
        self.assertEqual(r.report['validation']['values_matched'],4)
        self.assertEqual(r.report['validation']['event_variables_matched'],1)
        self.assertEqual(r.report['validation']['additional_sids'],[])
        p=r.folder/'Orbit Demo'; xml=ET.parse(p/'Orbit Demo.caproj'); layout=ET.parse(p/'Layouts/Room A.xml')
        self.assertEqual(xml.findtext('.//family/members/member'),'Orb')
        self.assertEqual(layout.findtext('.//Score'),'11')
        self.assertEqual(layout.findtext('.//Enabled'),'true')
        self.assertEqual(layout.findtext('.//Label'),'north')
        self.assertEqual(layout.findtext('.//behavior-instance/properties/directions'),'8 directions')
        self.assertEqual(xml.find('.//instance-variable[@sid="882"]').get('type'),'string')
        self.assertEqual(xml.find('.//family//instance-variable').get('name'),'Score')
        self.assertEqual(ET.parse(p/'Event sheets/Main.xml').find('.//action[@sid="903"]').get('id'),'3')
        self.assertEqual(ET.parse(p/'Event sheets/Main.xml').findtext('.//action[@sid="914"]/param'),'Room B')
        self.assertEqual(ET.parse(p/'Event sheets/Rules.xml').findtext('.//action[@sid="911"]/param[@id="1"]'),'("Hi ""there""" & newline & "Next")')
        self.assertIn('Function.ParamCount', (p/'Event sheets/Rules.xml').read_text(encoding='utf-8'))
        with Image.open(p/'Animations/Orb/Default/001.png') as img:
            self.assertEqual(img.size,(16,16));self.assertEqual(img.getpixel((8,8)),(90,228,194,255))
        with Image.open(p/'Animations/Gate/Default/000.png') as img:
            self.assertEqual(img.size,(7,5));self.assertEqual(img.format,'PNG')
        with zipfile.ZipFile(r.folder/r.report['capx']) as a, zipfile.ZipFile(r2.folder/r2.report['capx']) as b:
            self.assertEqual(a.namelist(),b.namelist())
            for name in a.namelist():self.assertEqual(a.read(name),b.read(name))
        with c2_check.project_files(r.folder/r.report['zip']) as (name,read):
            self.assertEqual(c2_check.check(name,read,src/'data.js')[0],r.report['validation'])

    def test_guard_opt_out_and_non_overwrite(self):
        src=orbital(self.base/'game');r=self.recover(src,guards=False,capx=False)
        p=r.folder/'Orbit Demo/Event sheets/Rules.xml'
        self.assertNotIn('ParamCount',p.read_text('utf-8'))
        p.write_text('unsaved user work',encoding='utf-8')
        r2=self.recover(src,guards=False,capx=False)
        self.assertNotEqual(r.folder,r2.folder)
        self.assertEqual(p.read_text('utf-8'),'unsaved user work')
        self.assertFalse(list(r.folder.glob('*.capx')))

    def test_map_data(self):
        r=self.recover(tile_demo(self.base/'map'))
        xml=ET.parse(r.folder/'Tile Test/Layouts/Map.xml')
        self.assertEqual(xml.findtext('.//tilemap-data/data'),'0,0,1,-1,-1,-2147483647')
        with self.assertRaises(RecoveryError):tilemap_values(1,1,'100000000x1')

    def test_inspect_without_build(self):
        src=banner(self.base/'demo');r=self.recover(src,inspect=True)
        self.assertEqual(r.report['status'],'inspect');self.assertFalse(list(r.folder.rglob('*.caproj')))
        self.assertEqual(r.report['source_events']['actions'],1)

    def test_reference_from_capx(self):
        src=banner(self.base/'demo');a=self.recover(src)
        self.mutate(src,lambda p:p[3][0].__setitem__(0,'t0'))
        b=self.recover(src,reference=a.folder/a.report['capx'])
        self.assertEqual(ET.parse(b.folder/b.report['project']).find('.//object-type').get('name'),'Banner')

    def test_missing_image_and_crop_bounds(self):
        src=orbital(self.base/'bad')
        self.mutate(src,lambda p:p[3][0][7][0][7][0].__setitem__(4,9999))
        self.assertIn('裁切越界',self.recover(src,False).text)
        (src/'images/gate.jpg').unlink()
        self.assertIn('gate.jpg',self.recover(src,False).text)

    def test_no_table_then_json_override(self):
        src=banner(self.base/'renamed'); orig=self.recover(src)
        (src/'objrefs.js').write_text('function a(){return [aa,ab,ac,ad]}',encoding='utf-8')
        failed=self.recover(src,False)
        self.assertIn('引用表',failed.text)
        needed=json.loads(read_text(failed.folder/'references-needed.json'))
        self.assertEqual([row['kind'] for row in needed['usage']],['plugin','condition','action','expression'])
        self.assertEqual(len(needed['refs']),4)
        r=self.recover(src,refs=orig.folder/'references.json')
        self.assertEqual(r.report['validation'],orig.report['validation'])

    def test_static_addon_import_and_reuse(self):
        src=banner(self.base/'addon');refs=src/'objrefs.js'
        refs.write_text(read_text(refs).replace('Text"','MyLabel"').replace('Text.prototype','MyLabel.prototype'),encoding='utf-8')
        code='''function GetPluginSettings() {return {"name":"My Label","id":"MyLabel","author":"Local","version":"1.0","type":"world"};}
        // AddAction(123, 0, "Not a declaration", "A", "", "", "SetText");
        AddAnyTypeParam("Label", "");AddAction(71, 0, "Set label", "A", "", "", "SetText");ACESDone();
        var property_list = [new cr.Property(ept_text,"Text",""),new cr.Property(ept_combo,"Visibility","Visible","","Visible|Invisible"),
          new cr.Property(ept_font,"Font",""),new cr.Property(ept_color,"Color",0),new cr.Property(ept_integer,"Horizontal",0),
          new cr.Property(ept_integer,"Vertical",0),new cr.Property(ept_integer,"Hotspot",0),new cr.Property(ept_integer,"Wrap",0),new cr.Property(ept_float,"Spacing",0)];
        throw Error("This file must not run.");'''
        addon=self.base/'custom.c2addon'
        with zipfile.ZipFile(addon,'w') as z:
            z.writestr('files/MyLabel/edittime.js',code)
            z.writestr('files/MyLabel/runtime.js','throw Error("do not run");')
        r=self.recover(src,addons=addon)
        self.assertEqual(ET.parse(r.folder/'青空 Demo/Event sheets/Welcome.xml').find('.//action').get('id'),'71')
        self.assertIn('MyLabel',r.report['requires_addons']['plugins'])
        b=self.recover(src,mapping=r.folder/'addon-mapping.json')
        self.assertEqual(r.report['validation'],b.report['validation'])

    def test_separate_data_json_and_bracket_refs(self):
        src=banner(self.base/'json')
        (src/'data.js').rename(src/'data.json')
        refs=src/'objrefs.js'
        refs.write_text(read_text(refs).replace('cr.getObjectRefTable','api["getObjectRefTable"]').replace('cr.', 'api.').replace('return [','return [/* comment */').replace('Text.prototype.acts.SetText','Text["prototype"]["acts"]["SetText"]'),encoding='utf-8')
        r=self.recover(src/'data.json')
        self.assertEqual(r.report['source_events']['actions'],1)

    def test_unknown_reference_index(self):
        src=banner(self.base/'unknown')
        self.mutate(src,lambda p:p[6][0][1][1][6][0].__setitem__(1,103))
        self.assertIn('103',self.recover(src,False).text)

    def test_missing_external_resource_report(self):
        src=banner(self.base/'external')
        self.mutate(src,lambda p:p[6][0][1][1][6][0].__setitem__(5,[[12,'missing.csv']]))
        r=self.recover(src,inspect=True)
        self.assertIn('missing.csv',r.text)

    def test_ambiguous_export_directory(self):
        banner(self.base/'root'/'a');orbital(self.base/'root'/'b')
        self.assertIn('多个工程',self.recover(self.base/'root',False).text)

    def test_separate_archive_input_and_unsafe_asset_paths(self):
        src=orbital(self.base/'input')
        self.mutate(src,lambda p:p[3][0][7][0][7][0].__setitem__(0,'../noise.png'))
        self.assertIn('路径',self.recover(src,False).text)

    def test_blank_layout_without_plugin_table(self):
        src=banner(self.base/'empty')
        def clear(p):
            p[2]=[];p[3]=[];p[5][0][6][0][14]=[];p[6][0][1]=[]
        self.mutate(src,clear)
        (src/'objrefs.js').unlink()
        r=self.recover(src)
        self.assertEqual(r.report['validation']['instances'],0)
        self.assertEqual(r.report['validation']['project_events']['actions'],0)

    def test_legacy_and_current_audio_properties(self):
        for no,props in enumerate(([0,1,1,600,600,10000,1,5000,1],[0,0,1,1,600,600,10000,1,5000,1],
                                   [0,0,0,1,1,600,600,10000,1])):
            src=banner(self.base/str(no)); file=src/'objrefs.js'
            file.write_text(read_text(file).replace('];};',',cr.plugins_.Audio];};'),encoding='utf-8')
            def add_global(p):
                p[2].append([4,True,False,False,False,False,False,False,False,False])
                p[3].append(['Audio',4,False,[],0,0,None,None,[],False,False,991,[],None,props])
            self.mutate(src,add_global)
            r=self.recover(src)
            root=ET.parse(r.folder/r.report['project']);audio=root.find('.//global-instance/properties')
            self.assertEqual(audio.findtext('distance-model'),'Inverse')
            self.assertEqual(audio.findtext('panning-model'),'HRTF')
            self.assertEqual(audio.findtext('listener-z-height'),'600')
            self.assertEqual(audio.findtext('roll-off-factor'),'1')
            self.assertEqual('旧版 Audio' in r.text,no<2)

    def test_legacy_property_subset(self):
        src=banner(self.base/'old')
        def truncate(p):
            p[5][0][6][0][14][0][5]=p[5][0][6][0][14][0][5][:5]
        self.mutate(src,truncate)
        self.assertIn('尾项',self.recover(src).text)

    def test_no_installation_or_nk_literals_needed(self):
        src=orbital(self.base/'www');src2=pack(src,self.base/'data.nw')
        r=self.recover(src2,name='换名 Demo',archive=True)
        self.assertTrue((r.folder/'换名 Demo.capx').is_file())
        self.assertEqual(r.report['requires_addons'],{})
        self.assertEqual(r.report['source_events']['actions'],7)
        self.assertEqual(r.report['validation']['disabled_nodes'],0)

    def test_unknown_addon_then_override(self):
        src=banner(self.base/'addon');refs=src/'objrefs.js';refs.write_text(read_text(refs).replace('Text"','MyLabel"').replace('Text.prototype','MyLabel.prototype'),encoding='utf-8')
        self.assertIn('MyLabel',self.recover(src,False).text)
        mfile=self.base/'mapping.json';meta=catalog()['plugins']['Text'];meta['acts']['SetText'][0]=44
        mfile.write_text(json.dumps({'plugins':{'MyLabel':meta}}),encoding='utf-8')
        r=self.recover(src,mapping=mfile)
        self.assertIn('MyLabel',r.report['requires_addons']['plugins'])
        self.assertEqual(ET.parse(r.folder/'青空 Demo/Event sheets/Welcome.xml').find('.//action').get('id'),'44')

    def test_unsupported_ace(self):
        src=banner(self.base/'missing');f=src/'objrefs.js'
        f.write_text(read_text(f).replace('.SetText','.MadeUpAction'),encoding='utf-8')
        r=self.recover(src,False);self.assertIn('MadeUpAction',r.text);self.assertIn('203',r.text)

    def test_no_eval_or_zip_traversal(self):
        src=banner(self.base/'malformed');f=src/'data.js'
        f.write_text(read_text(f)+';alert(1)',encoding='utf-8')
        self.assertIn('额外的脚本',self.recover(src,False).text)
        for bad in ('../sneaky.js','C:/path/data.js','/app/data.js','www/AUX.xml','../../note'):
            zpath=self.base/'bad.zip'
            with zipfile.ZipFile(zpath,'w') as z:z.writestr(bad,b'abc')
            self.assertIn('路径',self.recover(zpath,False).text)

    def test_changed_event_decl_fails(self):
        src=banner(self.base/'test');r=self.recover(src)
        root=r.folder/r.report['project'];sheet=root.parent/'Event sheets/Welcome.xml'
        original=read_text(sheet)
        for find,replacement in [('constant="1"','constant="0"'),('caption','wrong'),('Hello','Bye'),('sid="205"','sid="206"')]:
            sheet.write_text(original.replace(find,replacement),encoding='utf-8')
            with c2_check.project_files(root) as (name,read):
                with self.assertRaises(ValueError):c2_check.check(name,read,src/'data.js')

    def test_added_disabled_moved_report(self):
        src=banner(self.base/'audit');r=self.recover(src)
        root=r.folder/r.report['project'];sheet=root.parent/'Event sheets/Welcome.xml'
        t=ET.parse(sheet);b=t.find('.//event-block');a=b.find('actions/action');b.find('actions').remove(a)
        a.set('disabled','1');b2=ET.SubElement(ET.SubElement(b,'sub-events'),'event-block',sid='300')
        ET.SubElement(ET.SubElement(b2,'conditions'),'condition',sid='301',id='-1',type='System')
        ET.SubElement(b2,'actions').append(a);t.write(sheet,encoding='utf-8')
        with c2_check.project_files(root) as (name,read):
            result,_=c2_check.check(name,read,src/'data.js')
        self.assertEqual([e['sid'] for e in result['additional_sids']],[300,301])
        self.assertEqual(result['disabled_actions'][0]['parent_sid'],300)
        self.assertEqual(result['moved_events'][0]['sid'],203)
        self.assertTrue(result['review'])


if __name__=='__main__':unittest.main()
