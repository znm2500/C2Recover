"""Package the verified executable and sources separately. Only explicit files are included."""
from pathlib import Path
import hashlib,zipfile,tempfile,sys,subprocess,os,json

base=Path(__file__).resolve().parents[1]
portable=['ConstructRecover.exe','使用说明.txt','Mapping.md']
source=['build.ps1','requirements.txt','README.md','Mapping.md','使用说明.txt',
        'tests/test_minified.py','tests/test_installed.py','dev/validate_minified.py','src/jsmatch.py','src/minified.py','src/sidmatch.py','tests/examples.py','tests/test_recover.py','tests/test_addons.py','dev/icon.py',
        'dev/sample_check.py','dev/release_check.py','dev/package.py','dev/collect.cjs','dev/effects.py','dev/editor_check.cjs',
        'src/addons.py','src/addon_export.py','src/compat.py','src/c2_check.py','src/catalog.json','src/signatures.json','src/events.py','src/icon.ico','src/main.py',
        'src/recover_cli.py','tests/test_cli.py',
        'src/desktop.py','src/ui_theme.py','src/layers.png','tests/test_desktop.py',
        'src/c3.py','src/c3_events.py','src/c3_catalog.json','tests/test_c3.py',
        'src/local_components.py','src/model.py','src/project.py','src/reader.py','src/recover_app.py']


console = ['ConstructRecover-CLI.exe', '使用说明.txt', 'Mapping.md']
skill = {
    'construct-recover/SKILL.md': 'skills/construct-recover/SKILL.md',
    'construct-recover/agents/openai.yaml': 'skills/construct-recover/agents/openai.yaml',
    'construct-recover/references/c2-format.md': 'skills/construct-recover/references/c2-format.md',
    'construct-recover/references/c2-preview.md': 'skills/construct-recover/references/c2-preview.md',
    'construct-recover/references/mapping.md': 'Mapping.md',
    'construct-recover/scripts/ConstructRecover-CLI.exe': 'ConstructRecover-CLI.exe',
}
source.extend(path for path in skill.values() if path.startswith('skills/'))

library = sorted(f.relative_to(base).as_posix() for f in (base/'C2Components').rglob('*') if f.is_file())
portable.extend(library)
source.extend(library)

def check_console(exe, root, game, game3):
    request = dict(action='recover', inputs=[str(game), str(game3)], output=str(root/'CLI 结果'),
                   local_preview=True, zip=True)
    proc = subprocess.run([exe, '--request', '-'], input=json.dumps(request, ensure_ascii=False).encode('utf-8'),
                          capture_output=True, check=True, cwd=root, timeout=120,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    data = json.loads(proc.stdout.decode('utf-8'))
    assert not proc.stderr and data['ok'] and data['counts']['ok'] == 2
    c2, c3 = data['results']
    assert c2['validation']['project_files'] == 10 and c3['validation']['source_event_ids_matched'] == 4
    assert c2['entry'].endswith('.capx') and c3['entry'].endswith('.c3p') and c3['files']['preview']
    for item in (c2, c3):
        assert all(Path(path).is_file() for path in item['files'].values())
        assert json.loads(Path(item['files']['report']).read_text('utf-8'))['status'] == 'ok'
    verify = subprocess.run([exe, '--json', '--inspect', c2['entry'], c3['entry'], '-o', root/'检查'],
                            capture_output=True, check=True, cwd=root, timeout=120,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    projects = json.loads(verify.stdout.decode('utf-8'))['results']
    assert [item['engine'] for item in projects] == ['C2', 'C3']
    assert all(item['input_type']=='project' and item['status']=='inspect' and not item['entry'] for item in projects)


def build(filename, files):
    entries = files if isinstance(files, dict) else {name: name for name in files}
    assert len(entries) == len(files)
    output=base/filename
    with tempfile.TemporaryDirectory(dir=base,prefix='package-') as temp:
        stage=Path(temp)/filename
        with zipfile.ZipFile(stage,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for n, source_name in entries.items():
                src=base/source_name
                assert src.is_file() and src.resolve().is_relative_to(base)
                assert not n.lower().endswith(('.capx','.caproj','.c3p','.c3proj','.c3addon','.ogg'))
                if n.lower().endswith('skill.md'):
                    assert source_name == 'skills/construct-recover/SKILL.md' and files in (source, skill)
                z.write(src,n)
        with zipfile.ZipFile(stage) as z:
            assert z.testzip() is None and z.namelist()==list(entries)
            z.extractall(Path(temp)/'unpacked')
            for n, source_name in entries.items():
                assert (base/source_name).read_bytes()==(Path(temp)/'unpacked'/n).read_bytes()
        if filename.endswith('Source.zip'):
            subprocess.run([sys.executable,'-B','-X','utf8','-m','unittest','discover','-s','tests'],
                           check=True,cwd=Path(temp)/'unpacked',timeout=120, env={**os.environ,'PYTHONPATH':''})
        else:
            sys.path.insert(0,str(base/'tests'))
            from examples import orbital
            from test_c3 import demo
            game=orbital(Path(temp)/'Demo'/'www')
            game3=demo(Path(temp)/'Demo3')
            unpacked = Path(temp)/'unpacked'
            if files is portable:
                extracted=Path(temp)/'unpacked'/'ConstructRecover.exe'
                subprocess.run([extracted,'--quiet','--zip',game,game3],check=True,cwd=extracted.parent,
                               creationflags=subprocess.CREATE_NO_WINDOW,timeout=120)
                report=json.loads(next((game.parent/'C2-Recovered').rglob('report.json')).read_text(encoding='utf-8'))
                assert report['status']=='ok' and report['validation']['project_files']==10
                report=json.loads(next((game3.parent/'C3-Recovered').rglob('report.json')).read_text(encoding='utf-8'))
                assert report['status']=='ok' and report['validation']['source_event_ids_matched']==4
            else:
                executable, = unpacked.rglob('ConstructRecover-CLI.exe')
                check_console(executable, Path(temp), game, game3)
        stage.replace(output)
    print(filename,len(files),output.stat().st_size,hashlib.sha256(output.read_bytes()).hexdigest())


if __name__=='__main__':
    build('ConstructRecover-Windows-x64.zip',portable)
    build('ConstructRecover-CLI-Windows-x64.zip', console)
    build('ConstructRecover-Skill-Windows-x64.zip', skill)
    build('ConstructRecover-Source.zip',source)
