"""Join export call sites to editor IDs without importing project content."""
from collections import defaultdict, Counter
import re
from xml.etree import ElementTree as ET
from c2_check import project_files
from events import children, BUILTIN

SECTIONS = {'action':'acts', 'condition':'cnds', 'expression':'exps'}


def calls(sheets):
    for sheet, items, *_ in sheets:
        for block in children(items):
            if block[0] != 0:
                continue
            for kind, rows, sid, args in (('condition',block[5],7,9), ('action',block[6],3,5)):
                for row in rows:
                    yield sheet, block[4], kind, row[sid], row, row[args] if len(row)>args else []


def expressions(x):
    if isinstance(x,list) and x:
        if isinstance(x[0],int) and x[0] in (19,20,22):
            offset = {19:1,20:2,22:3}[x[0]]
            if len(x)>offset and type(x[offset]) is int:
                yield x[offset],x
        for child in x:
            yield from expressions(child)


def definition(db, owner, section, behavior=False):
    if owner=='System':
        return {**BUILTIN['system'][section], **db['system'][section]}
    common = {} if behavior else {**BUILTIN['common'][section], **db['common'][section]}
    return {**common, **db['behaviors' if behavior else 'plugins'].get(owner,{}).get(section,{})}


def ace_id(spec):
    return spec[0] if isinstance(spec,(list,tuple)) else spec


def original(path, warn):
    behaviors, blocks = {}, {}
    with project_files(path) as (name,read):
        root=ET.fromstring(read(name))
        for b in root.iter('behavior-type'):
            if b.get('sid') and b.find('behavior') is not None:
                behaviors[int(b.get('sid'))]=b.find('behavior').get('id')
        for entry in root.findall('event-folder//event-sheet'):
            try:
                tree=ET.fromstring(read('Event sheets/'+entry.text))
            except (OSError,ET.ParseError) as exc:
                warn(f'无法读取参考事件表 {entry.text} {exc}')
                continue
            for block in tree.iter('event-block'):
                for kind in ('condition','action'):
                    for node in block.findall(kind+'s/'+kind):
                        key=(block.get('sid'),kind,node.get('sid'))
                        blocks[key]=node if key not in blocks else None
    return behaviors,blocks


def expression_names(model, param, text):
    # Only accept an unambiguous, ordered expression list. Ignore quoted literals.
    nodes=list(expressions(param))
    if not nodes or not text:
        return []
    text=re.sub(r'"(?:[^"]|"")*"',' ',text)
    words=list(re.finditer(r'[\w]+',text))
    tokens=[]
    for word in words:
        before=text[:word.start()].rstrip()
        after=text[word.end():].lstrip()
        if after.startswith('.') or word[0].isdigit():
            continue
        if before.endswith('.') or after.startswith('(') or word[0].lower() in SYSTEM_VALUES:
            tokens.append((word[0],before.endswith('.')))
    if len(tokens)!=len(nodes):
        return []
    result=[]
    for (idx,x),(fn,dotted) in zip(nodes,tokens):
        if (x[0]!=19)!=dotted:
            return []
        if dotted:
            info=model.ref_objects.get(model.objects[x[1]][11])
            if not info:
                return []
            if x[0]==22:
                owner=next((model.sid_behaviors.get(b[2]) for b in model.objects[x[1]][8] if b[0]==x[2]),None)
                names=model.db['behaviors'].get(owner,{}).get('exps',[])
            else:
                owner=info[0]
                names=list(model.db['plugins'].get(owner,{}).get('exps',[]))+COMMON_VALUES
        else:
            owner='System'
            names=SYSTEM_VALUES
        choices={n for n in names if n.casefold()==fn.casefold()}
        if len(choices)!=1:
            return []
        result.append((idx,owner+'.exps.'+choices.pop()))
    return result


SYSTEM_VALUES=set('''int float str len random sqrt abs round floor ceil sin cos tan asin acos atan exp ln log10
max min dt timescale wallclocktime time tickcount objectcount fps loopindex distance angle scrollx scrolly
newline lerp qarp cubic cosp windowwidth windowheight uppercase lowercase clamp layerscale layeropacity
layerscalerate layerparallaxx layerparallaxy layerindex layoutscale layoutangle layerangle layoutwidth
layoutheight find findcase left right mid tokenat tokencount replace trim pi layoutname renderer rendererdetail
anglediff choose rgb projectversion projectname anglelerp anglerotate zeropad cpuutilisation viewportleft
viewporttop viewportright viewportbottom loadingprogress unlerp canvassnapshot urlencode urldecode
canvastolayerx canvastolayery layertocanvasx layertocanvasy savestatejson imagememoryusage regexsearch
regexreplace regexmatchcount regexmatchat infinity setbit togglebit getbit originalwindowwidth originalwindowheight'''.split())
COMMON_VALUES='X Y dt Width Height BBoxLeft BBoxTop BBoxRight BBoxBottom Angle Count PickedCount UID IID AsJSON Opacity LayerNumber LayerName ZIndex'.split()


def evidence(model, held=False):
    votes=defaultdict(Counter)
    if not model.reference:
        return votes
    behaviors,blocks=original(model.reference,model.warn)
    model.sid_behaviors=behaviors
    if not held:
        for obj in model.objects:
            info=model.ref_objects.get(obj[11])
            if info:
                votes[obj[1]][info[0]]+=1
            for _,index,sid,*_ in obj[8]:
                if sid in behaviors:
                    votes[index][behaviors[sid]]+=1
    for _,bid,kind,sid,row,params in calls(model.sheets):
        if (bid%5==0)!=held:
            continue
        node=blocks.get((str(bid),kind,str(sid)))
        if node is None or node.get('behavior','')!=(row[2] or ''):
            continue
        if row[0]==-1:
            owner='System'
            if node.get('type')!='System':
                continue
        else:
            obj=model.objects[row[0]]
            info=model.ref_objects.get(obj[11])
            if not info or info[1]!=node.get('type'):
                continue
            owner=info[0]
            if row[2]:
                targets=[obj]+[model.objects[g[0]] for g in model.groups if row[0] in g[1:]]
                owners={behaviors.get(b[2]) for o in targets for b in o[8] if b[0]==row[2]}
                if len(owners)!=1 or None in owners:
                    continue
                owner=owners.pop()
        section=SECTIONS[kind]
        args=node.findall('param')
        if len(args)!=len(params):
            continue
        matches=[k for k,v in definition(model.db,owner,section,row[2]).items()
                 if str(ace_id(v))==node.get('id')]
        if len(matches)==1:
            votes[row[1]][owner+'.'+section+'.'+matches[0]]+=1
            for param,arg in zip(params,args):
                for idx,name in expression_names(model,param,arg.text):
                    votes[idx][name]+=1
    return votes

