"""Translate C3 runtime events and generated expression functions without executing JS."""
import json
import re
import textwrap
from collections import Counter

import tree_sitter as ts
import tree_sitter_javascript as js
from reader import expect

LANGUAGE = ts.Language(js.language())


def entry(seq, index):
    expect(type(index) is int and 0 <= index < len(seq), f'索引越界 {index}')
    return seq[index]


def walk(rows):
    for row in rows:
        yield row
        if row[0] in (0, 3, 4) and len(row) > 8:
            yield from walk(row[8])


def stats(sheets):
    count = Counter(blocks=0, conditions=0, actions=0, variables=0, scripts=0)
    for _, rows in sheets:
        for row in walk(rows):
            if row[0] in (0, 4):
                count.update(blocks=1, conditions=len(row[6]), actions=len(row[7]))
            elif row[0] in (1, 5):
                count['variables' if row[0] == 1 else 'scripts'] += 1
    return dict(count)


def text(node):
    return node.text.decode('utf-8')


def field(node, name):
    part = node.child_by_field_name(name)
    expect(part is not None, f'缺少 JS 字段 {name}')
    return part


def extract_table(src, marker, kind):
    start = re.search(marker, src)
    if not start:
        return []
    tree = ts.Parser(LANGUAGE).parse(src[start.end():].lstrip().encode())
    node = tree.root_node.descendant_for_byte_range(0, 1)
    while node and node.type != kind:
        node = node.parent
    if not node or node.has_error:
        return []
    if kind == 'array':
        # A sparse table would shift all subsequent indices.
        expect(not re.search(r'\[\s*,|,\s*,', ''.join(text(c) if not c.is_named else 'x'
               for c in node.children if c.type != 'comment')), '不支持稀疏的 C3 引用表')
    return [n for n in node.named_children if n.type != 'comment']


def refs_from(src):
    table = extract_table(src, r'\bC3_GetObjectRefTable\b[^;]*?\breturn\s*(?=\[)', 'array')
    return [re.sub(r'^(?:(?:self|globalThis)\.)?C3\.', '', text(n)) for n in table]


def scripts_from(src):
    out = {}
    for method in extract_table(src, r'\bscriptsInEvents\s*=\s*(?=\{)', 'object'):
        if method.type == 'method_definition':
            name = text(field(method, 'name')).strip('"\'')
            body = text(field(method, 'body'))[1:-1].strip('\r\n')
            out[name] = textwrap.dedent(body).splitlines()
    return out


def var_info(row):
    val = row[3]
    return dict(name=row[1], type=entry(('number', 'string', 'boolean'), row[2]),
                initialValue=str(val).lower() if isinstance(val, bool) else str(val),
                comment='', sid=row[6])


class Expressions:
    """Only map known AST shapes. Numeric pool indices have meaning within one export."""
    def __init__(self, runtime, refs, objects, variables, string_vars, functions=None, namespace='Functions'):
        self.pool = extract_table(runtime, r'\bC3_ExpressionFuncs\s*=\s*(?=\[)', 'array')
        self.refs, self.objects, self.variables = refs, objects, variables
        self.string_vars = string_vars
        self.functions = functions or {}
        self.namespace = namespace

    def is_string(self, node, bindings):
        # The compiler folds string concatenation into JS '+' where the operand
        # types are known. C3 uses '&' for the corresponding editor expression.
        if node.type == 'parenthesized_expression':
            return self.is_string(node.named_children[0], bindings)
        if node.type == 'binary_expression' and text(field(node, 'operator')) == '+':
            return any(self.is_string(field(node, side), bindings) for side in ('left', 'right'))
        if node.type == 'ternary_expression':
            return all(self.is_string(field(node, side), bindings) for side in ('consequence', 'alternative'))
        if node.type != 'call_expression':
            return node.type == 'string'
        key = text(field(node, 'function'))
        if key.endswith('.toString'):
            return True
        binding = bindings.get(key.split('.')[0])
        if not binding:
            return False
        kind = binding[0]
        if kind in (0, 1, 2):
            return bool(binding[{0:4, 1:3, 2:2}[kind]])
        if kind == 3:
            return binding[1] in self.string_vars
        if kind == 5:
            return self.functions.get(binding[1]) == 2
        if kind == 4:
            return entry(self.refs, binding[1]).split('.')[-1].lower() in {
                'left', 'mid', 'right', 'lowercase', 'uppercase', 'str', 'trim', 'replace',
                'tokenat', 'zeropad', 'projectversion', 'layoutname', 'projectname', 'newline'}
        return False

    def render(self, data):
        func = entry(self.pool, data[0])
        expect(func.type == 'arrow_function', '表达式池格式不支持')
        body = field(func, 'body')
        bindings = {}
        if body.type == 'statement_block':
            for stmt in body.named_children:
                if stmt.type == 'return_statement':
                    body = field(stmt.named_children[0], 'body')
                    break
                match = re.fullmatch(r'const\s+(\w+)\s*=\s*\w+\._GetNode\((\d+)\)(?:\.(?:GetBoundMethod|GetVar)\(\))?;?', text(stmt))
                expect(match, '表达式节点绑定无法识别')
                bindings[match[1]] = entry(data[1:], int(match[2]))
        return self.convert(body, bindings)

    def bound(self, row, args):
        kind = row[0]
        if kind == 3:
            return self.variables[row[1]]
        if kind == 5:
            expect(self.functions.get(row[1]) in (1, 2, 3), '找不到有返回值的函数')
            name = self.namespace + '.' + row[1]
        elif kind == 4:
            name = entry(self.refs, row[1]).split('.')[-1]
        else:
            obj = entry(self.objects, row[1])
            name = obj[0] + '.'
            if kind == 2:
                return name + entry(obj[3], row[3])[2]
            if kind == 0:
                name += row[2] + '.'
                ref = row[3]
            else:
                expect(kind == 1, '暂不支持此函数表达式')
                ref = row[2]
            name += entry(self.refs, ref).split('.')[-1]
        # C3 expressions omit parentheses for zero arguments, even though the
        # exported runtime invokes the bound JS method with an empty argument list.
        return name + ('(' + ', '.join(args) + ')' if args else '')

    def convert(self, node, bindings):
        cv = lambda n: self.convert(n, bindings)
        t = node.type
        if t == 'identifier' and text(node) == 'Infinity':
            return 'infinity'
        if t == 'member_expression' and text(node) == 'Math.PI':
            return 'pi'
        if t == 'parenthesized_expression':
            return cv(node.named_children[0])
        if t == 'number':
            return text(node)
        if t == 'string':
            val = json.loads(text(node))
            return '"' + val.replace('"', '""').replace('\r\n', '\n').replace('\n', '" & newline & "') + '"'
        if t == 'unary_expression' and text(field(node, 'operator')) in ('-', '+'):
            return text(field(node, 'operator')) + cv(field(node, 'argument'))
        if t == 'binary_expression':
            op = text(field(node, 'operator'))
            op = {'===': '=', '!==': '<>', '==': '=', '!=': '<>', '&&': '&', '||': '|', '**': '^'}.get(op, op)
            expect(op in ('+', '-', '*', '/', '%', '^', '=', '<>', '<', '>', '>=', '<=', '&', '|'), '未知表达式运算符')
            left, right = cv(field(node, 'left')), cv(field(node, 'right'))
            if op == '+' and self.is_string(node, bindings):
                op = '&'
            return f'({left} {op} {right})'
        if t == 'ternary_expression':
            condition, yes, no = (cv(field(node, k)) for k in ('condition', 'consequence', 'alternative'))
            return f'({condition} ? {yes} : {no})'
        expect(t == 'call_expression', f'不支持表达式 {t}')
        func = field(node, 'function')
        key = text(func)
        args = [cv(n) for n in field(node, 'arguments').named_children]
        if key.endswith('.toString'):
            return 'str(' + cv(field(func, 'object')) + ')'
        owner, _, method = key.partition('.')
        if owner in bindings:
            expect(method in ('', 'GetValue', 'ExpObject', 'ExpInstVar', 'ExpInstVar_Family', 'ExpBehavior'), '未知表达式调用')
            return self.bound(bindings[owner], args)
        operators = {'add': '+', 'subtract': '-', 'multiply': '*', 'divide': '/', 'and': '&', 'or': '|', 'Math.pow': '^'}
        if key in operators and len(args) == 2:
            return f'({args[0]} {operators[key]} {args[1]})'
        if key in ('C3.toRadians', 'C3.toDegrees'):
            return args[0]
        name = {'C3.lerp': 'lerp', 'C3.clamp': 'clamp', 'C3.distanceTo': 'distance', 'C3.angleTo': 'angle',
                **{'Math.' + k: k for k in ('sin', 'cos', 'tan', 'abs', 'round', 'ceil', 'floor', 'min', 'max', 'sqrt')}}.get(key)
        expect(name, f'未知表达式函数 {key[:50]}')
        return name + '(' + ', '.join(args) + ')'


class Events:
    def __init__(self, project, catalog, refs, runtime, scripts, sid, namespace='Functions'):
        self.objects, self.catalog, self.refs, self.sid = project[3], catalog['ace'], refs, sid
        self.scripts = scripts_from(scripts)
        self.omitted = []
        self.variables = {}
        string_vars = set()
        functions = {}
        for _, rows in project[6]:
            for row in walk(rows):
                if row[0] == 4:
                    functions[row[1][0]] = row[1][1]
                declarations = [row] if row[0] == 1 else row[1][2] if row[0] == 4 else []
                for var in declarations:
                    self.variables[var[6]] = var[1]
                    if var[2] == 1:
                        string_vars.add(var[6])
        self.expressions = Expressions(runtime, refs, self.objects, self.variables, string_vars, functions, namespace)

    def parameter(self, param, owner, choices):
        kind = param[0]
        if kind == 13:
            return [self.parameter(item, owner, {}) for item in param[1:]]
        v = param[1]
        if kind in (0, 1, 5, 7, 20):
            return self.expressions.render(v)
        if kind in (2, 12):
            return dict(path=v[0] if kind == 2 else v)
        if kind in (3, 18):
            return choices[str(v)]
        if kind == 4:
            return entry(self.objects, v)[0]
        if kind in (6, 8, 9, 16):
            return v
        if kind == 10:
            return entry(entry(self.objects, owner)[3], v)[2]
        if kind == 11:
            return self.variables[v]
        raise ValueError(f'未知参数类型 {kind}')

    def ace(self, row, condition):
        owner, ref, behavior = row[:3]
        sid = row[7 if condition else 3]
        pos = 9 if condition else 6
        params = row[pos] if len(row) > pos else []
        if owner == -2 and not condition:
            return dict(callFunction=ref, sid=sid, parameters=[self.parameter(x, owner, {}) for x in params])
        key = entry(self.refs, ref)
        expect(('.Cnds.' if condition else '.Acts.') in key, f'引用类型不符 {key}')
        ident, keys, choices = self.catalog[key]
        # Earlier exports omit trailing parameters now required by the editor.
        # Use editor literals here, never synthetic indices in the expression pool.
        defaults = {}
        if len(params) < len(keys):
            defaults = {
                'Plugins.System.Acts.Wait': {'use-timescale': True},
                'Plugins.System.Acts.ResetGlobals': {'reset-static': False},
                'Plugins.Sprite.Acts.Spawn': {'template-name': '""'},
                'Behaviors.Tween.Acts.TweenOneProperty': {'repeat-count': '1'},
                'Behaviors.Tween.Acts.TweenTwoProperties': {'repeat-count': '1'},
                'Plugins.Sprite.Cnds.PickDistance': {'z': '0', 'pick-all-tied': False},
                'Plugins.Sprite.Cnds.PickInstVarHiLow': {'pick-all-tied': False},
                'Plugins.Text.Cnds.PickInstVarHiLow': {'pick-all-tied': False},
            }.get(key, {})
        expect(keys[len(params):] == list(defaults) and len(params) <= len(keys), f'{key} 参数数量不符')
        result = dict(id=ident, objectClass='System' if owner == -1 else entry(self.objects, owner)[0], sid=sid)
        if behavior:
            result['behaviorType'] = behavior
        if params or defaults:
            result['parameters'] = {k: self.parameter(par, owner, choices.get(k, {})) for k, par in zip(keys, params)}
            result['parameters'].update(defaults)
        if condition and row[5]:
            result['isInverted'] = True
        return result

    def event(self, row, sheet):
        kind = row[0]
        if kind == 1:
            return dict(eventType='variable', isStatic=row[4], isConstant=row[5], **var_info(row))
        if kind == 2:
            return dict(eventType='include', includeSheet=row[1])
        if kind == 5:
            key = entry(self.refs, row[1])
            return dict(eventType='script', language='javascript', script=self.scripts[key.split('.')[-1]])
        if kind == 3:
            out = dict(eventType='group', disabled=False, title=row[1][1], description='', isActiveOnStart=row[1][0], sid=row[4])
        else:
            expect(kind in (0, 4), f'未知事件类型 {kind}')
            out = dict(eventType='block', conditions=[self.ace(x, True) for x in row[6]],
                       actions=[self.ace(x, False) for x in row[7]], sid=row[4])
            if row[2]:
                out['isOrBlock'] = True
            if kind == 4:
                name, ret, params, _, copy_picked, async_ = row[1]
                out.update(eventType='function-block', functionName=name, functionDescription='', functionCategory='',
                           functionReturnType=entry(('none', 'number', 'string', 'any'), ret),
                           functionCopyPicked=copy_picked, functionIsAsync=async_, functionParameters=[var_info(v) for v in params])
        if len(row) > 8:
            out['children'] = self.rows(sheet, row[8])
        return out

    def rows(self, sheet, nodes):
        result = []
        skipped = False
        for row in nodes:
            try:
                if skipped and row[0] == 0 and row[6]:
                    expect(entry(self.refs, row[6][0][1]) != 'Plugins.System.Cnds.Else', '前置事件已隔离')
                result.append(self.event(row, sheet))
                skipped = False
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                skipped = True
                self.omitted.append(dict(sheet=sheet, reason=str(exc), event=row))
        return result

    def sheet(self, name, nodes):
        return dict(name=name, events=self.rows(name, nodes), sid=self.sid())
