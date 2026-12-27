// Optional integration test. Only the installed SDK prelude and the project's own
// generated editor definitions are evaluated. Do not supply game or add-on scripts.
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');

if (process.argv.length !== 3) throw Error('Usage: node dev/editor_check.cjs <trusted C2 exporters/html5 directory>');
const sdk = fs.readFileSync(path.join(process.argv[2], 'edittime_prelude.js'),'utf8');
const profiles = JSON.parse(execFileSync('python',['-B','-X','utf8','-c',
  'from compat import *; print(json.dumps({k:[declarations(k),metadata(k)] for k in SPECS}))'],
  {cwd:path.join(__dirname,'../src'),encoding:'utf8',windowsHide:true}));

let total = 0;
for (const [key,[code,meta]] of Object.entries(profiles)) {
  const seen = {acts:new Set(), cnds:new Set(), exps:new Set()};
  let params = [], choices = [], done = false, drawn = 0;
  const env = {
    cr:{quad:function(){}, vector2:function(x,y){this.x=x;this.y=y;},
        rect:function(...coords){assert(coords.every(Number.isFinite));}},
    AddComboParamOption(name){ assert(name); choices.push(name); },
    ACESDone(){ assert(!done && !params.length && !choices.length); done=true; }
  };
  for (const type of ['ObjectParam','NumberParam','StringParam','ComboParam','AnyTypeParam',
                      'KeybParam','CmpParam','LayoutParam','LayerParam','AudioFileParam','VariadicParams']) {
    env['Add'+type] = label => {
      assert(!done && label);
      assert.equal(Boolean(choices.length),type==='ComboParam');
      params.push([params.length,label]); choices=[];
    };
  }
  for (const [type,group] of [['Action','acts'],['Condition','cnds'],['Expression','exps']]) {
    env['Add'+type] = (id,flags,name,category,display,desc,script) => {
      assert(!done && !choices.length && Number.isInteger(id) && !seen[group].has(id));
      assert(Number.isInteger(flags) && category && desc);
      if (group==='exps') {
        assert(meta.exps.includes(display));
        assert([2,4,8].includes(flags&14));
      } else {
        assert.deepEqual([id,name,params],meta[group][script]);
        assert.equal((display.match(/\{(?:\d+|\.\.\.)\}/g)||[]).length,params.length);
      }
      params=[]; seen[group].add(id); total++;
    };
  }
  const plugin = Boolean(meta.type);
  const get = plugin ? 'GetPluginSettings()' : 'GetBehaviorSettings()';
  const settings = vm.runInNewContext(sdk+'\n'+code+'\n;'+get,env,{timeout:2000});
  assert(done && settings.id===key && settings.name===meta.name && settings.flags===meta.flags);
  for (const k of Object.keys(seen)) assert.equal(seen[k].size,Object.keys(meta[k]).length);
  const props = Array.from(env.property_list).filter(p=>p.type!==6);
  assert.deepEqual(props.map(p=>p.type===5?[5,p.name,p.param.split('|')]:[p.type,p.name]),meta.props);
  for (const p of props.filter(p=>p.type===5)) assert(p.param.split('|').includes(p.initial_value));
  const type = plugin ? env.CreateIDEObjectType() : env.CreateIDEBehaviorType();
  const inst = type.CreateInstance({
    SetHotspot(v){assert(Number.isFinite(v.x) && Number.isFinite(v.y));}, SetSize(){}, EditTexture(){},
    GetSize:()=>({x:240,y:80}), GetTexture:()=>({GetImageSize:()=>({x:256,y:64})}),
    GetBoundingQuad:()=>({tlx:8,tly:18,trx:248,try_:18,blx:8,bly:98,brx:248,bry:98}), GetAngle:()=>0.5, GetOpacity:()=>0.8
  });
  const renderer = {LoadTexture(){},ReleaseTexture(){},SetTexture(){},
    Fill(q,color){assert.equal(color,0); drawn++;},
    Outline(q,color){assert.equal(color,0xffffff); drawn++;},
    Quad(q,opacity){
    assert.equal(Object.keys(q).length,8); assert(Object.values(q).every(Number.isFinite));
    assert.equal(opacity,0.8); drawn++;
  }};
  inst.OnCreate(); inst.OnInserted(); inst.OnPropertyChanged('Hotspot');
  if (settings.type==='world') inst.properties.Text='ABC\nDE';
  inst.OnRendererInit(renderer); inst.Draw(renderer); inst.OnRendererReleased(renderer);
  if (settings.type==='world') assert.equal(drawn,key==='SkymenSFPlusPLus'?5:1);
  if (key==='skwp_box') {
    inst.properties.Fill='Yes'; inst.Draw(renderer); assert.equal(drawn,3);
  }
}
console.log('SDK prelude + simulated editor callbacks OK:',Object.keys(profiles).length,'definitions,',total,'ACEs');
