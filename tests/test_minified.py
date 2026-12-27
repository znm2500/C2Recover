"""Small synthetic export and SDK. Never run JavaScript in these tests."""
from pathlib import Path
import sys, tempfile, unittest, json
from unittest.mock import patch
from examples import banner
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from recover_app import process, Options
from reader import read_text, compressed_refs
from jsmatch import _align


class Minified(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=banner(self.base/'input')
        self.sdk=self.base/'html5'
        (self.sdk/'behaviors').mkdir(parents=True)
        (self.sdk/'plugins/text').mkdir(parents=True)
        env=patch.dict('os.environ',{'C2_HTML5':'','ProgramFiles':str(self.base),'ProgramFiles(x86)':str(self.base)})
        env.start()
        self.addCleanup(env.stop)
        auto=patch('minified.portable_sdks',return_value=iter(()))
        self.discovery=auto.start()
        self.addCleanup(auto.stop)
        self.clean=self.run_case()
        self.expected=json.loads(read_text(self.clean.folder/'references.json'))
        self.file=self.src/'objrefs.js'
        self.script="""(function(){var p=cr.plugins_.Text.prototype;
        p.acts.SetText=function(value){this.text=value.toString();};})();
        (function(){var p=cr.system_object.prototype;
        p.cnds.OnLayoutStart=function(){return true;};
        p.exps.uppercase=function(ret,value){ret.set_string(value.toUpperCase());};})();"""
        plugin,system=self.script.split('\n        (function(){var p=cr.system_object')
        (self.sdk/'plugins/text/runtime.js').write_text('cr.plugins_.Text=function(){};'+plugin)
        (self.sdk/'system.js').write_text('(function(){var p=cr.system_object'+system)
        self.rename('A B q h j k m n')

    def rename(self,names):
        changes=dict(zip('cr.plugins_.Text cr.system_object cnds acts exps SetText OnLayoutStart uppercase'.split(),names.split()))
        text=self.script+'function refs(){return [cr.plugins_.Text,cr.system_object.prototype.cnds.OnLayoutStart,cr.plugins_.Text.prototype.acts.SetText,cr.system_object.prototype.exps.uppercase]}'
        for key,value in changes.items():
            text=text.replace(key,value)
        self.file.write_text(text)

    def run_case(self,**opts):
        return process(Options(self.src,self.base/'out',**opts),lambda *_:None)

    def test_auto_sdk(self):
        self.discovery.return_value=iter([self.sdk])
        out=self.run_case()
        self.assertTrue(out.ok,out.text)
        self.assertEqual(json.loads(read_text(out.folder/'reference-map.json'))['refs'],self.expected)
        self.discovery.reset_mock()
        self.assertTrue(self.run_case(sdk=self.sdk).ok)
        self.discovery.assert_not_called()

    def test_renamed_sdk(self):
        for names in ['A B q h j k m n','Other Sys $q a1 cc dx dY ez']:
            self.rename(names)
            out=self.run_case(sdk=self.sdk)
            self.assertEqual(out.report['status'],'ok',out.text)
            self.assertEqual(json.loads(read_text(out.folder/'reference-map.json'))['refs'],self.expected)

    def test_reference_capx(self):
        out=self.run_case(reference=next(self.clean.folder.glob('*.capx')))
        self.assertEqual(out.report['status'],'ok',out.text)
        self.assertEqual(json.loads(read_text(out.folder/'reference-map.json'))['refs'],self.expected)

    def test_bundled_only(self):
        for names in ('A B q h j k m n','Other Sys $q a1 cc dx dY ez'):
            self.rename(names)
            out=self.run_case(sdk=Path('builtin'))
            data=json.loads(read_text(out.folder/'reference-map.json'))
            self.assertNotIn('sdk',data)
            self.assertEqual(data['refs'],['','','',self.expected[-1]])
        self.discovery.assert_not_called()

    def test_partial_and_manual(self):
        out=self.run_case()
        self.assertFalse(out.ok)
        path=out.folder/'reference-map.json'
        data=json.loads(read_text(path))
        data['refs']=self.expected[:2]+['']+self.expected[3:]
        path.write_text(json.dumps(data))
        partial=self.run_case(refs=path)
        self.assertEqual(partial.report['status'],'partial',partial.text)
        self.assertFalse(partial.ok)
        raw=json.loads(read_text(partial.folder/'unresolved-events.json'))
        self.assertEqual(raw['sheets'],json.loads(read_text(self.src/'data.js'))['project'][6])
        self.assertEqual(raw['omitted_blocks'],[201])
        data['refs']=self.expected
        path.write_text(json.dumps(data))
        self.assertTrue(self.run_case(refs=path).ok)

    def test_reject_changed_runtime(self):
        path=self.run_case().folder/'reference-map.json'
        self.rename('X Y r t w a b c')
        out=self.run_case(refs=path)
        self.assertFalse(out.ok)
        self.assertIn('不匹配',out.text)

    def test_ambiguous_function(self):
        same=(0,'{return!0}')
        matches=_align({'q':same},{'First':same,'Second':same},{})
        self.assertEqual(set(matches['q']),{'First','Second'})

    def test_group_conflict(self):
        self.rename('X Y h h w a b c')
        rows=[dict(index=i,kind=k) for i,k in enumerate(['plugin','condition','action','expression'])]
        self.assertEqual(compressed_refs(self.src,rows),[])

