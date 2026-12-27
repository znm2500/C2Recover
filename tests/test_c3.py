"""Small, original C3 fixtures with no external game content or editor dependency."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from recover_app import Options, process
from c3_events import Expressions, refs_from


def demo(root):
    (root/'scripts'/'project').mkdir(parents=True)
    (root/'images').mkdir()
    image = Image.new('RGBA', (2, 3), 'red')
    image.putpixel((0, 0), (0, 0, 255, 255))
    image.transpose(Image.Transpose.ROTATE_270).save(root/'images'/'atlas.png')
    (root/'readme.txt').write_bytes(b'local')
    (root/'scripts'/'objRefTable.js').write_text('''self.C3_GetObjectRefTable = function () {
        return [C3.Plugins.System.Cnds.EveryTick, C3.Plugins.Sprite.Acts.SetX,
                C3.Plugins.Sprite, C3.JavaScriptInEvents.Demo];
    };''', 'utf8')
    (root/'scripts'/'c3runtime.js').write_text('''self.C3_ExpressionFuncs = [
       () => 5, p => {const v0 = p._GetNode(0).GetVar(); return () => (v0.GetValue() + 7);}
    ];''', 'utf8')
    (root/'scripts'/'project'/'javaScriptInEvents.js').write_text('''const scriptsInEvents = {
        async Demo(runtime, localVars) {\n        runtime.globalVars.Tick += 1;\n    }
    };''', 'utf8')
    plugin = [2, False] + [True]*17 + [1, 'Sprite', '', True, True, False, True, None]
    frame = ['images/atlas.png', 0, 0, 0, 2, 3, True, 2, 0.5, 0.5,
             [['tip', 0.1, 0.5]], [-0.5, -0.5, 0.5, -0.5, 0, 0.5], 'first']
    anim = ['Idle', 2, True, 0, 0, False, 303, [frame]]
    iv = [308, 0, 'Moving', 0]
    object_type = ['Dot', 2, False, [iv], 0, 0, None, [anim], [], False, False, 301, [], None, 0, None]
    family = ['Dots', 2, True, [iv], 0, 0, None, None, [], False, False, 305, [], None, 1, None]
    world = [1, 2, 0, 2, 3, 0, 0, [1, 1, 1, 1], 0.5, 0.5, 0, 0, 0, [], None, None, None, None, None]
    inst = [world, 0, 7, [1], [], [True, 'Idle', 0, True], '']
    layer = ['Sky', 0, 3011, True, [10, 20, 30], False, 1, 1, 0.8, False, False, 0, 0, True,
             [inst], [], 0, True, False, False, 'auto', []]
    layout = ['First', 32, 32, False, False, 0.5, 0.5, 'auto', 'Logic', 310, [layer], [], []]
    cond = [-1, 0, None, 0, False, False, False, 311, None]
    act = [0, 1, None, 312, 0, None, [[0, [1, [3, 306]]]]]
    block = [0, 0, False, None, 309, 0, [cond], [act], [[5, 3, 1, None]]]
    sheet = ['Logic', [[1, 'Tick', 0, 1, False, False, 306, False, 0], block]]
    p = ['圆点', 'First', [[plugin], []], [object_type, family], [[1, 0]], [layout], [sheet], [],
         'media/', False, 32, 32, 6, False, 'nearest', True, '1.0.0.0', False, False, 4, 0, 8, False,
         False, 0, False, 0.78, [], 'icons/', [], 'regular', 'demo-id', 'fonts/', [], 'default', [],
         0, ['fixed', 60], 'org.demo', '', False, 1, False, None, [], [{'name':'readme.txt', 'size':5}],
         1, 10000, False, [], 'auto', 49502, []]
    (root/'data.json').write_text(json.dumps(dict(project=p)), 'utf8')
    return root


class TestC3(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = demo(self.base/'游戏')

    def run_tool(self, source=None, status='ok', **kw):
        r = process(Options(source or self.root, **kw), lambda _: None)
        self.assertEqual(r.report['status'], status, r.text)
        self.assertEqual(r.ok, status in ('inspect', 'ok'))
        self.assertEqual(json.loads((r.folder/'report.json').read_text('utf8')), r.report)
        if status in ('failed', 'inspect'):
            self.assertFalse(list(r.folder.rglob('*.c3p')))
            self.assertFalse(list(r.folder.rglob('project.c3proj')))
        return r

    def mutate(self, fn):
        path = self.root/'data.json'
        d = json.loads(path.read_text('utf8'))
        fn(d['project'])
        path.write_text(json.dumps(d), 'utf8')

    def test_folder_and_rotated_texture(self):
        r = self.run_tool(archive=True)
        self.assertEqual(r.folder.parent, self.base/'C3-Recovered')
        self.assertEqual(r.report['validation']['source_event_ids_matched'], 4)
        self.assertEqual(r.report['validation']['values_matched'], 1)
        with zipfile.ZipFile(r.folder/r.report['c3p']) as z:
            self.assertEqual(json.loads(z.read('project.c3proj'))['runtime'], 'c3')
            self.assertEqual(z.read('files/readme.txt'), b'local')
            obj = json.loads(z.read('objectTypes/Dot.json'))
            self.assertEqual(obj['instanceVariables'], [])
            self.assertEqual(json.loads(z.read('families/Dots.json'))['members'], ['Dot'])
            frame = obj['animations']['items'][0]['frames'][0]
            self.assertEqual(frame['collisionPoly']['points'], [0, 0, 1, 0, 0.5, 1])
            self.assertEqual(frame['imagePoints'][0]['name'], 'tip')
            with Image.open(BytesIO(z.read('images/dot-idle-000.png'))) as im:
                self.assertEqual(im.size, (2, 3))
                self.assertEqual(im.getpixel((0, 0)), (0, 0, 255, 255))
            layer = json.loads(z.read('layouts/First.json'))['layers'][0]
            self.assertEqual(layer['scaleRate'], 0)
            self.assertEqual(layer['color'][3], 0.8)
            self.assertIs(layer['instances'][0]['instanceVariables']['Moving'], True)
            event = json.loads(z.read('eventSheets/Logic.json'))['events'][1]
            self.assertEqual(event['actions'][0]['parameters']['x'], '(Tick + 7)')
            self.assertEqual(event['children'][0]['script'], ['runtime.globalVars.Tick += 1;'])
        with zipfile.ZipFile(r.folder/r.report['zip']) as z:
            self.assertEqual(z.read(r.report['c3p']), (r.folder/r.report['c3p']).read_bytes())

    def make_legacy(self, extra_ref=''):
        scripts = self.root/'scripts'
        refs = scripts/'objRefTable.js'
        runtime = scripts/'c3runtime.js'
        table = refs.read_text('utf8').replace('C3.JavaScriptInEvents.Demo',
            'C3.Plugins.System.Acts.Wait, C3.Behaviors.DemoBounce, C3.Plugins.Keyboard, '
            'C3.Behaviors.Tween, C3.Behaviors.Tween.Acts.TweenOneProperty' + extra_ref)
        runtime.write_text(table + runtime.read_text('utf8'), 'utf8')
        refs.unlink()
        (scripts/'project'/'javaScriptInEvents.js').unlink()
        (self.root/'icons').mkdir()
        Image.new('RGBA', (2, 2)).save(self.root/'icons/加载.png')
        def change(p):
            del p[50:]
            p[12], p[37], p[39], p[45] = 5, 'vsync', 'icons/加载.png', 'folders'
            del p[2][0][0][20:]
            p[2][0].append([5, True] + [False]*17 + [1])
            p[2][1] = [[4, 1], [6, 1]]
            p[3].append(['Keys', 5, False, [], 0, 0, None, None, [], False, False, 405, [], None, 2, None, []])
            p[3][0][8] = [['BounceDemo', 4, 402, 0], ['Transition', 6, 403, 1]]
            p[3][0][12] = [['DemoFX', 'TestGlow'], ['brightness', 'Light']]
            layout = p[5][0]
            del layout[7]
            layer = layout[9][0]
            del layer[20]
            sub = list(layer)
            sub[0], sub[2], sub[20] = 'Child', 407, []
            layer[14], layer[20] = [], [sub]
            inst = sub[14][0]
            inst.pop()
            inst[4] = [[], [True]]
            del inst[0][12]
            inst[0][12] = [[True], [True, 0.75]]
            inst[0].pop()
            block = p[6][0][1][1]
            block[8] = []
            block[7].append([-1, 3, None, 408, 0, None, [[0, [0]]]])
            block[7].append([0, 7, 'Transition', 409, 0, None, [[1,[0]], [3,2], [0,[0]], [0,[0]],
                              [18,14], [3,0], [3,0], [3,0], [0,[0]]]])
        self.mutate(change)

    def make_early(self):
        self.make_legacy(', C3.Plugins.AJAX, C3.Plugins.AJAX.Acts.RequestFile, '
                         'C3.Plugins.AJAX.Acts.Request, C3.Plugins.System.Acts.ResetGlobals, '
                         'C3.Plugins.Sprite.Acts.SetEffectEnabled, C3.Plugins.Text')
        runtime = self.root/'scripts/c3runtime.js'
        runtime.write_text(runtime.read_text('utf8').replace(' + 7);}', ' + 7);}, () => "Light", () => "TestGlow"'), 'utf8')
        (self.root/'story.json').write_text('{}', 'utf8')
        (self.root/'package.json').write_text('{}', 'utf8')

        def change(p):
            del p[46:]
            p[39], p[45] = '加载.png', 'flat'
            p[2] = [row[:17] for row in p[2][0]] + [[8, True] + [False]*15, [13, False] + [True]*15]
            p[3].append(['Fetch', 8, False, [], 0, 0, None, None, [], False, False, 505, [], None, 3, None, []])
            p[3].append(['Note', 13, False, [], 0, 0, None, None, [], False, False, 506, [], None, 4, None])
            layer = p[5][0][9][0]
            del layer[19]
            child = layer[19][0]
            del child[19]
            child[15] = [['DemoFX', 'Outline', [True]], ['pixellate', 'Pixels', [False, 3]]]
            p[5][0][11] = [['brightness', 'Fade', [True, 0.5]]]
            world = list(child[14][0][0])
            world[12] = []
            child[14].append([world, 4, 13, [], [], ['Hi', True, 'Arial', 12, 0, False, False,
                                                     [1, 1, 1], 0, 0, 1, False, 4]])
            actions = p[6][0][1][1][7]
            actions[2][6].pop()
            actions.extend([[3, 9, None, 510, 0, None, [[1, [2]], [12, 'story.json']]],
                            [3, 10, None, 511, 0, None, [[1, [2]], [1, [2]]]],
                            [-1, 11, None, 512, 0, None],
                            [0, 12, None, 513, 0, None, [[3, 0], [1, [2]]]]])
        self.mutate(change)

    def test_early_flat_export_and_preview(self):
        self.make_early()
        result = self.run_tool(local_preview=True, archive=True)
        report = result.report
        self.assertEqual(report['export_schema'], 'legacy-46')
        self.assertEqual(report['generated_global_uids'], {'Keys': 14, 'Fetch': 15})
        self.assertEqual(report['compatibility']['affected_instances']['scene_effects'], 1)
        self.assertEqual(report['preview']['disabled_actions'], {'request-url': 1})
        self.assertEqual(report['preview']['validation'], report['validation'])
        with zipfile.ZipFile(result.folder/report['c3p']) as original, \
             zipfile.ZipFile(result.folder/report['preview']['c3p']) as preview:
            self.assertIn('files/story.json', preview.namelist())
            self.assertNotIn('files/package.json', preview.namelist())
            self.assertNotIn('files/readme.txt', preview.namelist())
            self.assertEqual(json.loads(preview.read('project.c3proj'))['properties']['zFar'], 10000)
            layout = json.loads(preview.read('layouts/First.json'))
            self.assertEqual(layout['effectTypes'][0]['instance']['parameters'], {'brightness': 0.5})
            child = layout['layers'][0]['subLayers'][0]
            self.assertEqual(child['effectTypes'], [dict(effectId='pixellate', name='Pixels',
                                                         instance=dict(isEnabled=False, parameters={'size':3}))])
            props = child['instances'][1]['properties']
            self.assertEqual((props['wrapping'], props['text-direction'], props['origin']), ('character', 'ltr', 'center'))
            self.assertIs(props['initially-visible'], False)
            actions = json.loads(preview.read('eventSheets/Logic.json'))['events'][1]['actions']
            self.assertIs(actions[4].pop('disabled'), True)
            self.assertEqual(actions, json.loads(original.read('eventSheets/Logic.json'))['events'][1]['actions'])
            self.assertEqual(actions[2]['parameters']['repeat-count'], '1')
            self.assertEqual(actions[5]['parameters'], {'reset-static':False})
            self.assertNotIn('disabled', actions[3])
        with zipfile.ZipFile(result.folder/report['zip']) as z:
            self.assertIn(report['preview']['c3p'], z.namelist())

    def test_early_effect_reference_or_dynamic_name_prevents_removal(self):
        self.make_early()
        for expr in ([3], [1, [3, 306]]):
            self.mutate(lambda p: p[6][0][1][1][7][-1][6][1].__setitem__(1, expr))
            self.assertNotIn('compatibility', self.run_tool().report)

    def test_explicit_addon_package(self):
        self.make_early()
        addons = self.base/'local'
        addons.mkdir()
        path = addons/'effect.c3addon'
        def addon(dest, ident):
            with zipfile.ZipFile(dest, 'w') as z:
                z.writestr('addon.json', json.dumps({'is-c3-addon':True, 'type':'effect', 'id':ident,
                           'name':'Demo', 'author':'Test', 'version':'1.0.0.0', 'file-list':['addon.json']}))
        addon(path, 'DemoFX')
        r = self.run_tool(addons=path)
        self.assertEqual(r.report['local_addons'], {'DemoFX':'1.0.0.0'})
        self.assertEqual(r.report['missing_addons'], ['DemoBounce'])
        with zipfile.ZipFile(r.folder/r.report['c3p']) as z:
            self.assertEqual(z.read('addons/effect/DemoFX.c3addon'), path.read_bytes())
        other = addons/'copy.c3addon'
        addon(other, 'DemoFX')
        self.assertIn('多个同 ID', self.run_tool(addons=addons, status='failed').text)
        addon(other, 'Other')
        self.assertIn('不匹配', self.run_tool(addons=other, status='failed').text)

    def test_early_requires_declared_file_and_well_formed_plugin(self):
        self.make_early()
        (self.root/'story.json').unlink()
        self.assertIn('story.json', self.run_tool(status='failed').text)
        self.mutate(lambda p: p[2][0].pop())
        self.assertIn('插件结构', self.run_tool(status='failed').text)

    def test_function_expression_and_string_return(self):
        js = '''self.C3_ExpressionFuncs = [p => {
            const f0 = p._GetNode(0).GetBoundMethod();
            const f1 = p._GetNode(1).GetBoundMethod();
            return () => (f0(f1()) + 2);
        }];'''
        exp = Expressions(js, [], [], {}, set(), {'Title':2, 'Count':1}, 'Tools')
        self.assertEqual(exp.render([0, [5,'Title'], [5,'Count']]), '(Tools.Title(Tools.Count) & 2)')
        with self.assertRaises(ValueError):
            exp.render([0, [5,'Missing'], [5,'Count']])

    def test_zero_argument_function_in_comparison_and_preview(self):
        scripts = self.root/'scripts'
        table = scripts/'objRefTable.js'
        table.write_text(table.read_text('utf8').replace('Demo]', 'Demo, C3.Plugins.System.Cnds.CompareVar]'), 'utf8')
        (scripts/'c3runtime.js').write_text('''self.C3_ExpressionFuncs = [
            () => 5, p => {const f0 = p._GetNode(0).GetBoundMethod(); return () => (f0() + 1);}
        ];''', 'utf8')

        def change(p):
            nodes = p[6][0][1]
            nodes[1][6][0] = [-1, 4, None, 0, False, False, False, 311, None,
                              [[11, 306], [8, 0], [7, [1, [5, 'LineCount']]]]]
            nodes[1][7][0][6] = [[0, [0]]]
            nodes.append([4, ['LineCount', 1, [], True, False, False], False, None, 415, 1, [], []])
        self.mutate(change)
        result = self.run_tool(local_preview=True)
        for filename in (result.report['c3p'], result.report['preview']['c3p']):
            with zipfile.ZipFile(result.folder/filename) as project:
                events = json.loads(project.read('eventSheets/Logic.json'))['events']
                self.assertEqual(events[1]['conditions'][0]['parameters']['value'], '(Functions.LineCount + 1)')
                self.assertEqual(events[2]['functionParameters'], [])

    def test_legacy_compatibility_copy_preserves_events_and_nested_instances(self):
        self.make_legacy()
        r = self.run_tool(archive=True)
        self.assertIsNone(r.report['release'])
        self.assertEqual(r.report['target_release'], 49502)
        self.assertEqual(r.report['generated_global_uids'], {'Keys': 8})
        copy = r.report['compatibility']
        self.assertEqual(copy['affected_instances'], {'effects': 1, 'behaviors': 1})
        self.assertEqual(copy['validation'], r.report['validation'])
        with zipfile.ZipFile(r.folder/r.report['c3p']) as main, zipfile.ZipFile(r.folder/copy['c3p']) as z:
            project = json.loads(z.read('project.c3proj'))
            self.assertEqual(project['uniqueId'], copy['unique_id'])
            self.assertNotEqual(project['uniqueId'], json.loads(main.read('project.c3proj'))['uniqueId'])
            self.assertEqual(json.loads(main.read('project.c3proj'))['uniqueId'], 'demo-id')
            self.assertEqual(project['properties']['fullscreenMode'], 'letterbox-integer-scale')
            self.assertEqual(project['rootFileFolders']['icon']['items'][0]['icon-info']['purpose'], 'loading-logo')
            self.assertNotIn('files/readme.txt', z.namelist())
            self.assertEqual({a['id'] for a in project['usedAddons']}, {'Sprite','Keyboard','Tween','brightness'})
            self.assertIn(b'DemoBounce', main.read('objectTypes/Dot.json'))
            self.assertNotIn(b'DemoBounce', z.read('objectTypes/Dot.json'))
            self.assertIn(b'TestGlow', main.read('layouts/First.json'))
            inst = json.loads(z.read('layouts/First.json'))['layers'][0]['subLayers'][0]['instances'][0]
            self.assertEqual(inst['uid'], 7)
            self.assertEqual(list(inst['behaviors']), ['Transition'])
            self.assertEqual(inst['effects'], {'Light': {'isEnabled':True, 'parameters':{'brightness':0.75}}})
            self.assertEqual(main.read('eventSheets/Logic.json'), z.read('eventSheets/Logic.json'))
            actions = json.loads(z.read('eventSheets/Logic.json'))['events'][1]['actions']
            self.assertIs(actions[1]['parameters']['use-timescale'], True)
            self.assertEqual(actions[2]['parameters']['property'], 'offsetWidth')
            self.assertEqual(actions[2]['parameters']['ease'], 'easeincubic')
        with zipfile.ZipFile(r.folder/r.report['zip']) as z:
            self.assertEqual(z.read(copy['c3p']), (r.folder/copy['c3p']).read_bytes())

    def add_text_instances(self, legacy):
        if legacy:
            self.make_legacy(', C3.Plugins.Text, C3.Behaviors.Anchor')

        def add(p):
            plugin = [8, False] + [True]*17 + [1]
            p[2][0].append(plugin if legacy else plugin + ['Text', '', True, True])
            p[2][1].append([9, 1] if legacy else [9, 1, 'Anchor'])
            index = len(p[3])
            p[3].append(['Caption', 8, False, [], 0, 0, None, None, [['Dock', 9, 651, 0]],
                         False, False, 650, [], None, index, None])
            layer = p[5][0][9][0][20][0] if legacy else p[5][0][10][0]
            for code in (0, 1):
                world = list(layer[14][0][0])
                world[12 if legacy else 13] = []
                props = ['Test', True, 'Arial', 12, 0, False, False, [0, 0, 0], 0, 0, 1, code, -1, True, 0, False]
                row = [world, index, 50 + code, [], [[0, 0, code, code, True]], props]
                layer[14].append(row if legacy else row + [''])
        self.mutate(add)

    def test_legacy_text_and_anchor_ordinals_in_compatibility_copy(self):
        self.add_text_instances(True)
        result = self.run_tool()
        for filename in (result.report['c3p'], result.report['compatibility']['c3p']):
            with zipfile.ZipFile(result.folder/filename) as z:
                layer = json.loads(z.read('layouts/First.json'))['layers'][0]['subLayers'][0]
                captions = layer['instances'][1:]
                self.assertEqual([x['properties']['text-direction'] for x in captions], ['ltr', 'rtl'])
                self.assertEqual([x['properties']['wrapping'] for x in captions], ['character', 'character'])
                anchors = [x['behaviors']['Dock']['properties'] for x in captions]
                self.assertEqual([x['right-edge'] for x in anchors], ['none', 'window-right'])
                self.assertEqual([x['bottom-edge'] for x in anchors], ['none', 'window-bottom'])

    def test_r495_text_options_and_invalid_preview_value(self):
        self.add_text_instances(False)
        result = self.run_tool()
        project = result.folder/result.report['project']
        layout = project.parent/'layouts/First.json'
        data = json.loads(layout.read_text('utf8'))
        props = [i['properties'] for i in data['layers'][0]['instances'][1:]]
        self.assertEqual([x['text-direction'] for x in props], ['ltr', 'rtl'])
        self.assertEqual([x['wrapping'] for x in props], ['cjk', 'cjk'])
        props[0]['text-direction'] = 'auto'
        layout.write_text(json.dumps(data), 'utf8')
        r = self.run_tool(project, status='failed', inspect=True)
        self.assertIn('Caption UID 50', r.text)
        self.assertIn('text-direction', r.text)

    def test_referenced_addons_are_not_removed(self):
        self.make_legacy(', C3.Behaviors.DemoBounce.Exps.Speed')
        r = self.run_tool()
        self.assertNotIn('compatibility', r.report)
        self.assertEqual(len(list(r.folder.glob('*.c3p'))), 1)

    def test_legacy_inspect_and_incompatible_schema(self):
        self.make_legacy()
        self.run_tool(inspect=True, status='inspect')
        self.mutate(lambda p: p[5][0][9][0].pop())
        self.assertIn('图层结构', self.run_tool(status='failed').text)

    def test_inspect_and_repack(self):
        self.run_tool(self.root/'data.json', status='inspect', inspect=True)
        first = self.run_tool()
        path = first.folder/first.report['c3p']
        second = self.run_tool(path)
        self.assertEqual(second.report['input_type'], 'project')
        with zipfile.ZipFile(path) as left, zipfile.ZipFile(second.folder/second.report['c3p']) as right:
            self.assertEqual(left.namelist(), right.namelist())
            for n in left.namelist():
                self.assertEqual(left.read(n), right.read(n))
        self.run_tool(first.folder/first.report['project'], status='inspect', inspect=True)

    def test_zip_and_reference_do_not_replace_export(self):
        ref = self.run_tool()
        self.mutate(lambda p: p.__setitem__(16, '1.0.0.8'))
        src = self.base/'wrapped.zip'
        with zipfile.ZipFile(src, 'w') as z:
            for q in self.root.rglob('*'):
                if q.is_file():
                    z.write(q, 'www/'+q.relative_to(self.root).as_posix())
        result = self.run_tool(src, reference=ref.folder/ref.report['c3p'])
        self.assertEqual(result.report['version'], '1.0.0.8')
        self.assertEqual(result.report['reference']['version'], '1.0.0.0')
        self.mutate(lambda p: p.__setitem__(31, 'different-id'))
        self.assertIn('uniqueId', self.run_tool(status='failed', reference=ref.folder/ref.report['c3p']).text)

    def test_unsupported_ace_and_else_are_quarantined(self):
        def change(p):
            nodes = p[6][0][1]
            nodes[1][7][0][1] = 1000
            nodes.append([0, 0, False, None, 400, 0, [[-1, 4, None, 0, False, False, False, 401, None]], []])
        self.mutate(change)
        table = self.root/'scripts/objRefTable.js'
        table.write_text(table.read_text('utf8').replace('Demo]', 'Demo,C3.Plugins.System.Cnds.Else]'), 'utf8')
        r = self.run_tool(status='partial')
        self.assertEqual(r.report['omitted_blocks'], 2)
        self.assertTrue((r.folder/'unresolved-events.json').is_file())
        self.assertEqual(r.report['validation']['project_events'], {'variables':1})

    def test_missing_assets_and_invalid_crops_do_not_publish(self):
        self.mutate(lambda p: p[3][0][7][0][7][0].__setitem__(2, 200))
        self.assertIn('裁切越界', self.run_tool(status='failed').text)
        (self.root/'images/atlas.png').unlink()
        self.assertIn('缺少图集', self.run_tool(status='failed').text)

    def test_invalid_names_and_nested_paths(self):
        self.mutate(lambda p: p[3][0].__setitem__(0, '../escape'))
        self.run_tool(status='failed')
        self.assertFalse((self.base/'escape.json').exists())
        src = self.base/'bad.c3p'
        with zipfile.ZipFile(src, 'w') as z:
            z.writestr('../project.c3proj', '{}')
        self.run_tool(src, status='failed')

    def test_sparse_table_cannot_shift_indices(self):
        with self.assertRaises(ValueError):
            refs_from('self.C3_GetObjectRefTable=function(){return [C3.Plugins.Sprite,,C3.Plugins.Arr];}')

    def test_string_concatenation_and_arithmetic_share_compiled_function(self):
        js = '''self.C3_ExpressionFuncs = [p => {
            const v0 = p._GetNode(0).GetVar();
            const v1 = p._GetNode(1).GetVar();
            return () => (v0.GetValue() + v1.GetValue());
        }];'''
        pool = Expressions(js, [], [], {11:'A', 12:'B', 13:'C'}, {11})
        self.assertEqual(pool.render([0, [3,11], [3,12]]), '(A & B)')
        self.assertEqual(pool.render([0, [3,13], [3,12]]), '(C + B)')

    def test_reference_folder_layout_and_extension(self):
        ref = self.run_tool()
        project = ref.folder/ref.report['project']
        root = project.parent
        doc = json.loads(project.read_text('utf8'))
        doc['objectTypes'] = dict(items=[], subfolders=[dict(name='Shapes', items=['Dot'], subfolders=[])])
        (root/'objectTypes/Shapes').mkdir()
        (root/'objectTypes/Dot.json').rename(root/'objectTypes/Shapes/Dot.json')
        doc['usedAddons'][0]['bundled'] = True
        project.write_text(json.dumps(doc), 'utf8')
        (root/'addons/plugin').mkdir(parents=True)
        (root/'addons/plugin/Sprite.c3addon').write_bytes(b'test-only')
        result = self.run_tool(reference=project)
        with zipfile.ZipFile(result.folder/result.report['c3p']) as z:
            self.assertIn('objectTypes/Shapes/Dot.json', z.namelist())
            self.assertEqual(z.read('addons/plugin/Sprite.c3addon'), b'test-only')
