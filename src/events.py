"""Convert C2 event models and expressions, using per-export reference indexes."""
from __future__ import annotations
from decimal import Decimal
import re
import xml.etree.ElementTree as ET
from compat import parameter_issue
from reader import expect, RecoveryError


# Negative IDs are the editor's built-in ACEs. Do not replace them with array offsets.
def ids(names):
    return {v: -i for i, v in enumerate(names.split(), 1) if v != '_'}


BUILTIN = {
    'common': {
        'cnds': ids('''CompareX CompareY IsOnScreen IsOutsideLayout CompareWidth CompareHeight
            CompareInstanceVar IsBoolInstanceVarSet IsVisible CompareOpacity AngleWithin
            IsClockwiseFrom IsBetweenAngles PickByUID PickDistance IsOnLayer PickTopBottom
            OnCreated OnDestroyed PickInstVarHiLow'''),
        'acts': ids('''SetX SetY SetPos SetPosToObject SetWidth SetHeight SetSize SetAngle Destroy
            SetInstanceVar AddInstanceVar SubInstanceVar SetBoolInstanceVar ToggleBoolInstanceVar
            SetVisible SetOpacity MoveForward RotateClockwise RotateCounterclockwise RotateTowardAngle
            RotateTowardPosition SetTowardPosition MoveAtAngle MoveToTop MoveToBottom MoveToLayer
            SetEffectEnabled SetEffectParam ZMoveToObject LoadFromJsonString''')},
    'system': {
        'cnds': ids('''EveryTick OnLayoutStart OnLayoutEnd TriggerOnce _ Every CompareTime Compare
            LayerVisible For ForEach Repeat PickNth CompareVar IsGroupActive PickRandom LayerCmpOpacity
            IsPreview PickAll IsMobile CompareBetween Else While ForEachOrdered OnLoadFinished
            OnCanvasSnapshot EffectsSupported OnSaveComplete OnLoadComplete OnLoadFailed
            ObjectUIDExists IsOnPlatform PickByComparison PickByEvaluate RegexTest PickOverlappingPoint
            _ LayerEmpty AngleWithin IsClockwiseFrom IsBetweenAngles _ OnSaveFailed'''),
        'acts': ids('''_ GoToLayout CreateObject SetLayerVisible ScrollX ScrollY Scroll ScrollToObject
            SetVar AddVar SubVar SetGroupActive SetTimescale SetObjectTimescale RestoreObjectTimescale
            Wait SetLayerScale SetLayerOpacity SetLayerScaleRate SetLayoutScale ResetGlobals
            SetLayoutAngle SetLayerAngle StopLoop GoToLayoutByName RestartLayout SnapshotCanvas
            SetCanvasSize SetLayoutEffectEnabled SetLayerEffectEnabled SetLayoutEffectParam
            SetLayerEffectParam SetLayerParallax SetLayerBackground SetLayerTransparent SaveState
            LoadState LoadStateJSON SetHalfFramerateMode _ _ _ NextPrevLayout SetLayerBlendMode
            ResetPersisted RecreateInitialObjects SetPixelRounding SetLayerForceOwnTexture
            SetMinimumFramerate SortZOrderByInstVar''')}
}
KEYS = {8:'Backspace',9:'Tab',13:'Return',16:'Shift',17:'Control',18:'Alt',19:'Pause',20:'Caps Lock',
        27:'Escape',32:'Space',33:'Page Up',34:'Page Down',35:'End',36:'Home',37:'Left arrow',
        38:'Up arrow',39:'Right arrow',40:'Down arrow',45:'Insert',46:'Delete',106:'Num *',107:'Num +',
        109:'Num -',110:'Num .',111:'Num /'}
OPS = '+ - * / % ^ & | = <> < <= > >='.split()


def as_text(value):
    if isinstance(value,bool):
        return '1' if value else '0'
    if isinstance(value, float) and 'e' in str(value).lower():
        return format(Decimal(str(value)), 'f')
    return str(value)


def sub(parent, tag, value=None, **kwargs):
    node = ET.SubElement(parent, tag, {k:as_text(v) for k,v in kwargs.items()})
    if value is not None:
        node.text = as_text(value)
    return node


def literal(value):
    parts = value.replace('\r\n','\n').replace('\r','\n').split('\n')
    s = ' & newline & '.join('"' + v.replace('"', '""') + '"' for v in parts)
    return '(' + s + ')' if len(parts) > 1 else s


def literal_name(args):
    if args and len(args[0]) > 1:
        expr = args[0][1]
        if isinstance(expr, list) and expr[0] == 2:
            return expr[1].casefold()
    return None


def children(items):
    for entry in items:
        yield entry
        if entry[0] == 0 and len(entry) > 7:
            yield from children(entry[7])


def symbol(name):
    return re.fullmatch(r'[\w$]+', name)


class EventWriter:
    def ref(self, index):
        expect(isinstance(index,int) and 0 <= index < len(self.refs),
               f'引用表缺少下标 {index}，需匹配该导出的 objrefs.js 或 c2runtime.js。')
        return self.refs[index]

    def var_sid(self, obj, index):
        expect(0 <= obj < len(self.objects) and 0 <= index < len(self.objects[obj][3]),
               f'实例变量越界，对象 {obj}，变量 {index}')
        return self.objects[obj][3][index]

    def metadata(self, row, cond):
        obj, idx, behavior = row[:3]
        key = self.ref(idx)
        parts = key.split('.')
        kind = 'cnds' if cond else 'acts'
        expect(len(parts) == 3 and parts[1] == kind, f'无法解析引用 [{idx}] {key}，需要可读引用表。')
        plugin, _, fn = parts
        category = 'system' if obj == -1 else 'common'
        if obj == -1:
            expect(plugin == 'System',f'系统事件的引用表不符 [{idx}] {key}')
        else:
            expect(obj in self.names, f'事件引用不存在的对象 {obj}')
            if behavior:
                matches = [self.ref(b[1]) for b in self.combined(obj,8) if b[0] == behavior]
                expect(plugin in matches, f'行为名称与引用不符 {self.names[obj]}.{behavior} [{idx}] {key}')
                spec = self.db['behaviors'].get(plugin, {})
            else:
                expect(plugin == self.ref(self.objects[obj][1]), f'对象插件与引用不符 {self.names[obj]} [{idx}] {key}')
                spec = self.db['plugins'].get(plugin, {})
            if fn in spec.get(kind, {}):
                from addons import variant
                offset=9 if cond else 5
                return variant(spec,kind,fn,tuple(p[0] for p in row[offset]) if len(row)>offset else ())
            expect(not behavior, f'未收录行为条件或动作 [{idx}] {key}。请核对行为定义。')
        custom = self.db[category][kind].get(fn)
        if isinstance(custom, list):
            return custom
        ace_id = custom if custom is not None else BUILTIN[category][kind].get(fn)
        expect(ace_id is not None, f'未收录条件或动作 [{idx}] {key}。可提供 JSON 映射补充编辑器 ID。')
        return ace_id, fn, None

    def scan_events(self):
        self.handlers, self.arg_min, self.call_sites = set(), {}, {}
        self.guarded = {}
        self.music, self.sounds, self.file_params = set(), set(), set()
        self.event_total = {'blocks':0,'conditions':0,'actions':0,'variables':0}
        def scan_expr(x):
            if not isinstance(x, list) or not x:
                return
            if x[0] == 21 and len(x) == 5 and x[2] is True:
                self.type_for(self.var_sid(x[1],x[4]), 'string')
            if isinstance(x[0],int) and x[0] in (19,20,22):
                idx = x[{19:1,20:2,22:3}[x[0]]]
                key = self.ref(idx)
                expect('.exps.' in key and len(key.split('.'))==3, f'未识别表达式 [{idx}] {key}。请核对引用表。')
            if x[0] == 20 and len(x)>5 and self.ref(x[2]) == 'Function.exps.Call':
                args = x[5]
                if args and args[0][0] == 2:
                    self.add_call(args[0][1].casefold(), len(args)-1, self.location)
            for arg in x:
                if isinstance(arg, list):
                    scan_expr(arg)
        def inspect_param(param):
            if param[0] == 13:
                for z in param[1:]:
                    inspect_param(z)
            elif param[0] == 2:
                entry = param[1]
                stream = self.music if len(entry) > 1 and entry[1] else self.sounds
                stream.add(entry[0].casefold())
            elif param[0] == 12:
                self.file_params.add(param[1].casefold())
            elif param[0] in (0,1,5,7):
                scan_expr(param[1])
        for sheet,items,*_ in self.sheets:
            for e in children(items):
                if e[0] == 1:
                    self.event_total['variables'] += 1
                    continue
                if e[0] == 2:
                    continue
                expect(e[0] == 0, f'事件表 {sheet} 包含未知事件类型 {e[0]}')
                self.event_total['blocks'] += 1
                if e[1]:
                    expect(not e[6] and len(e[5]) <= 1, f'{sheet} 事件组 {e[4]} 格式不符。')
                    continue
                self.event_total['conditions'] += len(e[5])
                self.event_total['actions'] += len(e[6])
                for cond, rows in [(True,e[5]),(False,e[6])]:
                    for row in rows:
                        self.location = f'{sheet} / SID {row[7 if cond else 3]}'
                        offset = 9 if cond else 5
                        params = row[offset] if len(row)>offset else []
                        try:
                            if row[1] in self.tag_defaults:
                                params=params+[[1,[2,""]]]
                            key = self.ref(row[1])
                            _,_,labels = self.metadata(row,cond)
                            if row[0]!=-1:
                                plugin,kind,fn = key.split('.')
                                group = 'behaviors' if row[2] else 'plugins'
                                if self.db[group].get(plugin,{}).get('compat'):
                                    issue = parameter_issue(plugin,kind,fn,params)
                                    expect(not issue,f'{key} {issue}。请提供匹配的组件定义。')
                            if labels is not None and len(labels) < len(params):
                                self.block(f'{key} 的导出参数有 {len(params)} 项，映射只有 {len(labels)} 项。请提供匹配的插件定义。')
                            elif labels is not None and len(labels) != len(params):
                                self.warn(f'{key} 参数数目 {len(params)}，映射中为 {len(labels)}，请核实插件版本。')
                            if key == 'Function.cnds.OnFunction':
                                self.handlers.add(literal_name(params))
                            elif key == 'Function.acts.CallFunction':
                                name = literal_name(params)
                                if name is not None:
                                    self.add_call(name, len(params[1])-1 if len(params)>1 else 0, self.location)
                            if key.endswith(('.IsBoolInstanceVarSet','.SetBoolInstanceVar','.ToggleBoolInstanceVar')):
                                self.type_for(self.var_sid(row[0],params[0][1]),'boolean')
                            for param in params:
                                inspect_param(param)
                        except RecoveryError as err:
                            self.block(str(err), self.location)
        if None not in self.handlers:
            for name in sorted(self.call_sites):
                if name not in self.handlers:
                    self.warn(f'未找到函数 {name!r} 的处理事件，已保留调用。首处 {self.call_sites[name]}')

    def add_call(self, name, count, location):
        self.arg_min[name] = min(count,self.arg_min.get(name,count))
        self.call_sites.setdefault(name,location)

    def expression(self, x, handler):
        def inner(value):
            return self.expression(value,handler)
        k = x[0]
        if k in (0,1):
            return as_text(x[1])
        if k == 2:
            return literal(x[1])
        if k == 3:
            return '(-' + inner(x[1]) + ')'
        if 4 <= k <= 17:
            return f'({inner(x[1])} {OPS[k-4]} {inner(x[2])})'
        if k == 18:
            return f'({inner(x[1])} ? {inner(x[2])} : {inner(x[3])})'
        if k == 23:
            return x[1]
        if k == 19:
            prefix, idx, tail = '', x[1], x[2:]
        elif k in (20,21,22):
            obj = x[1]
            which = x[{20:4,21:3,22:5}[k]]
            prefix = self.names[obj] + (f'({inner(which)})' if which is not None else '') + '.'
            if k == 21:
                return prefix + self.vnames[self.var_sid(obj,x[4])]
            if k == 22:
                prefix += x[2] + '.'
                idx, tail = x[3],x[6:]
            else:
                idx, tail = x[2],x[5:]
        else:
            raise RecoveryError(f'未知表达式类型 {k}，{self.location}')
        key = self.ref(idx)
        parts = key.split('.')
        expect(len(parts) == 3 and parts[1] == 'exps' and symbol(parts[2]), f'表达式引用异常 [{idx}] {key}，{self.location}')
        if k == 19:
            expect(parts[0] == 'System', f'系统表达式引用错误 {key}，{self.location}')
        elif k == 20:
            expect(parts[0] == self.ref(self.objects[obj][1]), f'对象表达式引用错误 {key}，{self.location}')
        elif k == 22:
            expect(any(x[2] == b[0] and parts[0] == self.ref(b[1]) for b in self.combined(obj,8)),
                   f'行为表达式引用错误 {key}，{self.location}')
        args = tail[0] if tail else []
        value = prefix + parts[2] + ('(' + ', '.join(map(inner,args)) + ')' if args else '')
        if (self.guards and key == 'Function.exps.Param' and handler in self.arg_min and args
                and args[0][0] == 0 and args[0][1] >= self.arg_min[handler]):
            index = args[0][1]
            self.guarded[handler] = self.guarded.get(handler,0) + 1
            return f'(({prefix}ParamCount > {index}) ? {value} : 0)'
        return value

    def parameter(self,x,obj,handler):
        k = x[0]
        if k == 13:
            return '{###}'.join(self.parameter(t,obj,handler) for t in x[1:])
        v = x[1]
        if k in (0,1,5,7):
            return self.expression(v,handler)
        if k == 2:
            return v[0]
        if k == 4:
            return self.names[v]
        if k == 9:
            label = KEYS.get(v,chr(v) if 48<=v<=57 or 65<=v<=90 else 'F'+str(v-111) if 112<=v<=135 else str(v))
            return f'{v} ({label})'
        if k == 10:
            return self.vnames[self.var_sid(obj,v)]
        if k in (3,6,8,11,12):
            return as_text(v)
        raise RecoveryError(f'未知参数类型 {k}，{self.location}')

    def ace(self, parent, row, cond, handler):
        obj,_,behavior = row[:3]
        sid = row[7 if cond else 3]
        self.location = f'{self.active_sheet} / SID {sid}'
        ace_id,name,labels = self.metadata(row,cond)
        node = sub(parent,'condition' if cond else 'action',id=ace_id,name=name,sid=sid,type=self.names[obj])
        if behavior:
            node.set('behavior',behavior)
        if cond and row[5]:
            node.set('inverted','1')
        start = 9 if cond else 5
        params=row[start] if len(row)>start else []
        if row[1] in self.tag_defaults:
            params=params+[[1,[2,""]]]
        for j,z in enumerate(params):
            pid,title = labels[j] if labels and j<len(labels) else (j, 'Value '+str(j+1))
            owner = obj
            if z[0] == 10 and (obj == -1 or self.ref(row[1]) == 'Multiplayer.acts.SyncObjectInstanceVar'):
                owner = next((p[1] for p in reversed(row[start][:j]) if p[0]==4),obj)
            sub(node,'param',self.parameter(z,owner,handler),id=pid,name=title)

    def event_list(self,parent,items,outer=None):
        for e in items:
            if e[0] == 2:
                sub(parent,'include',e[1])
                continue
            if e[0] == 1:
                sub(parent,'variable',e[3],name=e[1],type=('number','text')[e[2]],static=e[4],constant=e[5],sid=e[6])
                continue
            handler = outer
            if e[1]:
                block = sub(parent,'event-group',title=e[1][1],description='',sid=e[4])
                if not e[1][0]:
                    block.set('inactive','1')
            else:
                block = sub(parent,'event-block',sid=e[4])
                if e[2]:
                    block.set('any','1')
                for c in e[5]:
                    if self.ref(c[1]) == 'Function.cnds.OnFunction':
                        handler = literal_name(c[9])
                conditions, actions = sub(block,'conditions'),sub(block,'actions')
                for row in e[5]:
                    self.ace(conditions,row,True,handler)
                for row in e[6]:
                    self.ace(actions,row,False,handler)
            if len(e)>7 and e[7]:
                self.event_list(sub(block,'sub-events'),e[7],handler)

    def sheet(self, row):
        self.active_sheet = row[0]
        root = ET.Element('c2eventsheet')
        sub(root,'name',row[0])
        self.event_list(sub(root,'events'),row[1])
        return root
