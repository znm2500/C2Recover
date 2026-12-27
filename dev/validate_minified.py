"""Usage: python dev/validate_minified.py www reference.capx result-folder [...]"""
import sys, json, zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from model import Model
from reader import find_data
from sidmatch import calls, original, evidence, SECTIONS
from events import children


def validate(source,ref,folder):
    m=Model(find_data(source),reference=ref)
    m.references_needed()
    before=original(ref,m.warn)[1]
    held=evidence(m,held=True)
    data=json.loads((folder/'reference-map.json').read_text('utf-8'))
    refs=data['refs']
    rows={x['index']:x for x in data['usage']}
    report=json.loads((folder/'report.json').read_text('utf-8'))
    cap=folder/report['capx']
    after=original(cap,m.warn)[1]
    counts=Counter()
    differences=[]
    for sheet,bid,kind,sid,row,params in calls(m.sheets):
        key=(str(bid),kind,str(sid))
        if key not in after and kind=='condition' and any(e[0]==0 and e[1] and e[4]==bid for sh in m.sheets for e in children(sh[1])):
            continue
        out=after[key]
        item=rows[row[1]]
        assert out.get('id')==str(item['editor_id']),key
        args=out.findall('param')
        if len(args)==len(params)+1 and item['result'].startswith('lunarray_LiteTween.'):
            assert args[-1].text=='""' and args[-1].get('name')=='Tag'
            counts['default_tags']+=1
        else:
            assert len(args)==len(params),key
        assert len({a.get('id') for a in args})==len(args)
        counts[kind]+=1
        if item['result'].startswith('Spritefont2.'):
            counts['spritefont_calls']+=1
        if bid%5==0 and before.get(key) is not None:
            old=before[key]
            counts['held_xml_calls']+=1
            def signature(node):
                return node.get('id'),node.get('behavior'),[a.get('id') for a in node.findall('param')]
            if signature(out)!=signature(old):
                differences.append([sheet,bid,sid,signature(old),signature(out)])
    for sheet in m.sheets:
        for e in children(sheet[1]):
            if e[0]==0 and not e[2] and any(c[3] for c in e[5][1:]):
                counts['misplaced_trigger']+=1
    check={}
    for kind in SECTIONS:
        items={i:x for i,x in held.items() if rows[i]['kind']==kind}
        check[kind]=dict(distinct=len(items),agreed=sum(set(v)=={refs[i]} for i,v in items.items()),
                         calls=sum(sum(v.values()) for v in items.values()),correct=sum(v[refs[i]] for i,v in items.items()))
    result=dict(holdout='block SID % 5 == 0',matched_reference_votes=check,xml_counts=dict(counts),
                held_xml_differences=differences,conflicts=[i for i,v in rows.items() if v['conflicts']])
    (folder/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf-8')
    print(folder,json.dumps(result,ensure_ascii=False)[:1400])
    return refs


if __name__=='__main__':
    source,ref,*folders=map(Path,sys.argv[1:])
    tables=[validate(source,ref,f) for f in folders]
    assert tables and all(t==tables[0] for t in tables)

