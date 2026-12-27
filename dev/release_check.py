"""Run the actual standalone executable against isolated fixtures and an optional real export."""
from pathlib import Path
import tempfile,subprocess,sys,shutil,json,zipfile,hashlib,os
import xml.etree.ElementTree as ET
base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/'tests'));sys.path.insert(0,str(base/'src'))
from examples import orbital,banner,tile_demo,pack,addon_demo
from c2_check import project_files,check
from reader import open_input
from test_c3 import demo as c3_demo


def run(exe,paths,save,flags=('--quiet','--zip'),expected=0):
    code=subprocess.run([exe,*flags,'-o',save,*paths],cwd=exe.parent,creationflags=subprocess.CREATE_NO_WINDOW,timeout=300)
    assert code.returncode==expected,(code.returncode,expected)
    results=[(p.parent,json.loads(p.read_text('utf-8'))) for p in save.glob('*/report.json')]
    assert len(results)==len(paths)
    for folder,report in results:
        if report['status']=='failed':
            assert report['errors'] and not list(folder.rglob('*.capx')) and not list(folder.rglob('*.caproj'))
        elif report['engine']=='C3':
            assert report['status']=='ok' and not report.get('omitted_blocks')
            with zipfile.ZipFile(folder/report['c3p']) as project, zipfile.ZipFile(folder/report['zip']) as z:
                assert project.testzip() is None and z.testzip() is None
                assert z.read(report['c3p'])==(folder/report['c3p']).read_bytes()
                assert json.loads(project.read('project.c3proj'))['runtime']=='c3'
                assert len(project.namelist())==report['validation']['project_files']
                for name in project.namelist():
                    assert project.read(name)==((folder/report['project']).parent/name).read_bytes(),name
                for key in ('compatibility', 'preview'):
                    if key in report:
                        copy = report[key]
                        assert copy['validation'] == report['validation']
                        assert z.read(copy['c3p']) == (folder/copy['c3p']).read_bytes()
                        with zipfile.ZipFile(folder/copy['c3p']) as fork:
                            assert fork.testzip() is None
                            assert json.loads(fork.read('project.c3proj'))['uniqueId'] != report['unique_id']
        elif report['status']=='ok':
            assert report['validation']['additional_sids']==[]
            assert report['validation']['moved_events']==[]
            assert report['validation']['disabled_nodes']==0
            with zipfile.ZipFile(folder/report['capx']) as px,zipfile.ZipFile(folder/report['zip']) as z:
                assert z.testzip() is None and px.testzip() is None
                assert len(px.namelist())==report['validation']['project_files']
                assert not any(n.endswith(('.py','.exe','.dll','.cmd','.ps1','SKILL.md')) for n in z.namelist())
                for name in px.namelist():
                    rel=report['project'].split('/')[0]+'/'+name
                    assert px.read(name)==z.read(rel)==(folder/rel).read_bytes(),name
                pack_info=report.get('addon_pack',{})
                if pack_info.get('archive'):
                    assert pack_info['archive'] not in z.namelist()
                    with zipfile.ZipFile(folder/pack_info['archive']) as addons:
                        manifest=json.loads(addons.read('manifest.json'))
                        assert manifest['included']==pack_info['available'] and manifest['missing']==pack_info['missing']
                        assert set(addons.namelist())==set(manifest['sha256'])|{'安装说明.txt','manifest.json'}
                        for entry,digest in manifest['sha256'].items():
                            assert hashlib.sha256(addons.read(entry)).hexdigest()==digest
                            assert entry not in z.namelist() and entry not in px.namelist()
        print(report['title'] if 'title' in report else folder.name,report['status'],report.get('source_events'),report.get('errors',[])[:1],flush=True)
    return results


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='ConstructRecover 单独验证 ') as td:
        wd=Path(td);exe=wd/'ConstructRecover.exe';shutil.copyfile(base/'ConstructRecover.exe',exe)
        game=wd/'素材';game.mkdir();x=orbital(game/'Demo'/'www');y=banner(game/'标语');z=tile_demo(game/'Tile')
        paths=[pack(x,game/'太空 测试.zip'),y/'data.js',z,pack(c3_demo(game/'C3'),game/'C3.zip'),
               pack(addon_demo(game/'扩展'),game/'扩展.zip')]
        results=run(exe,paths,wd/'batch',('--smoke-gui','--zip'))
        [(folder,c3)]=[(f,r) for f,r in results if r['engine']=='C3']
        assert c3['validation']['source_event_ids_matched']==4
        run(exe,[folder/c3['c3p']],wd/'repack')
        [(folder,r)]=[(f,r) for f,r in results if r['title']=='Addon Demo']
        assert r['addon_pack']['complete'] and r['addon_pack']['archive']=='Addon Demo-Addons.zip'
        assert r['addon_pack']['available']=={'plugins':['UT_MoblieKeyboard'],'effects':['demo_shader']}
        [(folder,r)]=run(exe,[paths[-1]],wd/'optout',('--zip','--quiet','--no-addon-pack'))
        assert 'archive' not in r['addon_pack'] and not list(folder.rglob('*-Addons.zip'))
        bad=banner(game/'bad');(bad/'objrefs.js').unlink()
        results=run(exe,[bad,x.parent],wd/'batch2',expected=1)
        assert {r['status'] for folder,r in results}=={'failed','ok'}
        for index,arg in enumerate(sys.argv[1:]):
            src=Path(arg).resolve()
            local=wd/('第三方样本'+str(index))/'www'
            with open_input(src) as data:
                shutil.copytree(data.parent,local)
            source=local/data.name
            before={f:hashlib.sha256(f.read_bytes()).digest() for f in local.rglob('*') if f.is_file()}
            entry=local.parent if data.name.lower() in ('data.js','data.json') else source
            [(path,r)]=run(exe,[entry],wd/('full'+str(index)),('--quiet','--zip','--local-preview'))
            assert all(hashlib.sha256(f.read_bytes()).digest()==h for f,h in before.items())
            assert len(before)==len([f for f in local.rglob('*') if f.is_file()])
            if r['engine']=='C3':
                assert 'preview' in r and not r['unknown_properties']
                print('real C3 export',len(before),'unchanged source files',r['validation']['source_event_ids_matched'],'event IDs')
                continue
            with project_files(path/r['capx']) as (name,read):
                report,_=check(name,read,source)
                assert report==r['validation']
            print('real export',len(before),'unchanged source files',report['values_matched'],'values',report['source_event_ids_matched'],'event IDs',report['project_files'],'project files',len(r['guards']),'protected functions')
    print('standalone verification OK')
