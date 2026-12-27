"""Synthetic C2 exports and editor declarations only. Nothing is executed or installed."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from examples import addon_demo, banner, pack

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from addons import parse_addon
from compat import PARAM_TYPES, SPECS, declarations, metadata
from reader import catalog, read_text
from recover_app import Options, process


PAD = 'UT_MoblieKeyboard'  # The published runtime really uses this spelling.
PREFIX = 'exporters/html5/plugins/'+PAD+'/'
FX = 'demo_shader'


class AddonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = addon_demo(self.root/'输入'/'www')
        self.runtime = self.src/'c2runtime.js'

    def recover(self,source=None,ok=True,**options):
        result = process(Options(source or self.src,self.root/'results',**options),lambda _:None)
        self.assertEqual(result.ok,ok,result.text)
        self.assertEqual(json.loads(read_text(result.folder/'report.json')),result.report)
        if not ok:
            self.assertFalse(list(result.folder.rglob('*.zip'))+list(result.folder.rglob('*.cap*')))
        return result

    def mapping(self,meta):
        path = self.root/'custom.json'
        path.write_text(json.dumps({'plugins':{PAD:meta}}),encoding='utf-8')
        return path

    def test_native_editor_bindings(self):
        # Native C2 loads ACEs by number even when the XML name is correct.
        for plugin,conditions,actions in [
            ('C2Extender', {'OnPreloadCompleted':0,'IsFullscreen':2}, {'SetWindowSize':9}),
            ('Tween', {'onEnd':0,'isTweening':1}, {'stop':2,'setupTween':3}),
            ('SkymenSFPlusPLus', {}, {'SetText':0,'SetScale':2,'SetCharacterWidth':5}),
            ('SkymenSFPPP', {'IsTyping':5}, {'SetText':0,'Typewrite':7,'SkipTypewriter':11}),
            ('ValerypopoffEase', {}, {'Terminate':5,'TerminateAll':6}),
        ]:
            _,_,editor = parse_addon(declarations(plugin))
            for kind,bindings in [('cnds',conditions),('acts',actions)]:
                for name,expected in bindings.items():
                    self.assertEqual(editor[kind][name][0],expected,(plugin,name))
        props = metadata('SkymenSFPlusPLus')['props']
        self.assertEqual(props[8][2][1],'Center')
        self.assertEqual([p[1] for p in props[12:]],['Char width JSON','Space char width','Clamp Alignement'])

    def test_editor_metadata_and_ids(self):
        for key,spec in SPECS.items():
            with self.subTest(key=key):
                group,ident,parsed = parse_addon(declarations(key))
                self.assertEqual(ident,key)
                self.assertEqual(group,'behaviors' if spec.get('behavior') else 'plugins')
                meta = metadata(key)
                for field in ('name','author','version','acts','cnds','exps','props'):
                    self.assertEqual(meta[field],parsed[field],field)
                for kind in ('acts','cnds','exps'):
                    entries = spec.get(kind,[])
                    self.assertEqual(len({r[0] for r in entries}),len(entries))
                    for _,fn,params,*_ in entries:
                        for param in params:
                            self.assertIn(param[0],PARAM_TYPES,fn)
                            if param[0]=='ComboParam':
                                self.assertTrue(param[2] and all(param[2]))

    def test_zip_input_and_separate_addons(self):
        src = pack(self.src,self.root/'导出.zip')
        original = src.read_bytes()
        r = self.recover(src,archive=True)
        self.assertEqual(original,src.read_bytes())
        info = r.report['addon_pack']
        self.assertEqual(info['available'],{'plugins':[PAD],'effects':[FX]})
        self.assertTrue(info['complete'])
        with zipfile.ZipFile(r.folder/info['archive']) as z:
            manifest = json.loads(z.read('manifest.json'))
            self.assertEqual(manifest['included'],info['available'])
            self.assertEqual(set(z.namelist()),set(manifest['sha256'])|{'manifest.json','安装说明.txt'})
            self.assertEqual(info['members'],len(z.namelist()))
            for name,digest in manifest['sha256'].items():
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),digest)
            self.assertEqual(z.read(PREFIX+'controls.js'),(self.src/'controls.js').read_bytes())
            self.assertIn(b'controls.js',z.read(PREFIX+'edittime.js'))
            self.assertNotIn(b'throw Error',z.read(PREFIX+'runtime.js'))
            self.assertNotIn(b'cr.shaders',z.read(PREFIX+'runtime.js'))
            _,_,editor = parse_addon(z.read(PREFIX+'edittime.js').decode())
            self.assertEqual(editor['acts'],{'SetLayout':[6,'SetLayout',[[0,'Layout']]]})
            fx = ET.fromstring(z.read('effects/'+FX+'.xml'))
            self.assertEqual(fx.findtext('extend-box-horizontal'),'3')
            self.assertEqual(fx.findtext('animated'),'true')
            self.assertEqual(fx.findtext('.//param/type'),'percent')
            self.assertEqual(fx.findtext('.//param/uniform'),'mixLevel')
            self.assertIn(b'void main',z.read('effects/'+FX+'.fx'))
        for name in [r.report['capx'],r.report['zip']]:
            with zipfile.ZipFile(r.folder/name) as z:
                self.assertFalse([n for n in z.namelist() if n.endswith(('.js','.zip','.py','.fx','SKILL.md'))])
        with zipfile.ZipFile(r.folder/r.report['capx']) as z:
            event = ET.fromstring(z.read('Event sheets/Start.xml')).find('.//action')
            self.assertEqual((event.get('id'),event.findtext('param')),('6','2'))
            self.assertEqual(ET.fromstring(z.read('Layouts/Lobby.xml')).findtext('.//mixlevel'),'0.4')

    def test_saved_mapping_rebuilds_pair_and_external_addons_reopen(self):
        r = self.recover()
        repeat = self.recover(mapping=r.folder/'addon-mapping.json')
        self.assertTrue(repeat.report['addon_pack']['complete'])
        external = self.recover(addons=r.folder/r.report['addon_pack']['archive'])
        self.assertNotIn('archive',external.report['addon_pack'])
        self.assertIn(PAD,external.report['addon_pack']['missing']['plugins'])
        for result in (repeat,external):
            with zipfile.ZipFile(r.folder/r.report['capx']) as a, zipfile.ZipFile(result.folder/result.report['capx']) as b:
                self.assertEqual({n:a.read(n) for n in a.namelist()},{n:b.read(n) for n in b.namelist()})

    def test_opt_out_and_inspect(self):
        for options in ({'addon_pack':False},{'inspect':True}):
            with self.subTest(options=options):
                r = self.recover(**options)
                self.assertTrue(r.report['addon_pack']['complete'])
                self.assertNotIn('archive',r.report['addon_pack'])
                self.assertFalse(list(r.folder.glob('*-Addons.zip')))
                self.assertEqual('capx' in r.report,not options.get('inspect',False))

    def test_missing_or_wrong_dependency_does_not_suppress_other_components(self):
        dep = self.src/'controls.js'
        for contents in (None,b'/* Different library */'):
            if contents is None:
                dep.unlink()
            else:
                dep.write_bytes(contents)
            r = self.recover()
            info = r.report['addon_pack']
            self.assertIn('controls.js',info['missing']['plugins'][PAD])
            self.assertFalse(info['complete'])
            self.assertEqual(info['available'],{'effects':[FX]})
            with zipfile.ZipFile(r.folder/info['archive']) as z:
                self.assertFalse(any(n.startswith(PREFIX) for n in z.namelist()))
                self.assertEqual(json.loads(z.read('manifest.json'))['missing'],info['missing'])

    def test_local_runtime_only(self):
        original = read_text(self.runtime)
        outside = self.root/'c2runtime.js'
        outside.write_text(original+read_text(self.src/'objrefs.js'),encoding='utf-8')
        self.runtime.unlink()
        data = json.loads(read_text(self.src/'data.js'))
        data['project'][5][0][8] = []
        (self.src/'data.js').write_text(json.dumps(data),encoding='utf-8')
        r = self.recover(refs=outside)
        info = r.report['addon_pack']
        self.assertFalse(info['complete'])
        self.assertEqual(info['available'],{})
        self.assertIn(PAD,info['missing']['plugins'])
        self.assertNotIn('archive',info)

    def test_bad_boundaries_ambiguous_and_missing_method(self):
        original = read_text(self.runtime)
        for broken in [original.replace('}());',''),original.replace('demo.Type','demo.Unknown'),
                       original.replace(' Acts.prototype',' // Acts.prototype'),
                       original.replace('demo.Instance','if(false){demo.Instance'),
                       original.split('cr.shaders')[0]+original]:
            self.runtime.write_text(broken,encoding='utf-8')
            r = self.recover()
            self.assertIn(PAD,r.report['addon_pack']['missing']['plugins'])
            self.assertEqual(r.report['addon_pack']['available'],{'effects':[FX]})

    def test_invalid_or_duplicate_shader_is_not_an_installable_effect(self):
        original = read_text(self.runtime)
        for broken in [original.replace('uniform mediump float','float'),
                       original.replace('null,1','null,7'),original.replace('animated: true','animated: 4'),
                       original+'cr.shaders'+original.split('cr.shaders',1)[1]]:
            self.runtime.write_text(broken,encoding='utf-8')
            r = self.recover(ok=False)
            self.assertIn(FX,r.text)

    def test_parameter_kind_and_combo_bounds(self):
        data = json.loads(read_text(self.src/'data.js'))
        for param in ([3,4],[3,-1],[3,False],[0,[0,2]]):
            data['project'][6][0][1][0][6][0][5] = [param]
            (self.src/'data.js').write_text(json.dumps(data),encoding='utf-8')
            r = self.recover(ok=False)
            self.assertIn('SetLayout',r.text)
            self.assertIn('302',r.text)

    def test_manual_mapping_and_external_editor_win(self):
        custom = {'name':'My Pad','acts':{'SetLayout':[93,'Pick',[[12,'Index']]]}}
        editor = self.root/'edittime.js'
        editor.write_text(declarations(PAD).replace('AddAction(6,','AddAction(71,'),encoding='utf-8')
        for opts,expected in [({'addons':editor},('71','0')),
                              ({'addons':editor,'mapping':self.mapping(custom)},('93','12'))]:
            r = self.recover(**opts)
            a = ET.parse(r.folder/'Addon Demo/Event sheets/Start.xml').find('.//action')
            self.assertEqual((a.get('id'),a.find('param').get('id')),expected)
            self.assertIn(PAD,r.report['addon_pack']['missing']['plugins'])
        meta = catalog(self.mapping(custom))['plugins'][PAD]
        self.assertEqual(meta['acts'],custom['acts'])
        self.assertNotIn('compat',meta)
        bad = self.mapping({'compat':True,'acts':{'Other':[15,'Other',[]]}})
        self.assertIn('SetLayout',self.recover(mapping=bad,ok=False).text)

    def test_repeated_external_definition_and_conflicting_versions(self):
        folder = self.root/'editors'
        one,two = folder/'a'/'edittime.js',folder/'b'/'edittime.js'
        for item in (one,two):
            item.parent.mkdir(parents=True)
            item.write_text(declarations(PAD),encoding='utf-8')
        r = self.recover(addons=folder)
        self.assertIn(PAD,r.report['addon_pack']['missing']['plugins'])
        two.write_text(declarations(PAD).replace('AddAction(6,','AddAction(17,'),encoding='utf-8')
        self.assertIn(PAD,self.recover(addons=folder,ok=False).text)
        # An explicitly selected editor mapping owns this ID in full.
        chosen = self.mapping({'acts':{'SetLayout':[91,'Choose',[[0,'Layout']]]}})
        r = self.recover(addons=folder,mapping=chosen)
        self.assertEqual(ET.parse(r.folder/'Addon Demo/Event sheets/Start.xml').find('.//action').get('id'),'91')

    def test_download_copies_require_a_complete_offline_list_and_equal_content(self):
        sample = banner(self.root/'duplicates')
        for suffix in ['', ' (1)', ' (2)', ' (3)']:
            (sample/('track'+suffix+'.ogg')).write_bytes(b'sample' if suffix!=' (2)' else b'change')
        manifest = sample/'offline.js'
        listed = ['data.js','track.ogg','track (3).ogg']
        for extra,count in [(['missing.png'],4),([],3)]:
            manifest.write_text(json.dumps({'fileList':listed+extra}),encoding='utf-8')
            r = self.recover(sample)
            self.assertEqual(r.report['summary']['sounds'],count)
            self.assertEqual(r.report['summary'].get('duplicate_downloads',0),4-count)
            with zipfile.ZipFile(r.folder/r.report['capx']) as z:
                self.assertIn('Files/track (2).ogg',z.namelist())
                self.assertIn('Files/track (3).ogg',z.namelist())
        self.assertTrue((sample/'track (1).ogg').exists())


if __name__=='__main__':
    unittest.main()
