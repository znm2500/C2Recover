"""Package the verified executable and sources separately. Only explicit files are included."""
from pathlib import Path
import hashlib,zipfile,tempfile,sys,subprocess,shutil,os,json

base=Path(__file__).resolve().parents[1]
portable=['ConstructRecover.exe','使用说明.txt','Mapping.md']
source=['build.ps1','requirements.txt','README.md','Mapping.md','使用说明.txt',
        'tests/test_minified.py','tests/test_installed.py','dev/validate_minified.py','src/jsmatch.py','src/minified.py','src/sidmatch.py','tests/examples.py','tests/test_recover.py','tests/test_addons.py','dev/icon.py',
        'dev/sample_check.py','dev/release_check.py','dev/package.py','dev/collect.cjs','dev/effects.py','dev/editor_check.cjs',
        'src/addons.py','src/addon_export.py','src/compat.py','src/c2_check.py','src/catalog.json','src/signatures.json','src/events.py','src/icon.ico','src/main.py',
        'src/desktop.py','src/ui_theme.py','src/layers.png','tests/test_desktop.py',
        'src/c3.py','src/c3_events.py','src/c3_catalog.json','tests/test_c3.py',
        'src/local_components.py','src/model.py','src/project.py','src/reader.py','src/recover_app.py']


library = sorted(f.relative_to(base).as_posix() for f in (base/'C2Components').rglob('*') if f.is_file())
portable.extend(library)
source.extend(library)

def build(filename,files):
    output=base/filename
    with tempfile.TemporaryDirectory(dir=base,prefix='package-') as temp:
        stage=Path(temp)/filename
        with zipfile.ZipFile(stage,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for n in files:
                src=base/n
                assert src.is_file() and src.resolve().is_relative_to(base)
                assert not n.lower().endswith(('.capx','.caproj','.c3p','.c3proj','.c3addon','.ogg','skill.md'))
                z.write(src,n)
        with zipfile.ZipFile(stage) as z:
            assert z.testzip() is None and z.namelist()==files
            z.extractall(Path(temp)/'unpacked')
            for n in files:
                assert (base/n).read_bytes()==(Path(temp)/'unpacked'/n).read_bytes()
        if filename.endswith('Source.zip'):
            subprocess.run([sys.executable,'-B','-X','utf8','-m','unittest','discover','-s','tests'],
                           check=True,cwd=Path(temp)/'unpacked',timeout=120)
        else:
            sys.path.insert(0,str(base/'tests'))
            from examples import orbital
            from test_c3 import demo
            game=orbital(Path(temp)/'Demo'/'www')
            game3=demo(Path(temp)/'Demo3')
            extracted=Path(temp)/'unpacked'/'ConstructRecover.exe'
            subprocess.run([extracted,'--quiet','--zip',game,game3],check=True,cwd=extracted.parent,
                           creationflags=subprocess.CREATE_NO_WINDOW,timeout=120)
            report=json.loads(next((game.parent/'C2-Recovered').rglob('report.json')).read_text(encoding='utf-8'))
            assert report['status']=='ok' and report['validation']['project_files']==10
            report=json.loads(next((game3.parent/'C3-Recovered').rglob('report.json')).read_text(encoding='utf-8'))
            assert report['status']=='ok' and report['validation']['source_event_ids_matched']==4
        stage.replace(output)
    print(filename,len(files),output.stat().st_size,hashlib.sha256(output.read_bytes()).hexdigest())


if __name__=='__main__':
    build('ConstructRecover-Windows-x64.zip',portable)
    build('ConstructRecover-Source.zip',source)
