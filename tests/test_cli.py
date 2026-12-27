"""Contract tests for the console interface, including subprocess encoding and exit codes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from examples import addon_demo, banner, orbital
from test_c3 import demo
from recover_app import VERSION


CLI = Path(__file__).resolve().parents[1]/'src'/'recover_cli.py'


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='CLI 测试 ')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def invoke(self, *args, stdin=None, code=0):
        env = {**os.environ, 'PYTHONIOENCODING': 'ascii', 'PYTHONPATH': ''}
        result = subprocess.run([sys.executable, '-B', CLI, *args], cwd=self.base, env=env,
                                input=stdin, capture_output=True, timeout=40)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        self.assertEqual(result.stderr, b'')
        self.assertEqual(len(result.stdout.splitlines()), 1)
        obj = json.loads(result.stdout.decode('utf-8'))
        self.assertEqual(obj['exit_code'], code)
        self.assertEqual(obj['version'], VERSION)
        self.assertEqual(obj['schema_version'], 1)
        return obj

    def test_discovery(self):
        spec = self.invoke('--schema')
        self.assertEqual(spec['request']['required'], ['action', 'inputs'])
        self.assertEqual(self.invoke('--json', '--version')['name'], 'ConstructRecover CLI')
        self.assertIn('--request', self.invoke('--help', '--json')['help'])
        self.assertFalse(list(self.base.iterdir()))

    def test_stdin_inspection_uses_cwd_and_keeps_unicode(self):
        demo(self.base/'中文 目录')
        data = {'action': 'inspect', 'inputs': ['中文 目录'], 'output': '核对', 'zip': True}
        obj = self.invoke('--request', '-', stdin=json.dumps(data, ensure_ascii=False).encode('utf-8-sig'))
        self.assertTrue(obj['ok'])
        item, = obj['results']
        self.assertEqual(item['status'], 'inspect')
        self.assertIsNone(item['entry'])
        self.assertEqual(item['engine'], 'C3')
        self.assertEqual(item['title'], '圆点')
        self.assertEqual(Path(item['folder']).parent, self.base/'核对')
        self.assertEqual(set(item['files']), {'report', 'text_report'})
        self.assertEqual(item['source_events']['actions'], 1)
        self.assertFalse(list(self.base.rglob('*.c3p')))

    def test_mixed_batch_and_existing_c3p(self):
        orbital(self.base/'样本 A'/'www')
        demo(self.base/'样本 B')
        obj = self.invoke('--json', '样本 A', '--zip', '不存在', '样本 B', '--local-preview', '-o', '输出', code=1)
        self.assertEqual(obj['counts'], dict(ok=2, inspect=0, failed=1, partial=0))
        self.assertFalse(obj['ok'])
        a, missing, b = obj['results']
        self.assertEqual([a['engine'], b['engine']], ['C2', 'C3'])
        self.assertEqual(missing['status'], 'failed')
        self.assertEqual(missing['files'], {})
        self.assertIsNone(missing['entry'])
        self.assertTrue(missing['errors'])
        for item, key in ((a, 'capx'), (b, 'c3p')):
            self.assertEqual(item['entry'], item['files'][key])
            for path in item['files'].values():
                self.assertTrue(Path(path).is_absolute() and Path(path).is_file())
            with zipfile.ZipFile(item['files']['zip']) as archive:
                self.assertIsNone(archive.testzip())
        self.assertEqual(b['validation']['source_event_ids_matched'], 4)
        self.assertIn('preview', b['files'])
        self.assertNotIn('preview', a['files'])
        c, = self.invoke('--json', b['entry'], '--inspect', '-o', '检查')['results']
        self.assertEqual(c['input_type'], 'project')
        self.assertEqual(c['status'], 'inspect')

    def test_file_request_and_c2_options(self):
        addon_demo(self.base/'扩展')
        data = {'action': 'recover', 'inputs': ['扩展'], 'name': '新标题', 'no_capx': True, 'output': '结果'}
        path = self.base/'请求.json'
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        item, = self.invoke('--request='+path.name)['results']
        self.assertEqual(item['entry'], item['files']['project'])
        self.assertEqual(Path(item['entry']).name, '新标题.caproj')
        self.assertIn('addon_pack', item['files'])
        self.assertNotIn('capx', item['files'])
        self.assertTrue(item['requires_addons']['plugins'])
        self.assertFalse(item['missing_addons'])
        data.update(no_addon_pack=True, no_capx=False)
        path.write_text(json.dumps(data), encoding='utf-8')
        second, = self.invoke('--request', path)['results']
        self.assertNotEqual(second['folder'], item['folder'])
        self.assertTrue(Path(item['files']['addon_pack']).is_file())
        self.assertNotIn('addon_pack', second['files'])
        self.assertIn('capx', second['files'])

    def test_existing_c2_check_compare_and_repack(self):
        src = orbital(self.base/'样本')
        item, = self.invoke('--json', src, '--zip', '-o', '原工程')['results']
        caproj = Path(item['files']['project'])
        check = {'action':'inspect', 'inputs':[item['entry'], item['files']['zip'], str(caproj.parent)],
                 'compare_source':str(src/'data.js'), 'output':'校验'}
        validation = self.invoke('--request', '-', stdin=json.dumps(check).encode())
        self.assertEqual(validation['counts']['inspect'], 3)
        for project in validation['results']:
            self.assertIsNone(project['entry'])
            self.assertEqual(project['input_type'], 'project')
            self.assertEqual(project['validation'], item['validation'])
        edited = caproj.read_bytes() + b'\n<!-- hand edit -->'
        caproj.write_bytes(edited)
        (caproj.parent/'notes.txt').write_text('private', encoding='utf-8')
        packed, = self.invoke('--json', caproj, '--compare-source', src, '--zip', '-o', '打包')['results']
        self.assertEqual(packed['engine'], 'C2')
        with zipfile.ZipFile(packed['entry']) as archive:
            self.assertEqual(archive.read(caproj.name), edited)
            self.assertNotIn('notes.txt', archive.namelist())
            self.assertIsNone(archive.testzip())
        self.assertEqual(caproj.read_bytes(), edited)
        again, = self.invoke('--json', packed['entry'], '--no-capx', '-o', '复核')['results']
        self.assertTrue(again['entry'].endswith('.caproj'))
        self.assertEqual(Path(again['entry']).read_bytes(), edited)
        self.assertNotIn('source_event_ids_matched', again['validation'])

    def test_bad_c2_project_or_mismatched_source_yields_no_entry(self):
        src = orbital(self.base/'source')
        project, = self.invoke('--json', src, '-o', 'stage')['results']
        bad = self.base/'invalid.capx'
        bad.write_bytes(b'broken')
        other = banner(self.base/'different')
        obj = self.invoke('--json', bad, project['entry'], '--compare-source', other/'data.js', '-o', 'check', code=1)
        self.assertEqual(obj['counts']['failed'], 2)
        for item in obj['results']:
            self.assertEqual(item['input_type'], 'project')
            self.assertIsNone(item['entry'])
            self.assertTrue(item['errors'])
            self.assertEqual(set(item['files']), {'report', 'text_report'})

    def test_diagnostics_and_partial_recovery(self):
        bad = banner(self.base/'坏工程')
        (bad/'objrefs.js').unlink()
        path = demo(self.base/'不完整')/'data.json'
        data = json.loads(path.read_text('utf-8'))
        data['project'][6][0][1][1][7][0][1] = 1000
        path.write_text(json.dumps(data), encoding='utf-8')
        result = self.invoke('--json', bad, path, '-o', 'out', code=1)
        one, two = result['results']
        self.assertEqual(one['status'], 'failed')
        self.assertTrue(Path(one['files']['report']).is_file())
        self.assertIsNone(one['entry'])
        self.assertEqual(two['status'], 'partial')
        self.assertTrue(Path(two['entry']).is_file())
        self.assertEqual(two['omitted_blocks'], 1)
        self.assertTrue(Path(two['files']['unresolved_events']).is_file())
        self.assertEqual(result['counts']['partial'], 1)

    def test_usage_errors_create_nothing(self):
        for args in [('--json',), ('--json', '--bad-flag'), ('--json', ''), ('--json', '--output'),
                     ('--request', 'missing.json'), ('--request', '-', '--inspect')]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, code=2)['error']['code'], 'invalid_request')
        for value in [b'not json', b'{"inputs":["www"]}', b'{"action":"inspect","inputs":"www"}',
                      b'{"action":"recover","inputs":["www"],"zip":"false"}',
                      b'{"action":"inspect","action":"recover","inputs":["www"]}',
                      b'{"action":"recover","inputs":["www"],"unk":true}',
                      b'{"action":"recover","inputs":["www", " "]}']:
            with self.subTest(value=value):
                self.assertEqual(self.invoke('--request', '-', stdin=value, code=2)['results'], [])
        self.assertFalse(list(self.base.iterdir()))
