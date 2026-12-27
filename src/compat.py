"""Stable editor declarations for C2 compatibility addons. No exported JavaScript.

Use C2 editor IDs for known conditions and actions, including deprecated gaps.
Compatibility-only methods must not collide with the editor's IDs.
"""
from __future__ import annotations
import json


def curves(kinds):
    return ['ease'+mode+kind for kind in kinds.split() for mode in ('In','Out','InOut')]


BASE = curves('Quad Cubic Quart Quint Sine Expo Circ')
EASE = ['Linear'] + BASE + ['Custom JS','Custom Construct','Lerp'] + curves('Back Elastic Bounce Smoothstep')
TWEEN = BASE + curves('Elastic Back Bounce') + ['Linear']
FONT_EASE = ['linear'] + BASE + ['easeOutBounce'] + curves('Back') + [
    'elastic','swingFromTo','swingFrom','swingTo','bounce','bouncePast','easeFromTo','easeFrom','easeTo']
LITE = ['Linear'] + curves('Quad Cubic Quart Quint Circle Back Elastic Bounce Smoothstep')
PROPS = 'Position|Size|Width|Height|Angle|Opacity|Value|Horizontal|Vertical|Scale'
HOTSPOTS = 'Top-left|Top|Top-right|Left|Center|Right|Bottom-left|Bottom|Bottom-right'
ORIGINS = 'Top-left|Top|Top-right|Left|Right|Bottom-left|Bottom|Bottom-right|Center'
BLENDS = ('Normal|Additive|XOR|Copy|Destination over|Source in|Destination in|Source out|'
          'Destination out|Source atop|Destination atop')
LAYOUTS = 'Layout 1|Layout 2|Layout 3|Layout 4'
BUTTONS = 'Restart|Heal|Extra 1|Extra 2|Extra 3|Extra 4'
TOGGLE = 'Enabled|Disabled'
ABS = 'Absolute|Relative'
ENFORCE = 'Compromise|Enforce'
NO_YES = 'No|Yes'


def combo(label, choices):
    return ('ComboParam',label,choices.split('|') if isinstance(choices,str) else choices)


def num(label): return ('NumberParam',label)
def string(label): return ('StringParam',label)
def anytype(label): return ('AnyTypeParam',label)


OBJ = ('ObjectParam','Object')
CMP = ('CmpParam','Comparison')
REST = ('VariadicParams','Parameter {n}')
TAG = string('Tag')
SETTER = string('Function')
VALUE = num('Value')
DURATION = num('Duration')
START_END = [num('Start'),num('End')]
ALIAS = string('Alias expression')
CODE = string('JS code')
CALL = string('JS function name')
RANGE = combo('Selection','Current selection|All instances')
TWEEN_END = [DURATION,combo('Mode','Once|Ping-pong once|Ping-pong repeat'),combo('Start now',NO_YES)]
PICK = [OBJ,num('UID'),RANGE]
DIMENSIONS = [num('Width'),num('Height')]
ON_OFF = [combo('State','Disabled|Enabled')]
JSON_PATH = [combo('From','Root|Current'),REST]
AUDIO_FILE = ('AudioFileParam','Audio file')
LOOP = combo('Loop','Not looping|Looping')
PATCH_END = [('Initial visibility','Visible|Invisible'),('Hotspot',HOTSPOTS,4),('Seamless',NO_YES,1)]
SPRITE_FRAME = [OBJ,num('Frame')]
RESIZE = combo('Size','Resize to image|Keep size')
BLEND = (0,'SetEffect',[combo('Blend mode',BLENDS)])
SKWP_EASE = ['Linear'] + curves('Sinusoidal Elastic Back Bounce Cubic Quadratic Quartic Quintic Circular Exponential')
SKWP_END = [DURATION,combo('Easing',SKWP_EASE),combo('Destroy',NO_YES),combo('Loop',NO_YES),
            combo('Ping pong',NO_YES),num('Repeat count')]
ONE_PROP = combo('Property','X|Y|Width|Height|Angle|Opacity')
TWO_PROPS = combo('Property','Position|Size')

# (editor ID, script name, parameters, optional flags or expression return type).
# An asterisk on an expression denotes ef_variadic_parameters.
SPECS = {
    'JSON': dict(name='JSON',
        cnds=[(0,'OnJSONParseError',[],'cf_trigger')]+
             [(i,'Is'+k,JSON_PATH) for i,k in enumerate('Object Array Boolean Number String Null Undefined Empty'.split(),1)]+
             [(9,'ForEachProperty',JSON_PATH,'cf_looping'),(10,'ReferenceExists',[string('Name')])],
        acts=[(0,'NewObject',JSON_PATH),(1,'NewArray',JSON_PATH),(2,'SetValue',[anytype('Value'),*JSON_PATH]),
              (3,'SetBoolean',[combo('Value','True|False'),*JSON_PATH]),(4,'SetNull',JSON_PATH),
              (5,'Delete',JSON_PATH),(6,'Clear',JSON_PATH),(7,'LoadJSON',[string('JSON'),*JSON_PATH]),
              (8,'LogData',[]),(9,'SetCurrentPath',JSON_PATH),(10,'PushPathNode',[anytype('Node')]),(11,'PopPathNode',[]),
              (12,'SaveReference',[string('Name'),*JSON_PATH]),(13,'LoadReference',[string('Name'),*JSON_PATH]),
              (14,'DeleteReference',[string('Name')]),(15,'DeleteAllReferences',[])],
        exps=[(0,'Size',[],'number*'),(1,'Value',[],'any*'),(2,'AsJson',[],'string*'),(3,'TypeOf',[],'string*'),
              (4,'CurrentKey',[],'string'),(5,'CurrentValue',[],'any')]),
    'MM_Preloader': dict(name='Preloader',flags=1,
        props=[('Description',''),('Stabilizer','Disabled|Enabled'),('Max checks',10),('Frequency',0.5),
               ('Minimum FPS',60),('Confirmations',3)],
        cnds=[(0,'OnProgress',[],'cf_trigger'),(1,'OnCompleted',[],'cf_trigger'),(2,'HasItem',[string('Key')])],
        acts=[(0,'AddItem',[string('Key'),string('Trigger'),string('Dependency')]),
              (1,'SetItemState',[string('Key'),num('State')]),(2,'Start',[]),(3,'StartLazy',[num('Interval')]),
              (4,'StabilizerSetState',ON_OFF),(5,'PreloadObject',[OBJ]),(6,'AddFromLayoutByName',[string('Layout')]),
              (7,'AddFromLayout',[('LayoutParam','Layout')]),(8,'AddC2EngineProgress',[])],
        exps=[(0,'Progress',[],'number'),(1,'ItemProgress',[string('Key')],'number'),(2,'ItemsCount',[],'number'),
              (3,'ObjectsProgress',[],'number'),(4,'C2EngineProgress',[],'number')]),
    'MM_Unloader': dict(name='Unloader',flags=1,props=[('Description','')],
        acts=[(0,'UnloadAllUnused',[]),(1,'UnloadObject',[OBJ]),(2,'HardDestroyObject',[OBJ]),
              (3,'HardDestroyLayer',[('LayerParam','Layer')]),(4,'DestroyLayer',[('LayerParam','Layer')])]),
    'Rex_Comment': dict(name='Comment',flags=1,cnds=[(0,'NOOP',[string('Text'),REST])],
        acts=[(0,'NOOP',[string('Text'),REST])]),
    'Rex_Function2': dict(name='Function2',flags=1,props=[('Debug mode',NO_YES)],
        cnds=[(0,'OnFunction',[SETTER],'cf_trigger | cf_fast_trigger'),(1,'CompareParam',[num('Index'),CMP,anytype('Value')])],
        acts=[(0,'CallFunction',[SETTER,REST]),(1,'CallExpression',[anytype('Expression')]),
              (2,'SetReturnValue',[anytype('Value')])],
        exps=[(0,'ReturnValue',[],'any*'),(1,'ParamCount',[],'number'),(2,'Param',[anytype('Index')],'any'),
              (3,'Call',[SETTER],'any*'),(4,'CallwPT',[SETTER],'any*')]),
    'Rex_SimulateInput': dict(name='Simulate input',flags=1,
        acts=[(0,'SimulateKeyboard',[('KeybParam','Key'),combo('Event','Key down|Key up|Key press')])]),
    'Rex_audio_helper': dict(name='Audio helper',flags=1,props=[('Web Audio',NO_YES)],
        cnds=[(0,'IsFading',[TAG])],
        acts=[(0,'Play',[AUDIO_FILE,LOOP,anytype('End volume'),TAG,num('Fade in'),anytype('Start volume')]),
              (1,'Stop',[TAG,num('Fade out'),anytype('End volume')]),
              (2,'SetVolume',[TAG,anytype('End volume'),num('Fade time')]),
              (3,'PlayByName',[combo('Folder','Sounds|Music'),string('File'),LOOP,anytype('End volume'),TAG,
                               num('Fade in'),anytype('Start volume')]),
              (4,'SetPaused',[TAG,combo('State','Pause|Resume'),num('Fade time')]),(5,'Preload',[AUDIO_FILE])]),
    'skwp_box': dict(name='Box',flags=3388,world=True,
        props=[('Border size',1),('Border color',0xffffff,'color'),('Fill',NO_YES),('Fill color',0,'color'),
               ('Initial visibility','Invisible|Visible',1),('Hotspot',HOTSPOTS,4)],
        cnds=[(0,'IsFillEnabled',[])],acts=[BLEND,(1,'SetBorderSize',[num('Size')]),(2,'SetBorderColor',[num('Color')]),
              (3,'SetFillEnabled',ON_OFF),(4,'SetFillColor',[num('Color')])],
        exps=[(0,'BorderSize',[],'number'),(1,'BorderColor',[],'number'),(2,'FillColor',[],'number')]),
    'skwp_ninepatch': dict(name='Nine patch',flags=3390,texture=True,
        props=[('Left margin',8),('Right margin',8),('Top margin',8),('Bottom margin',8),
               ('Edges','Tile|Stretch',1),('Fill','Tile|Stretch|Transparent',1),*PATCH_END],
        acts=[BLEND,(1,'SetImageFromSpriteFrame',[*SPRITE_FRAME,RESIZE]),(2,'SetHotspot',[combo('Hotspot',HOTSPOTS)]),
              (3,'SetLeftMargin',[VALUE]),(4,'SetRightMargin',[VALUE]),(5,'SetTopMargin',[VALUE]),(6,'SetBottomMargin',[VALUE]),
              (7,'SetAllMargins',[num(k) for k in ('Left','Top','Right','Bottom')])]),
    'skwp_threePatch': dict(name='Three patch',flags=3390,texture=True,
        props=[('Left margin',8),('Right margin',8),('Middle','Tile|Stretch',1),*PATCH_END],
        cnds=[(0,'OnURLLoaded',[],'cf_trigger')],
        acts=[BLEND,(1,'LoadURL',[string('URL'),RESIZE,combo('Cross-origin','Anonymous|None')]),
              (2,'SetImageFromSpriteFrame',SPRITE_FRAME),(3,'SetImage',[combo('Image','Original|Loaded')]),
              (4,'SetLeftMargin',[VALUE]),(5,'SetRightMargin',[VALUE]),(6,'SetLoadedLeftMargin',[VALUE]),
              (7,'SetLoadedRightMargin',[VALUE])]),
    'Circle': dict(name='Circle',behavior=True,
        props=[('Speed',0),('Acceleration',0),('Angle',0),('Radius X',100),('Radius Y',100),
               ('Initial state','Disabled|Enabled',1),('Offset angle',0),('Auto align',NO_YES)],
        cnds=[(0,'IsEnabled',[])]+[(i,'Compare'+k,[CMP,VALUE]) for i,k in enumerate('Speed RadiusX RadiusY OriginX OriginY'.split(),1)]+
             [(6,'OnFullRotation',[],'cf_trigger')],
        acts=[(0,'SetSpeed',[VALUE]),(1,'SetAcceleration',[VALUE]),(2,'SetAngle',[VALUE]),(3,'SetEnabled',ON_OFF),
              (4,'SetRadiusX',[VALUE]),(5,'SetRadiusY',[VALUE]),(6,'SetOriginX',[VALUE]),(7,'SetOriginY',[VALUE]),
              (8,'SetRadii',[num('Radius X'),num('Radius Y')]),(9,'SetOrigin',[num('X'),num('Y')]),
              (10,'SetOffsetAngle',[VALUE]),(11,'SetAutoAlign',ON_OFF),(12,'PinToObject',[OBJ,anytype('Image point')]),(13,'Unpin',[])],
        exps=[(i,k,[],'number') for i,k in enumerate('Speed Acceleration Angle RadiusX RadiusY OriginX OriginY OffsetAngle CenterDistance'.split())]),
    'Rex_ShakeMod': dict(name='Shake mod',behavior=True,
        props=[('Initial state','Disabled|Enabled',1),('Mode','Effect|Behavior'),('Duration',0.5),
               ('Magnitude',10),('Magnitude mode','Constant|Decay',1)],
        cnds=[(0,'OnShackingEnd',[],'cf_trigger'),(1,'IsShaking',[])],
        acts=[(0,'SetActivated',ON_OFF),(1,'Start',[]),(2,'Stop',[]),(3,'SetDuration',[DURATION]),
              (4,'SetMagnitude',[VALUE]),(5,'SetMagnitudeMode',[combo('Mode','Constant|Decay')])],
        exps=[(i,k,[],'number') for i,k in enumerate('OX OY Duration Remainder'.split())]),
    'skwp_tween': dict(name='Property tween',behavior=True,props=[('Initial state','Disabled|Enabled',1)],
        cnds=[(0,'IsAnyPaused',[]),(1,'IsPaused',[TAG]),(2,'IsAnyPlaying',[]),(3,'IsPlaying',[TAG]),
              (6,'OnAnyFinished',[],'cf_trigger'),(7,'OnFinished',[TAG],'cf_trigger'),
              (10,'OnAnyLooped',[],'cf_trigger'),(11,'OnLooped',[TAG],'cf_trigger')],
        acts=[(0,'TweenOneProp',[TAG,ONE_PROP,num('End'),*SKWP_END]),(1,'SetOnePropEndValue',[TAG,ONE_PROP,num('End')]),
              (4,'Stop',[TAG]),(5,'StopAll',[]),(8,'SetEase',[TAG,combo('Easing',SKWP_EASE)]),
              (9,'SetAllEases',[combo('Easing',SKWP_EASE)]),(10,'SetPlaybackRate',[TAG,num('Rate')]),
              (11,'SetAllPlaybackRates',[num('Rate')]),(12,'SetTime',[TAG,num('Time')]),(13,'SetAllTimes',[num('Time')]),
              (14,'SetEnabled',ON_OFF),(15,'TweenTwoProps',[TAG,TWO_PROPS,num('End X'),num('End Y'),*SKWP_END]),
              (16,'SetTwoPropsEndValues',[TAG,TWO_PROPS,num('End X'),num('End Y')]),
              (17,'TweenValue',[TAG,*START_END,*SKWP_END]),(18,'SetTweenStartValue',[TAG,VALUE]),(19,'SetTweenEndValue',[TAG,VALUE])],
        exps=[(0,'PlaybackRate',[TAG],'number'),(1,'Progress',[TAG],'number'),(2,'Tag',[],'string'),
              (3,'Time',[TAG],'number'),(4,'Value',[TAG],'number')]),
    'Fade': dict(name='Extended fade',behavior=True,extension='SetAllAndStart',alias='C2Recover_Fade',
        props=[('Active at start',NO_YES,1),('Fade in time',0),('Wait time',0),('Fade out time',1),
               ('Destroy','No|After fade out',1)],
        cnds=[(0,'OnFadeOutEnd',[],'cf_trigger'),(1,'OnFadeInEnd',[],'cf_trigger'),(2,'OnWaitEnd',[],'cf_trigger')],
        acts=[(0,'RestartFade',[]),(1,'StartFade',[]),(2,'SetFadeInTime',[DURATION]),(3,'SetWaitTime',[DURATION]),
              (4,'SetFadeOutTime',[DURATION]),(5,'SetAllAndStart',[num('Fade out'),num('Fade in'),num('Wait'),combo('Start',NO_YES)])],
        exps=[(0,'FadeInTime',[],'number'),(1,'WaitTime',[],'number'),(2,'FadeOutTime',[],'number')]),
    'Rex_SysExt': dict(name='SysExt', flags=1, version='0.11', author='Rex.Rainbow',
        cnds=[(0,'PickAll',[OBJ],'cf_deprecated'),(1,'PickInverse',PICK,'cf_deprecated'),
              (2,'QuickPickByUID',PICK[:2],'cf_deprecated')],
        acts=[(0,'PickAll',[OBJ]),(1,'__PickByUID',PICK,'af_deprecated'),
              (2,'PickByPropCmp',[OBJ,combo('Property','UID|X|Y|Width|Height|Angle|Opacity'),CMP,anytype('Value'),RANGE],'af_deprecated'),
              (3,'SetGroupActive',[string('Group'),num('Active')]),(4,'SetLayerVisible',[anytype('Layer'),num('Visible')]),
              (5,'PickByUID',PICK[:2]),(7,'PickInverse',PICK),(11,'SwapPosByUID',[num('UID A'),num('UID B')])],
        exps=[(0,'Eval',[CODE],'any*'),(1,'ToHexString',[VALUE],'string'),(2,'ToDecimalMark',[VALUE],'string*'),
              (3,'String2ByteCount',[string('Input')],'number'),(4,'SubString',[string('Input'),*START_END],'string'),
              (5,'ToFixed',[VALUE],'string*'),(6,'ToPrecision',[VALUE],'string*'),(7,'ToFixedNumber',[VALUE],'number*'),
              (8,'Newline',[],'string*'),(11,'NormalRandom',[num('Mean'),num('Standard deviation')],'number'),
              (12,'NormalRandomApproximation',[num('Mean'),num('Standard deviation')],'number'),
              (21,'ReflectionAngle',[num('Input'),num('Normal')],'number'),(31,'RandomBase32',[num('Digits')],'string')]),
    'UT_MoblieKeyboard': dict(name='UT Mobile Keyboard',flags=1,dependency='controls.js',
        cnds=[(0,'HasSavedSettings',[]),(1,'IsLayout',[combo('Layout',LAYOUTS)]),
              (2,'IsLoadState',[combo('State','Ready|Failed|Loading')]),(3,'OnControlsLoaded',[],'cf_trigger')],
        acts=[(0,'SetEnabled',[combo('State',TOGGLE+'|Toggle')]),(1,'SetLanguage',[combo('Language','Chinese|English')]),
              (2,'SetButtonKey',[combo('Button',BUTTONS+'|C'),('KeybParam','Key'),string('Key code override')]),
              (3,'SetButtonEnabled',[combo('Button',BUTTONS+'|Dual pad|Android keyboard'),combo('State',TOGGLE)]),
              (4,'LoadSettingsData',[string('Settings')]),(5,'ClearSettingsData',[]),(6,'SetLayout',[combo('Layout',LAYOUTS)])],
        exps=[(0,'GetSettingsData',[],'string')]),
    'ValerypopoffJSPlugin': dict(name='ValerypopoffJS',flags=1,author='Valera Popov',version='0.6',
        props=[('Script files','')],
        cnds=[(0,'C2CompareFunctionReturnValue',[anytype('Value'),CMP,CALL,REST]),
              (5,'C2CompareAliasCallReturnValue',[anytype('Value'),CMP,ALIAS,REST]),
              (1,'C2CompareExecReturnWithParams',[anytype('Value'),CMP,CODE,REST]),
              (2,'CompareStoredReturnValue',[CMP,anytype('Value')]),(3,'AllScriptsLoaded',[]),
              (4,'CompareAliasValue',[ALIAS,CMP,anytype('Value')])],
        acts=[(0,'ExecuteJSWithParams',[CODE,REST]),(1,'CallJSfunction',[CALL,REST]),
              (2,'InitAlias',[string('Alias name'),string('JS')]),(3,'SetAlias',[ALIAS,anytype('Value')]),
              (4,'CallAlias',[ALIAS,REST])],
        exps=[(0,'StoredReturnValue',[],'any'),(1,'JSCodeValue',[CODE],'any*'),(2,'AliasValue',[ALIAS],'any'),
              (3,'AliasCallReturnValue',[ALIAS],'any*'),(4,'FunctionReturnValue',[CALL],'any*')]),
    'lgshake': dict(name='lg_Shake',behavior=True,flags=1,author='Luiz Gama',
        props=[('Initial state','Disabled|Enabled',1)],
        acts=[(0,'Shake',[num('Magnitude'),DURATION,combo('Mode','Reducing magnitude|Constant magnitude'),
                          combo('Enforce Position','Do not enforce position|Enforce position'),
                          combo('Shake axis','X,Y|Only X|Only Y')]),(1,'SetEnabled',[combo('State','Disabled|Enabled')])]),
    'lunarray_LiteTween': dict(name='LiteTween',behavior=True,
        props=[('Active on start','No|Yes|Ping pong|Loop|Flip flop'),('Tweened property',PROPS),
               ('Function','|'.join(LITE)),('Target','0,0'),('Target mode',ABS),('Duration',1),('Enforce',ENFORCE)],
        cnds=[(0,'IsActive',[TAG]),(1,'IsReversing',[TAG]),(2,'IsPlayingForward',[TAG]),
              (3,'CompareProgress',[CMP,VALUE,TAG]),(4,'OnThreshold',[CMP,VALUE,TAG],'cf_fake_trigger'),
              (5,'OnStart',[TAG],'cf_trigger'),(6,'OnReverseStart',[TAG],'cf_trigger'),
              (7,'OnEnd',[TAG],'cf_trigger'),(8,'OnReverseEnd',[TAG],'cf_trigger')],
        acts=[(0,'Start',[combo('Mode','Start|Resume|Ping pong|Loop|Flip flop'),combo('From','Initial|Current'),TAG]),
              (1,'Stop',[combo('Stop at','Current|Start|End'),TAG]),(2,'Reverse',[combo('From','Current|End'),TAG]),
              (3,'ProgressTo',[num('Progress'),TAG]),(4,'SetDuration',[DURATION,TAG]),(5,'SetEnforce',[combo('Mode',ENFORCE),TAG]),
              (6,'SetTarget',[combo('Property','X|Y|Angle|Opacity|Width|Height|Value'),combo('Mode',ABS),VALUE,TAG]),
              (7,'SetTweenedProperty',[combo('Property',PROPS),TAG]),(8,'SetEasing',[combo('Easing',LITE),TAG]),
              (9,'SetEasingParam',[combo('Easing',LITE),num('A'),num('P'),num('T'),num('S'),TAG]),
              (10,'ResetEasingParam',[TAG]),(11,'SetValue',[VALUE,TAG]),
              (12,'SetParameter',[combo('Property',PROPS),combo('Easing',LITE),string('Target'),DURATION,combo('Mode',ENFORCE),TAG])],
        exps=[(0,'State',[],'string*'),(1,'Progress',[],'number*'),(2,'Duration',[],'number*'),
              (3,'Target',[],'number*'),(4,'Value',[],'number*'),(5,'Tween',[*START_END,num('Progress'),num('Easing')],'number')]),
    'C2Extender': dict(name='C2Extender',flags=1,props=[('Initial max FPS',60)],
        cnds=[(2,'IsFullscreen',[]),(1,'IsWebView2',[]),(3,'IsNotFullscreen',[]),(4,'IsMaximized',[]),
              (5,'IsMinimized',[]),(6,'IsWindowVisible',[]),(0,'OnPreloadCompleted',[],'cf_trigger'),
              (7,'IsDevToolsEnabled',[]),(8,'IsNotFocused',[]),(9,'IsTransparentClickThrough',[]),
              (10,'IsClickThrough',[]),(11,'IsTransparentWindow',[]),(12,'IsWindowOverDesktopBorder',[])],
        acts=[(6,'SetMaxFPS',[num('FPS')]),(15,'RequestFullscreen',[combo('Mode','Centered|Crop|Scale outer|Letterbox|Integer letterbox|Scale inner')]),
              (16,'CancelFullscreen',[]),(9,'SetWindowSize',DIMENSIONS),
              (7,'SetWindowTitle',[string('Title')]),(8,'SetWindowPosition',[num('X'),num('Y')]),
              (0,'AddToPreload',[OBJ]),(1,'AddFromLayout',[('LayoutParam','Layout')]),(2,'StartPreload',[]),
              (3,'UnloadUnused',[]),(4,'ForceUnload',[OBJ]),(5,'HardDestroy',[OBJ]),(10,'SetSizeAndCenter',DIMENSIONS),
              (11,'DownloadBase64',[string('Data'),string('File name')]),
              (12,'SetRenderingQuality',[combo('Quality','Linear with mipmaps|Linear|Point')]),
              (13,'ForceGarbageCollection',[]),(14,'Close',[]),(17,'MaximizeWindow',[]),(18,'MinimizeWindow',[]),
              (19,'RestoreWindow',[]),(20,'HideWindow',[]),(21,'ShowWindowAction',[]),(22,'FocusWindow',[]),
              (23,'SetDevTools',ON_OFF),(24,'SetWindowMinSize',DIMENSIONS),(36,'EnableTransparentClickThrough',[]),
              (37,'DisableTransparentClickThrough',[]),(38,'ToggleClickThrough',[]),(39,'EnableTransparentWindow',[]),
              (40,'DisableTransparentWindow',[]),(41,'EnableClickThrough',[]),(42,'DisableClickThrough',[]),
              (43,'ShowTransparentInTaskbar',[]),(44,'HideTransparentFromTaskbar',[]),(25,'SetWindowTransparent',ON_OFF),
              (26,'SetTransparentAndClickThrough',ON_OFF),(27,'SetTaskbarHidden',[combo('Taskbar','Hide|Show')]),
              (28,'SetWindowX',[num('X')]),(29,'SetWindowResizable',ON_OFF),(30,'SetWindowIcon',[string('Path')]),
              (31,'SetWindowMaxSize',DIMENSIONS),(32,'SetWindowY',[num('Y')]),(33,'SetWindowWidth',[num('Width')]),
              (34,'SetWindowHeight',[num('Height')]),(35,'SetWindowOrigin',[combo('Origin',ORIGINS)])],
        exps=[(i,k,[],'number') for i,k in enumerate(('WindowWidth','WindowHeight','IsWebView2','MaxFPS','WindowX',
              'WindowY','DevicePixelRatio','PreloadProgress','VRAMUsage','RAMUsage','WBoxLeft','WBoxTop','WBoxRight',
              'WBoxBottom','IsMaximized','IsMinimized','IsDevToolsEnabled','DesktopWidth','DesktopHeight','WindowOrigin'))]
              +[(20,'WindowTitle',[],'string')]),
    'Globals': dict(name='Globals',acts=[(0,'LoadVariables',[string('JSON')]),(1,'ResetVariables',[])],
                    exps=[(0,'GetVariablesAsJSON',[],'string'),(1,'GetVariableNamesDebug',[],'string')]),
    'SkymenSFPlusPLus': dict(name='SpritefontPlus',flags=3390,texture=True,
        props=[('Character width',16),('Character height',16),('Character set',' ABCDEFGHIJKLMNOPQRSTUVWXYZ'),('Text','Text'),
               ('Scale',1),('Initial visibility','Visible|Invisible'),('Horizontal alignment',0),('Vertical alignment',0),
               ('Hotspot','Top-left|Center'),('Wrapping','Word|Character|None'),('Character spacing',0),('Line height',0),
               ('Char width JSON',''),('Space char width',-1),('Clamp Alignement','Yes|No')],
        cnds=[(0,'CompareText',[string('Text'),combo('Case','Ignore case|Case sensitive')])],
        acts=[(2,'SetScale',[num('Scale')]),(0,'SetText',[anytype('Text')]),(5,'SetCharacterWidth',[string('Characters'),num('Width')]),
              (3,'SetCharacterSpacing',[num('Spacing')]),(4,'SetLineHeight',[num('Height')]),(1,'AppendText',[anytype('Text')]),
              (7,'SetHorAl',[VALUE]),(8,'SetVerAl',[VALUE]),(9,'SetAl',[num('Horizontal'),num('Vertical')]),
              (10,'SetWrap',[combo('Wrapping','Word|Character|None')]),(12,'SetCharacterWidthFromArray',[string('JSON')]),(13,'Redraw',[]),
              (11,'SetClamp',[combo('Clamp','Yes|No')]),(6,'SetEffect',[combo('Blend mode',BLENDS)]),
              (17,'SetCharPos',[string('JSON')]),(15,'LoadFromObject',[OBJ]),(16,'SetHotspot',[combo('Hotspot','Top-left|Center')]),
              (14,'LoadURL',[string('URL'),combo('Cross-origin','Anonymous|None'),num('Character width'),num('Character height')])],
        exps=[(0,'Text',[],'string'),(1,'CharacterWidth',[],'number*'),(11,'CharPos',[],'string')]+
             [(i,k,[],'number') for i,k in enumerate(('CharacterHeight','CharacterScale','CharacterSpacing','LineHeight',
                                                     'TextWidth','TextHeight','FullTextWidth','HAlign','VAlign'),2)]),
    'ValerypopoffEase': dict(name='Valerypopoff Ease',flags=1,
        cnds=[(0,'InProgress',[SETTER,REST]),(1,'OnFinished',[SETTER,REST],'cf_trigger'),
              (2,'Paused',[SETTER,REST]),(3,'OnTicked',[SETTER,REST],'cf_trigger')],
        acts=[(0,'Ease',[SETTER,*START_END,DURATION,combo('Easing',EASE),combo('Come back',NO_YES),REST]),
              (5,'Terminate',[SETTER,REST]),(6,'TerminateAll',[]),(3,'Pause',[SETTER,REST]),(4,'Resume',[SETTER,REST]),
              (2,'SetCustomConstruct',[string('Name')]),(1,'SetCustomJS',[CODE]),
              (7,'EaseByName',[SETTER,*START_END,DURATION,anytype('Easing'),combo('Come back',NO_YES),REST]),
              (8,'EasePhysics',[SETTER,*START_END,DURATION,combo('Easing',EASE[25:34]),combo('Come back',NO_YES),
                                num('Amplitude'),num('Amplitude time'),REST])],
        exps=[(0,'CurrentValue',[SETTER],'number*'),(1,'TimeProgress',[SETTER],'number*'),
              (2,'FinishedParam',[num('Index')],'any'),(3,'TickedParam',[num('Index')],'any'),
              (4,'TickedValue',[],'number'),(5,'TickedTimeProgress',[],'number')]),
    'SkymenSFPPP': dict(name='SpritefontDeluxe',behavior=True,
        props=[('Refresh mode','Auto|Manual'),('Refresh rate',1),('Default magnitude',0),('Default animation offset',100),('Default speed',100),
               ('TypeWriter Params',''),('Typewriter easing','|'.join(FONT_EASE))],
        cnds=[(0,'OnLetterTyped',[],'cf_trigger'),(5,'IsTyping',[]),(1,'OnTypewriterStart',[],'cf_trigger'),
              (2,'OnTypewriterStop',[],'cf_trigger'),(3,'OnTypewriterPause',[],'cf_trigger'),
              (4,'OnTypewriterResume',[],'cf_trigger'),(6,'IsPaused',[])],
        acts=[(7,'Typewrite',[string('Text')]),(0,'SetText',[string('Text')]),(11,'SkipTypewriter',[combo('Mode','Skip|Skip to pause')]),
              (8,'PauseTypewriter',[]),(9,'ResumeTypewriter',[]),(10,'SetTypewriterEasing',[combo('Method',FONT_EASE)]),
              (6,'SetTypewriterParams',[string('Parameters')]),(1,'SetRefreshMode',[combo('Mode','Auto|Manual')]),
              (2,'SetRefreshRate',[VALUE]),(3,'SetDefaultMagnitude',[VALUE]),(5,'SetDefaultSpeed',[VALUE]),(4,'SetAnimationOffset',[VALUE])],
        exps=[(0,'LastLetterIndex',[],'number'),(1,'TextToArray',[string('Text')],'string'),(2,'TextToParsed',[string('Text')],'string'),
              (3,'DefaultMagnitude',[],'number'),(4,'DefaultSpeed',[],'number'),(5,'DefaultAnimationOffset',[],'number'),
              (6,'TypewriterParams',[],'string'),(7,'TypewriterEasing',[],'string')]),
    'Tween': dict(name='Tween',behavior=True,
        cnds=[(1,'isTweening',[]),(0,'onEnd',[],'cf_trigger')],
        acts=[(3,'setupTween',[combo('Curve',TWEEN),*START_END,*TWEEN_END]),(2,'stop',[]),(0,'unpause',[]),
              (6,'reverse',[]),(1,'restart',[]),(4,'setupBezier',[*START_END,num('Control A'),num('Control B'),*TWEEN_END]),
              (5,'setupBezierUnit',[num('Control A'),num('Control B'),*TWEEN_END]),(7,'setupBezierCtrlStart',[VALUE]),
              (8,'setupBezierCtrlEnd',[VALUE])],
        exps=[(0,'currentValue',[],'number'),(1,'progress',[],'number'),(2,'getValueAtTime',[num('Time')],'number')])
}


PARAM_TYPES = {'NumberParam':0,'StringParam':1,'AudioFileParam':2,'ComboParam':3,'ObjectParam':4,'LayerParam':5,'LayoutParam':6,
               'AnyTypeParam':7,'CmpParam':8,'KeybParam':9,'VariadicParams':13}
PARAMETERS = {(key,kind,fn):params for key,spec in SPECS.items() for kind in ('acts','cnds')
              for _,fn,params,*_ in spec.get(kind,[])}


def parameter_issue(key,kind,fn,values):
    """Reject a different add-on ABI even if the method name is unchanged."""
    params = PARAMETERS.get((key,kind,fn))
    if params is None:  # Common ACE supplied by Construct itself.
        return
    if len(params)!=len(values):
        return f'参数数量为 {len(values)}，兼容定义需要 {len(params)} 项'
    for pos,(declared,item) in enumerate(zip(params,values),1):
        typ,label,*choices = declared
        if not isinstance(item,list) or not item or item[0]!=PARAM_TYPES[typ]:
            return f'第 {pos} 项 {label} 与兼容定义 {typ} 的类型不符'
        if typ=='ComboParam' and (len(item)!=2 or type(item[1]) is not int or not 0<=item[1]<len(choices[0])):
            return f'第 {pos} 项 {label} 的选项下标超出范围 0 到 {len(choices[0])-1}'


def metadata(key):
    """Project XML and editor declarations share the same IDs, parameter order and properties."""
    spec = SPECS[key]
    meta = dict(name=spec['name'], author=spec.get('author','C2Recover'),version=spec.get('version','1.0'),
                flags=spec.get('flags',0),props=[],compat=True)
    if not spec.get('behavior'):
        meta['type'] = 'world' if spec.get('texture') or spec.get('world') else 'object'
    for name,default,*options in spec.get('props',[]):
        if options==['color']:
            meta['props'].append([3,name])
        elif isinstance(default,str) and '|' in default:
            meta['props'].append([5,name,default.split('|')])
        else:
            meta['props'].append([2 if isinstance(default,str) else 1,name])
    for kind in ('acts','cnds'):
        meta[kind] = {fn:[ident,fn,[[i,p[1]] for i,p in enumerate(params)]]
                      for ident,fn,params,*_ in spec.get(kind,[])}
    meta['exps'] = [fn for _,fn,*_ in spec.get('exps',[])]
    return meta


def add_builtin(db):
    for key,spec in SPECS.items():
        if spec.get('extension'):
            continue
        db['behaviors' if spec.get('behavior') else 'plugins'][key] = metadata(key)


def select_extended_behaviors(model):
    # Only an actual call can require a nonstandard version of a built-in behavior.
    used = {model.ref(r['index']) for r in model.needed_refs if r['kind']=='action'}
    for key in model.behs:
        spec = SPECS.get(key,{})
        action = spec.get('extension')
        if not action or key+'.acts.'+action not in used:
            continue
        if model.db['behaviors'][key].get('custom'):
            continue
        model.db['behaviors'][key] = metadata(key)
        model.component_ids['behaviors',key] = spec['alias']
        model.warn(f'{key} 使用扩展动作 {action}，已分配独立行为 ID {spec["alias"]}，请保留标准版 {key}。')


def declarations(key,available=None,*,editor_id=None):
    """Emit only built-in editor definitions. Do not interpolate any game text into them."""
    spec = SPECS[key]
    meta = metadata(key)
    settings = {field:meta[field] for field in ('name','author','version','flags')}
    settings.update(id=editor_id or key,description=spec['name']+' (C2Recover compatibility)',category='General')
    settings['help url'] = ''
    if not spec.get('behavior'):
        settings.update(type=meta['type'],rotatable=bool(meta['flags'] & 16))
    if spec.get('texture'):
        settings['defaultimage'] = 'font.png'
    if spec.get('dependency'):
        settings['dependency'] = spec['dependency']
    kind = 'Behavior' if spec.get('behavior') else 'Plugin'
    q = json.dumps
    lines = ['function Get'+kind+'Settings(){return '+q(settings)+';}']
    for group,category in [('cnds','Condition'),('acts','Action'),('exps','Expression')]:
        for ident,fn,params,*flags in spec.get(group,[]):
            if available is not None and fn not in available[group]:
                continue
            for t,label,*choices in params:
                if choices:
                    lines.extend('AddComboParamOption('+q(choice)+');' for choice in choices[0])
                lines.append('Add'+t+'('+q(label)+','+q(fn)+');')
            flag = flags[0] if flags else '0'
            if group=='exps':
                flag = 'ef_return_'+flag.rstrip('*')+(' | ef_variadic_parameters' if flag.endswith('*') else '')
                if key=='Rex_SysExt' and fn=='Eval':
                    flag += ' | ef_deprecated'
                args = [fn,spec['name'],fn,fn]
            else:
                display = fn+' '+', '.join('{...}' if param==REST else '{%d}'%i for i,param in enumerate(params))
                args = [fn,spec['name'],display.strip(),fn,fn]
            lines.append('Add'+category+'('+str(ident)+','+flag+','+','.join(map(q,args))+');')
    lines.append('ACESDone();')
    props = []
    if spec.get('texture'):
        props.append('new cr.Property(ept_link,"Texture","Edit","Edit texture","firstonly")')
    for (label,default,*choice),p in zip(spec.get('props',[]),meta['props']):
        typ = {1:'float',2:'text',3:'color',5:'combo'}[p[0]]
        args = [label,default,label]
        if p[0]==5:
            args[1] = p[2][choice[0] if choice else 0]
            args.append(default)
        props.append('new cr.Property(ept_'+typ+','+','.join(map(q,args))+')')
    lines.append('var property_list=[\n'+',\n'.join(props)+'\n];')
    lines.append(IDE.replace('@TYPE@','Behavior' if spec.get('behavior') else 'Object'))
    if meta.get('type')=='world':
        lines.append(WORLD_EDITOR)
        if spec.get('texture'):
            lines.append(TEXTURE_EDITOR)
            lines.append(FONT_EDITOR if key=='SkymenSFPlusPLus' else PATCH_EDITOR)
        else:
            lines.append(BOX_EDITOR)
    return '\n'.join(lines)+'\n'


IDE = '''function CreateIDE@TYPE@Type(){ return new IDE@TYPE@Type(); }
function IDE@TYPE@Type(){}
IDE@TYPE@Type.prototype.CreateInstance = function(instance){ return new IDEInstance(instance,this); };
function IDEInstance(instance, type){
    this.instance=instance;
    this.type=type;
    this.properties={};
    for(var i=0;i<property_list.length;i++){
        var item=property_list[i];
        this.properties[item.name]=item.initial_value;
    }
}
IDEInstance.prototype.OnCreate=IDEInstance.prototype.OnInserted=IDEInstance.prototype.OnDoubleClicked=
IDEInstance.prototype.OnPropertyChanged=IDEInstance.prototype.OnTextureEdited=IDEInstance.prototype.OnRendererInit=
IDEInstance.prototype.Draw=IDEInstance.prototype.OnRendererReleased=function(){};'''

WORLD_EDITOR = '''IDEInstance.prototype.OnCreate=function(){
    this.instance.SetHotspot(GetHotspot(this.properties['Hotspot']));
};
IDEInstance.prototype.OnInserted=function(){ this.instance.SetSize(new cr.vector2(200,40)); };
IDEInstance.prototype.OnPropertyChanged=function(k){
    if(k==='Texture') this.OnDoubleClicked();
    if(k==='Hotspot') this.OnCreate();
};'''

TEXTURE_EDITOR = '''IDEInstance.prototype.OnDoubleClicked=function(){ this.instance.EditTexture(); };
IDEInstance.prototype.OnRendererInit=function(r){ r.LoadTexture(this.instance.GetTexture()); };
IDEInstance.prototype.OnRendererReleased=function(r){ r.ReleaseTexture(this.instance.GetTexture()); };'''

# Simplified editor previews. Runtime slicing and borders come from the source export.
PATCH_EDITOR = '''IDEInstance.prototype.Draw=function(r){
    r.SetTexture(this.instance.GetTexture());
    r.Quad(this.instance.GetBoundingQuad(),this.instance.GetOpacity(),new cr.rect(0,0,1,1));
};'''

BOX_EDITOR = '''IDEInstance.prototype.Draw=function(r){
    var q=this.instance.GetBoundingQuad(), p=this.properties;
    if(p.Fill==='Yes') r.Fill(q,p['Fill color']);
    if(p['Border size']>0) r.Outline(q,p['Border color']);
};'''

FONT_EDITOR = r'''IDEInstance.prototype.Draw=function(r){
    var p=this.properties, inst=this.instance, tex=inst.GetTexture();
    if(!tex || !p.Text) return;
    var img=tex.GetImageSize(), size=inst.GetSize(), box=inst.GetBoundingQuad();
    var cw=p['Character width'], ch=p['Character height'], scale=p.Scale;
    if(!(cw>0 && ch>0 && scale>0 && img.x>=cw && img.y>=ch)) return;
    var cols=Math.floor(img.x/cw), rows=Math.floor(img.y/ch), w=cw*scale, h=ch*scale;
    var dx=w+p['Character spacing'], dy=h+p['Line height'], charset=p['Character set'];
    var lines=String(p.Text).replace(/\r\n?/g,'\n').split('\n'), parts=[];
    var width=Math.max(1,Math.floor((size.x+p['Character spacing'])/Math.max(0.01,dx)));
    for(var j=0;j<lines.length;j++){
        var line=lines[j];
        while(p.Wrapping!=='None' && line.length>width){
            var cut=p.Wrapping==='Word'?line.lastIndexOf(' ',width):width;
            if(cut<1) cut=width;
            parts.push(line.substring(0,cut));
            line=line.substring(cut+(line.charAt(cut)===' '?1:0));
        }
        parts.push(line);
    }
    r.SetTexture(tex);
    var a=inst.GetAngle(), c=Math.cos(a), s=Math.sin(a), q=new cr.quad();
    var y=Math.max(0,size.y-parts.length*dy)*p['Vertical alignment']/100;
    for(var row=0;row<parts.length;row++,y+=dy){
        if(y+h>size.y+0.001) break;
        var text=parts[row], x=Math.max(0,size.x-text.length*dx+p['Character spacing'])*p['Horizontal alignment']/100;
        for(var i=0;i<text.length && x+w<=size.x+0.001;i++,x+=dx){
            var idx=charset.indexOf(text.charAt(i));
            if(idx<0 || idx>=cols*rows) continue;
            var u=idx%cols*cw/img.x, v=Math.floor(idx/cols)*ch/img.y;
            q.tlx=box.tlx+c*x-s*y; q.tly=box.tly+s*x+c*y;
            q.trx=q.tlx+c*w; q.try_=q.tly+s*w;
            q.blx=q.tlx-s*h; q.bly=q.tly+c*h;
            q.brx=q.blx+c*w; q.bry=q.bly+s*w;
            r.Quad(q,inst.GetOpacity(),new cr.rect(u,v,u+cw/img.x,v+ch/img.y));
        }
    }
};'''
