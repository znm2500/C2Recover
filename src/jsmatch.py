"""Read C2 registration expressions statically. No JavaScript is evaluated."""
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
import re, json, hashlib

import tree_sitter as ts
import tree_sitter_javascript as javascript

_LANGUAGE = ts.Language(javascript.language())
_ASSIGN = ts.Query(_LANGUAGE, """
(assignment_expression left: (_) @left right: (_) @right)
(variable_declarator name: (_) @left value: (_) @right)
""")
_INSTANCE_CALL = ts.Query(_LANGUAGE, """
(call_expression
  function: (member_expression object: (this) property: (property_identifier) @method)
  arguments: (arguments) @args)
""")
_GROUPS = dict(condition="cnds", action="acts", expression="exps")


def _name(node):
    if node.type == 'identifier':
        return node.text.decode()
    if node.type not in ('member_expression','subscript_expression'):
        return ''
    prop = node.child_by_field_name('property') or node.child_by_field_name('index')
    if not prop or prop.type not in ('string', 'property_identifier'):
        return ''
    obj = _name(node.child_by_field_name('object'))
    return obj + '.' + prop.text.decode().strip('"\'') if obj else ''


def _scope(node):
    while node and node.type not in ('function_expression','function_declaration','program','arrow_function'):
        node = node.parent
    return node


def _assignments(root):
    for _, match in ts.QueryCursor(_ASSIGN).matches(root):
        lhs, rhs = match['left'][0], match['right'][0]
        key = _name(lhs)
        if key:
            yield key, rhs



def _fingerprint(rhs, params):
    body = rhs.child_by_field_name('body').text.decode('utf8','replace')
    body = re.sub(r'//[^\n]*|/\*.*?\*/', '', body, flags=re.S)
    body = re.sub(r'\s+', '', body)
    body = body.replace('true','!0').replace('false','!1')
    names = [n.text.decode() for n in params.named_children if n.type=='identifier']
    return len(names),body


def _methods(scope, group_names, owner):
    """Follow prototype aliases and both new Cnds() and legacy object literals."""
    aliases = {}

    found = defaultdict(dict)
    classes = {}
    for key, rhs in _assignments(scope):
        if _scope(rhs.parent) != scope:
            continue
        first, dot, tail = key.partition('.')
        dest = aliases.get(first, first) + dot + tail if dot else key
        if rhs.type == 'function_expression':
            base, _, method = dest.rpartition('.')
            params = rhs.child_by_field_name('parameters')
            if base and params:
                found[base][method] = _fingerprint(rhs, params)
        elif rhs.type == 'new_expression':
            base, _, group = dest.rpartition('.')
            constructor = rhs.child_by_field_name('constructor')
            if group in group_names and constructor and base == owner:
                classes[group_names[group]] = _name(constructor) + '.prototype'
        elif rhs.type in ('identifier','member_expression','subscript_expression'):
            name = _name(rhs)
            head, sep, tail = name.partition('.')
            aliases[key] = aliases.get(head, head) + sep + tail
        else:
            aliases.pop(key, None)

    result = {}
    for group, label in group_names.items():
        base = owner + '.' + group
        result[label] = found.get(classes.get(label, base), {})
    for label in _GROUPS.values():
        result.setdefault(label,{})
    return result


def _scopes(src, groups, owners):
    root = ts.Parser(_LANGUAGE).parse(src).root_node
    scopes = {}
    common = defaultdict(set)
    for key, rhs in _assignments(root):
        if rhs.type in ('function_expression','new_expression','object') and '.prototype.' in key:
            head, suffix = key.split('.prototype.', 1)
            if head in owners and suffix.split('.')[0] in groups:
                scopes.setdefault(head, _scope(rhs.parent))
        if rhs.type not in ('member_expression','subscript_expression'):
            continue
        name = _name(rhs)
        head, _, prop = name.rpartition('.')
        if prop == 'prototype' and head in owners:
            scope = _scope(rhs)
            scopes[head] = scope
        elif prop in groups:
            common[(_scope(rhs), head)].add(prop)
    for owner, scope in scopes.items():
        yield owner, _methods(scope, groups, owner+'.prototype'), scope.text
    for (scope, head), fields in common.items():
        if fields and len(fields) == len(groups) and scope not in scopes.values():
            methods = _methods(scope, groups, head)
            if all(methods[group] for group in groups.values()) and sum(map(len,methods.values())) >= 3:
                yield 'Common', methods, scope.text


def _symbol(row):
    return re.sub(r"""\[["']([\w$]+)["']\]""",r'.\1',row['runtime_symbol'])


def _runtime(text, rows):
    groups, owners = {}, set()
    for row in rows:
        sym = _symbol(row)
        owner, _, suffix = sym.partition('.prototype.')
        owners.add(owner)
        if row['kind'] in _GROUPS:
            groups[suffix.split('.')[0]] = _GROUPS[row['kind']]
    return dict((owner,(methods, body)) for owner,methods,body in _scopes(text.encode(),groups,owners))


def _library(html5):
    for path in [html5/'commonace.js',html5/'system.js',*html5.glob('plugins/*/runtime.js'),*html5.glob('behaviors/*/runtime.js')]:
        if not path.is_file():
            continue
        src = path.read_bytes()
        if path.name == 'runtime.js':
            m = re.search(rb'cr\.(?:plugins_|behaviors)\.([\w$]+)\s*=\s*function',src)
            if not m:
                continue
            full = m.group(0).split(b'=')[0].decode().strip()
            name = m.group(1).decode()
        else:
            full, name = 'cr.system_object','System'
        groups = {k:k for k in _GROUPS.values()}
        for owner, methods, body in _scopes(src,groups,{full}):
            if owner == 'Common' and path.name != 'commonace.js':
                continue
            yield ('Common' if owner == 'Common' else name), methods, body

def _terms(src):
    src = re.sub(rb'//[^\n]*|/\*.*?\*/', b'',src,flags=re.S)
    return set(re.findall(rb'[a-zA-Z_$][a-zA-Z_0-9$]{2,}',src)) - set(b'this function return prototype true false else null undefined case break while continue default'.split())

def _scores(runtime,library,kinds):
    sets={name:set(body["terms"]) if isinstance(body,dict) else {_digest(w) for w in _terms(body)} for name,(_,body) in library.items()}
    freq=Counter(w for words in sets.values() for w in words)
    for owner,(methods,body) in runtime.items():
        if owner not in kinds:
            continue
        terms={_digest(w) for w in _terms(body)}
        def score(name):
            shared=terms & sets[name]
            return sum(1/freq[w]**0.5 for w in shared)/max(1,len(terms)*len(sets[name])**.48)**.5
        yield owner, sorted(((round(score(name),3),name) for name in kinds[owner] if name in sets),reverse=True)



@lru_cache(maxsize=4096)
def _shape(body):
    body = re.sub(r'assert2\([^;]*;','',body)
    body = re.sub(r'(\d+)\.0(?!\d)',r'\1',body)
    body = re.sub(r'cr\.(?=\w+\()', '',body)
    body = re.sub(r'if\(([^()]*)\)',r'\1',body)
    body = re.sub(r'\[["\'](\w+)["\']\]',r'.\1',body)
    tags = set(re.findall(r'[A-Za-z_$][\w$]{3,}',body)) - {'this','return','else'}
    shape = re.sub(r'(?:return|var|else|if|for|while|function|break|continue|new)','',body)
    shape = re.sub(r'[\w$]+',lambda m:m[0] if m[0].isdigit() else '@',shape)
    shape = re.sub('[{};,]','',shape)
    return _digest(shape.encode()), tags, Counter(re.findall(r'\.|@|===|!==|==|!=|!!|[-/%+*<>]|\[|\d+|\(',shape))


def _sim(xs,ys):
    a, x = xs
    b, y = ys
    if a > b or a+1 < b:
        return -100
    s,t,c = _shape(x)
    u,v,d = y["shape"] if isinstance(y,dict) else _shape(y)
    if s == u:
        return 9 + min(len(t&v),4) - 4*(a!=b)
    overlap = 2*sum((c&d).values()) / max(1,sum(c.values())+sum(d.values()))
    return 12*overlap - 5 + min(2*len(t&v),6) - 4*(a!=b)


def _align(actual,expected,known):
    """Align ordered definitions with gaps for deleted methods. Compare best
    complete paths, so an uncertain deletion does not shift later assignments."""
    if not expected or not actual:
        return {}
    left,right = list(actual),list(expected)
    matrix = []
    for short in left:
        fixed = known.get(short,short if short in expected else None)
        matrix.append([20 if fixed==name else -100 if fixed else
                       _sim(actual[short],expected[name]) for name in right])

    def paths(matrix):
        result = [[0]*(len(right)+1)]
        for row in matrix:
            prev = result[-1]
            best = [prev[0]-4]
            for j,score in enumerate(row):
                best.append(max(best[-1],prev[j+1]-4,prev[j]+score))
            result.append(best)
        return result

    forward = paths(matrix)
    back = paths([r[::-1] for r in matrix[::-1]])
    answers = {}
    for i,short in enumerate(left):
        scores = sorted(((forward[i][j]+val+back[-i-2][-j-2],name,val)
                          for j,(name,val) in enumerate(zip(right,matrix[i]))),reverse=True)
        best,name,val = scores[0]
        if best < forward[-1][-1]-.01 or val < 1.5:
            continue
        answers[short] = [n for s,n,_ in scores if s >= best-1.2]
    return answers


def _identify(runtime,library,rows,catalog):
    kinds={r['runtime_symbol']:catalog[r['kind']+'s'] for r in rows if r['kind'] in ('plugin','behavior')}
    owners={}
    for owner,scores in _scores(runtime,library,kinds):
        methods,body=runtime[owner]
        ranked=[]
        for value,name in scores:
            other,source=library[name]
            # A short plugin often has few unrenamed words. Penalise impossible
            # method counts and reward matching surviving method structure.
            fits = sum(max([_sim(func,target) for target in other[k].values()]+[0]) / 10
                       for k,group in methods.items() for func in group.values())
            count = sum(map(len,methods.values()))
            ranked.append((value * (.6+.4*fits/max(1,count)),name))
        ranked.sort(reverse=True)
        if ranked and ranked[0][0]>.08:
            owners[owner]=[name for value,name in ranked if value>=ranked[0][0]*.95]
    for owner in runtime:
        if owner not in kinds:
            owners[owner]=['Common' if owner=='Common' else 'System']
    return owners


def _resolve(runtime,library,rows,catalog):
    owners = _identify(runtime,library,rows,catalog)
    lookup,known={},{}
    for owner in ['Common',*(o for o in owners if o!='Common')]:
        if len(owners.get(owner,[]))!=1 or owners[owner][0] not in library:
            continue
        name=owners[owner][0]
        source=library[name][0]
        for kind,methods in runtime[owner][0].items():
            choices=_align(methods,source[kind],known)
            for short,values in choices.items():
                lookup[owner,kind,short]=values
                if owner=='Common' and len(values)==1:
                    known[short]=values[0]
    _enhance(runtime,library,owners,lookup)
    result={}
    for r in rows:
        sym = _symbol(r)
        owner, _, suffix = sym.partition('.prototype.')
        names=owners.get(owner,[])
        if r['kind'] not in _GROUPS:
            result[r['index']]=names
        elif len(names)==1:
            kind=_GROUPS[r['kind']]
            short=suffix.split('.')[-1]
            vals=lookup.get((owner,kind,short),[])
            if owner in runtime and short not in runtime[owner][0][kind] and names[0] in catalog['plugins']:
                vals=lookup.get(('Common',kind,short),[])
            result[r['index']]=[names[0]+'.'+kind+'.'+n for n in vals]
    return result


def _digest(data):
    return hashlib.sha256(data).hexdigest()[:32]


_TRIGGER = r'\.trigger\([\w$.]+\.prototype\.[\w$]+\.([\w$]+),'
_SETTER = r'\.(set_(?:int|float|any|string))\('
_TOKENS = ('++','--','+=','-=','!==','<','toLowerCase','toUpperCase','""','&&','||','===','1e9','/2','||0')
INDEX = Path(__file__).with_name('signatures.json')


def signature_index(*roots):
    result = {}
    for root in roots:
        for name,methods,body in _library(root):
            groups = {}
            for kind, funcs in methods.items():
                group = groups[kind] = {}
                for key,(arity,code) in funcs.items():
                    shape,tags,counts = _shape(code)
                    group[key] = (arity,dict(shape=[shape,sorted(tags),counts],
                        members=sorted(_members(code)), tokens=[t for t in _TOKENS if t in code],
                        setters=re.findall(_SETTER,code), triggers=re.findall(_TRIGGER,code)))
            result[name] = (groups,dict(fields=_fields(body),terms=sorted(_digest(w) for w in _terms(body))))
    return result


def bundled_library():
    library = json.loads(INDEX.read_bytes())
    for groups,_ in library.values():
        for group in groups.values():
            for _,features in group.values():
                shape,tags,counts = features['shape']
                features['shape'] = (shape,set(tags),Counter(counts))
    return library


def match(text, rows, catalog, html5):
    if not rows or any(not row.get('runtime_symbol') for row in rows):
        return {}
    runtime=_runtime(text, rows)
    library = bundled_library()
    if html5:
        library.update({name:(methods,body) for name,methods,body in _library(Path(html5))})
    result = _resolve(runtime,library,rows,catalog)
    _helpers(text,rows,result,runtime)
    return result

@lru_cache(maxsize=128)
def _fields(body):
    # Keys in savegame JSON and browser event properties survive Closure.
    text = re.sub(r'\s+', '', body.decode('utf-8','replace'))
    text = re.sub(r'\[["\']([\w$]+)["\']\]',r'.\1',text)
    result = defaultdict(set)
    for key, prop in re.findall(r"""(?:[{,])["']?([\w$]+)["']?:this\.([\w$]+)(?=[,}])""", text):
        result[key].add(prop)
    for prop, key in re.findall(r'\.([\w$]+)=[\w$]+\.(pointerId|identifier)\b',text):
        result[key].add(prop)
    return {k:next(iter(v)) for k,v in result.items() if len(v)==1}


def _members(body):
    return set(re.findall(r'\.([\w$]+)',re.sub(r'\[["\']([\w$]+)["\']\]',r'.\1',body)))


def _setters(runtime, library, owners, lookup):
    hits=defaultdict(Counter)
    for (owner, kind, short), values in lookup.items():
        if kind!='exps' or len(values)!=1:
            continue
        name=owners[owner][0]
        x=runtime[owner][0][kind][short][1]
        y=library[name][0][kind][values[0]][1]
        a=re.findall(r'\.([\w$]+)\(',x)
        b=y['setters'] if isinstance(y,dict) else re.findall(_SETTER,y)
        if a and b:
            hits[a[0]][b[0]]+=1
    return {a:n for a,v in hits.items() for n,c in v.most_common(1) if c>=2 and c>sum(v.values())*.8}


def _enhance(runtime,library,owners,lookup):
    setters=_setters(runtime,library,owners,lookup)
    vote=defaultdict(set)
    for (owner, kind, short),values in lookup.items():
        if len(values)==1:
            vote[short].add(values[0])
    triggers=defaultdict(set)
    for (owner, kind, short),values in lookup.items():
        name=owners[owner][0]
        actual,src=runtime[owner]
        expected,standard=library[name]
        f,g=_fields(src),standard['fields'] if isinstance(standard,dict) else _fields(standard)
        aliases={f[key]:g[key] for key in f.keys() & g.keys()}
        aliases.update(setters)
        if len(values)>1:
            x=actual[kind][short][1]
            props=_members(x)
            translated={aliases.get(p,p) for p in props}
            def bonus(n):
                y=expected[kind][n][1]
                matches=translated.intersection(y['members'] if isinstance(y,dict) else _members(y))
                tokens=y['tokens'] if isinstance(y,dict) else y
                return (3*(n in vote[short])+3*len(matches)+
                        2*sum((token in x) and (token in tokens) for token in _TOKENS))
            scores = sorted(((bonus(n),n) for n in values),reverse=True)
            if scores[0][0]>=scores[1][0]+2:
                lookup[owner,kind,short]=[scores[0][1]]
        if kind=='acts' and len(lookup[owner,kind,short])==1:
            x=actual[kind][short][1]
            y=expected[kind][lookup[owner,kind,short][0]][1]
            pat=r'\.trigger\([\w$.]+\.prototype\.[\w$]+\.([\w$]+),'
            left,right=re.findall(pat,x),y['triggers'] if isinstance(y,dict) else re.findall(pat,y)
            if len(left)==len(right):
                for a,b in zip(left,right):
                    triggers[owner,'cnds',a].add(b)
    for key,values in triggers.items():
        if len(values)==1 and values.issubset(lookup.get(key,())):
            lookup[key]=list(values)


def _sprite_animation_action(body, method, code):
    """Trace the single argument within the Sprite scope, even after renaming."""
    root = ts.Parser(_LANGUAGE).parse(body).root_node
    if root.has_error:
        return None
    functions = defaultdict(list)
    for key, rhs in _assignments(root):
        if '.' in key and rhs.type == 'function_expression':
            functions[key.rsplit('.', 1)[1]].append(rhs)
    if len(functions[method]) != 1:
        return None
    action = functions[method][0]
    params = action.child_by_field_name('parameters')
    if _fingerprint(action, params) != (1, code) or len(params.named_children) != 1:
        return None
    arg = re.escape(params.named_children[0].text.decode())
    fields = _fields(body)
    # The savegame key cas names the speed field. Direction uses the same input.
    if 'cas' in fields:
        speed = re.escape(fields['cas'])
        magnitude = rf'\{{this\.{speed}=(?:[\w$]+\.)?[\w$]+\({arg}\)[;,]'
        direction = rf'this\.[\w$]+=\(?(?:{arg}>=0|0<={arg})\)?(?=[;,}}])'
        if re.match(magnitude + direction, code):
            return 'Sprite.acts.SetAnimSpeed'

    # A frame setter queues the input. Only follow a unique, directly called
    # instance helper that consumes that field and clamps the same frame index.
    queued = re.match(rf'\{{this\.([\w$]+)={arg}[;,]', code)
    calls = [m['method'][0].text.decode() for _, m in ts.QueryCursor(_INSTANCE_CALL).matches(action)
             if not m['args'][0].named_child_count and _scope(m['method'][0]) == action]
    if not queued or len(calls) != 1 or len(functions[calls[0]]) != 1:
        return None
    helper = functions[calls[0]][0]
    if (_scope(helper.parent) != _scope(action.parent) or
            helper.child_by_field_name('parameters').named_child_count):
        return None
    # Compare whole assignments. A string literal or a nested function that
    # happens to mention the same frame array is not evidence of a frame change.
    writes = defaultdict(set)
    for _, match in ts.QueryCursor(_ASSIGN).matches(helper):
        left, right = match['left'][0], match['right'][0]
        if _scope(left) == helper:
            field = re.sub(r'\s+', '', left.text.decode())
            writes[field].add(re.sub(r'\s+', '', right.text.decode()))
    pending = 'this.' + queued[1]
    if '-1' not in writes.get(pending, ()):
        return None
    convert = re.compile(r'(?:[\w$]+\.)?[\w$]+\(' + re.escape(pending) + r'\)')
    for frame, values in writes.items():
        if not re.fullmatch(r'this\.[\w$]+', frame) or not any(map(convert.fullmatch, values)):
            continue
        if 'f' in fields and frame != 'this.' + fields['f']:
            continue
        if any(re.fullmatch(r'this\.[\w$]+\.frames\.length-1', v) for v in values):
            return 'Sprite.acts.SetAnimFrame'
    return None


def _helpers(text, rows, answers, runtime):
    # Resolve ambiguous wrappers by looking through the called helper. No
    # minified identifier or object-table position is stable across builds.
    for row in rows:
        i = row['index']
        symbol = _symbol(row)
        owner,_,tail=symbol.partition('.prototype.')
        if not tail or owner not in runtime or row['kind'] not in _GROUPS:
            continue
        group=_GROUPS[row['kind']]
        methods,body=runtime[owner]
        method=tail.split('.')[-1]
        if method not in methods[group]:
            continue
        count,code=methods[group][method]
        values=answers.get(i,[])
        if (values and values[0].startswith('Browser.acts.') and 'window.open(' in code
                and 'window.location=' not in code and 'window.parent.location=' not in code):
            answers[i]=['Browser.acts.GoToURLWindow']
        if not values and row['kind']=='action' and '["default"]' in body.decode('utf8','replace'):
            constructor = next((r for r in rows if r['runtime_symbol']==owner),None)
            if (constructor and answers.get(constructor['index'])==['lunarray_LiteTween']
                    and method==next(iter(methods[group])) and count==2 and
                    re.search(r'\.[\w$]+=this\.[\w$]+=!1;this\.[\w$]+=1==[\w$]+;this\.[\w$]+\(',code)):
                answers[i]=['lunarray_LiteTween.acts.Start']
        if len(values)<2:
            continue
        selected=None
        if count==1 and set(values)=={'Sprite.acts.SetAnimFrame','Sprite.acts.SetAnimSpeed'}:
            selected=_sprite_animation_action(body,method,code)
        elif set(values)=={'System.exps.lerp','System.exps.cosp'}:
            wrapper=re.search(r'\.\w+\(([\w$]+)\(',code)
            if wrapper:
                fn=re.escape(wrapper[1])
                linear=(r'(?:\bfunction\s+'+fn+r'|(?<![\w$.])'+fn+r'\s*=\s*function)\s*'
                        r'\(([\w$]+),([\w$]+),([\w$]+)\)\s*\{\s*return\s+\1\+\(\2-\1\)\*\3;?\}')
                if re.search(linear,text):
                    selected='System.exps.lerp'
        elif all(v.startswith(('System.exps.canvastolayer','System.exps.layertocanvas')) for v in values):
            helper=re.search(r'\?[\w$]+\.([\w$]+)\(',code)
            if helper:
                pat=r'\.prototype\.'+re.escape(helper[1])+r'=function\(([\w$]+),([\w$]+),[\w$]+,[\w$]+\)\{([^{}]{0,350})'
                matches=list(re.finditer(pat,text))
                if len(matches)==1:
                    a,b,src=matches[0].groups()
                    if 'devicePixelRatio' in src and all(p+'*=' in src for p in (a,b)):
                        selected=next((v for v in values if '.canvastolayer' in v),None)
        elif all(v.startswith('Touch.exps.Absolute') for v in values):
            axis=re.search(r'touches\[[\w$]+\]\.([xy])\b',code)
            if axis and re.search(r'=this\.[\w$]+\([\w$]+\)',code) and 'Math.floor' not in code:
                selected='Touch.exps.Absolute'+axis[1].upper()+'ForID'
        elif set(values)=={'System.cnds.While','System.cnds.Repeat'}:
            if count==0 and 'for(' in code and not re.search(r'for\([^;]*;[^;]*<',code):
                selected='System.cnds.While'
        if selected in values:
            answers[i]=[selected]

