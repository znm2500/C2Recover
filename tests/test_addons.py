"""Synthetic C2 exports and editor declarations only. Nothing is executed or installed."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from examples import act, addon_demo, banner, block, cnd, layer, obj, pack, project, save, world

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from addons import parse_addon
from compat import PARAM_TYPES, SPECS, declarations, metadata, parameter_issue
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

    def test_disjoint_shader_table_preserves_inactive_values_without_rebinding(self):
        code=read_text(self.runtime).replace('uniform mediump float mixLevel;',
            'uniform float pixelWidth; uniform float mixLevel; uniform float phase;')
        code=code.replace('["mixLevel",null,1]','["offset",null,1],["amplitude",null,0]')
        data=json.loads(read_text(self.src/'data.js'))
        data['project'][5][0][8][0][2].append(2)
        (self.src/'data.js').write_text(json.dumps(data),encoding='utf-8')
        self.runtime.write_text(code,encoding='utf-8')
        result=self.recover()
        self.assertTrue(any('offset, amplitude' in s for s in result.report['warnings']))
        inactive=result.report['addon_pack']['inactive_effect_parameters']
        self.assertEqual(inactive,{FX:['offset','amplitude']})
        layout=ET.parse(result.folder/'Addon Demo/Layouts/Lobby.xml')
        self.assertEqual(layout.findtext('.//offset'),'0.4')
        self.assertEqual(layout.findtext('.//amplitude'),'2')
        with zipfile.ZipFile(result.folder/result.report['addon_pack']['archive']) as z:
            self.assertEqual(json.loads(z.read('manifest.json'))['inactive_effect_parameters'],inactive)
            fx=z.read('effects/demo_shader.fx').decode()
            self.assertIn('vec4(mixLevel)',fx)
            self.assertIn('uniform mediump float offset;',fx)
            xml=ET.fromstring(z.read('effects/demo_shader.xml'))
            self.assertEqual([n.text for n in xml.iter('uniform')],['offset','amplitude'])
        for broken in (code.replace('"offset"','"mixLevel"'),code.replace('"offset"','"amplitude"'),
                       code.replace('uniform float phase;',''),code.replace('"offset"','"gl_bad"')):
            self.runtime.write_text(broken,encoding='utf-8')
            self.assertIn(FX,self.recover(ok=False).text)

    def test_audio_helper_requires_adjacent_task_manager_and_audio_file(self):
        from addon_export import component_code, runtime_blocks
        key='Rex_audio_helper'
        script='''cr.plugins_.Rex_audio_helper = function(runtime){};
(function(){
 var p=cr.plugins_.Rex_audio_helper.prototype;
 p.Type=function(){};
 p.Instance=function(){this.tasks=new cr.plugins_.Rex_audio_helper.TaskMgrKlass(this);};
}());
'''
        helper='''(function () {
 cr.plugins_.Rex_audio_helper.TaskMgrKlass = function(plugin){};
}());
'''
        def extract(text):
            return component_code(text,runtime_blocks(text)['plugins',key],key)
        self.assertEqual(extract(script+helper+'var unrelated=1;'),script+helper)
        for invalid in (script,script+helper[:-6],script+'var unrelated=1;'+helper):
            with self.assertRaisesRegex(ValueError,'TaskMgrKlass'):
                extract(invalid)
        args=[[2,['hit',0]],[3,1],[7,[0,0]],[1,[2,'fx']],[0,[0,1]],[7,[0,0]]]
        self.assertIsNone(parameter_issue(key,'acts','Play',args))
        args[0]=[1,[2,'hit']]
        self.assertIn('AudioFileParam',parameter_issue(key,'acts','Play',args))

    def test_extended_fade_is_selected_by_use_and_never_replaces_stock(self):
        refs=['cr.plugins_.Text','cr.behaviors.Fade','cr.behaviors.Fade.prototype.acts.SetAllAndStart',
              'cr.behaviors.Fade.prototype.acts.RestartFade']
        types=[obj('Label',0,101,behaviors=[['Transition',1,102]])]
        item=[world(0,0,20,20),0,3,[],[[1,0,1,2,0]],['Test',0,'Arial,-20',0,1,1,4,0,0]]
        layout=['Stage',480,270,False,'Start',120,[layer('Top',0,121,[item])],[],[]]
        command=act(0,2,302,[[0,[0,2]],[0,[0,0]],[0,[0,1]],[3,1]],'Transition')
        data=project('Fade demo','Stage',[[0,False]+[True]*8],types,[layout],[['Start',[block(301,[],[command])]]])
        src=save(self.root/'extended'/'www',data,refs,external=True)
        (src/'c2runtime.js').write_text('''cr.behaviors.Fade = function(runtime){};
(function(){
 var p=cr.behaviors.Fade.prototype;
 p.Type=function(){};
 p.Instance=function(){};
 function Acts(){};
 Acts.prototype.SetAllAndStart=function(a,b,c,d){};
 p.acts=new Acts();
}());
''',encoding='utf-8')
        result=self.recover(src.parent)
        alias='C2Recover_Fade'
        self.assertEqual(result.report['requires_addons'],{'behaviors':[alias]})
        info=result.report['addon_pack']
        self.assertEqual(info['available'],result.report['requires_addons'])
        with zipfile.ZipFile(result.folder/info['archive']) as z:
            prefix='exporters/html5/behaviors/'+alias+'/'
            self.assertIn(b'cr.behaviors.C2Recover_Fade.prototype',z.read(prefix+'runtime.js'))
            self.assertEqual(parse_addon(z.read(prefix+'edittime.js').decode())[1],alias)
        saved=result.folder/'addon-mapping.json'
        repeat=self.recover(src,mapping=saved)
        self.assertTrue(repeat.report['addon_pack']['complete'])
        for r in (result,repeat):
            xml=ET.parse(r.folder/r.report['project'])
            self.assertEqual([n.get('id') for n in xml.iter('behavior')],[alias,alias])
        command[1]=3
        del command[5:]
        stock=save(self.root/'stock',data,refs)
        for mapping in (None,saved):
            r=self.recover(stock,mapping=mapping)
            self.assertNotIn('addon_pack',r.report)
            self.assertEqual(ET.parse(r.folder/r.report['project']).find('.//behavior').get('id'),'Fade')

    def test_json_variadic_path_and_system_bindings_after_reordering(self):
        refs=['cr.system_object.prototype.acts.SetMinimumFramerate','cr.plugins_.JSON.prototype.acts.LoadJSON',
              'cr.system_object.prototype.cnds.IsOnPlatform','cr.plugins_.JSON','cr.plugins_.JSON.prototype.cnds.ForEachProperty']
        args=[[3,0],[13,[1,[2,'items']],[0,[0,1]]]]
        loop=cnd(0,4,305,args)
        loop[4]=True
        sheet=['Start',[block(300,[cnd(-1,2,301,[[3,0]])],
                 [act(-1,0,302,[[0,[0,30]]]),act(0,1,303,[[1,[2,'{}']],*args])]),block(304,[loop],[])]]
        layout=['Stage',480,270,False,'Start',120,[layer('Top',0,121,[])],[[None,0,1,[],[],[]]],[]]
        data=project('Table','Stage',[[3]+[False]*9],[obj('Tree',3,101)],[layout],[sheet])
        src=save(self.root/'nested'/'www',data,refs)
        result=self.recover(src.parent)
        xml=ET.parse(result.folder/'Table/Event sheets/Start.xml')
        self.assertEqual(xml.find('.//condition').get('id'),'-32')
        self.assertEqual(xml.find('.//action').get('id'),'-49')
        self.assertEqual(xml.findtext('.//action[@sid="303"]/param[@id="2"]'),'"items"{###}1')
        self.assertIn('cf_looping',declarations('JSON'))
        self.assertIn('JSON',result.report['addon_pack']['missing']['plugins'])
        self.assertIsNotNone(parameter_issue('JSON','acts','NewArray',[[3,2],[13]]))
        from events import BUILTIN
        self.assertEqual(BUILTIN['system']['cnds']['ObjectUIDExists'],-31)
        self.assertEqual(BUILTIN['system']['cnds']['OnSaveFailed'],-43)

    def test_world_plugin_colors_and_distinct_patch_signatures(self):
        refs=['cr.plugins_.skwp_box','cr.plugins_.skwp_box.prototype.acts.SetBorderColor']
        props=[2,'rgb(30,60,90)',1,'rgb(1,2,3)',1,4]
        instance=[world(0,0,10,20),0,1,[],[],props]
        layout=['Stage',480,270,False,'Start',120,[layer('Top',0,121,[instance])],[],[]]
        sheet=['Start',[block(300,[],[act(0,1,301,[[0,[0,0]]])])]]
        data=project('Colors','Stage',[[0,False]+[True]*8],[obj('Border',0,101)],[layout],[sheet])
        result=self.recover(save(self.root/'box',data,refs))
        xml=ET.parse(result.folder/'Colors/Layouts/Stage.xml')
        for key,value in [('border-color','30,60,90'),('fill-color','1,2,3'),('hotspot','Center'),
                          ('initial-visibility','Visible'),('fill','Yes')]:
            self.assertEqual(xml.findtext('.//properties/'+key),value)
        for key,arity in [('skwp_threePatch',2),('skwp_ninepatch',3)]:
            self.assertEqual(metadata(key)['type'],'world')
            for size in (2,3):
                args=[[4,0],[0,[0,1]],[3,1]][:size]
                self.assertEqual(parameter_issue(key,'acts','SetImageFromSpriteFrame',args) is None,size==arity)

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
