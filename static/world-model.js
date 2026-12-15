import * as THREE from './vendor/three.module.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { RoundedBoxGeometry } from './vendor/RoundedBoxGeometry.js';

export const ROOM_DEFS = {
  living_room:{name:'Living room',icon:'▱',x:-3.7,z:-2.8,y:.26,w:6.4,d:6.6,description:'Comfort, presence & everyday routines',label:[-4.8,.65,.6]},
  kitchen:{name:'Kitchen',icon:'▥',x:3.05,z:-3.5,y:.26,w:6.3,d:5.2,description:'Appliances, freezer & circuit protection',label:[3.5,.65,-.5]},
  bedroom:{name:'Bedroom',icon:'▰',x:3.05,z:3.1,y:.26,w:6.3,d:7.5,description:'Climate, lighting & a quieter night',label:[3.5,.65,7.2]},
  basement:{name:'Basement',icon:'▤',x:-3.7,z:4.1,y:-.65,w:6.4,d:5.8,description:'Water ingress, humidity & utility systems',label:[-4.5,-.1,7.6]},
  garage:{name:'Garage',icon:'⌑',x:10.1,z:3.2,y:.18,w:5.4,d:7.2,description:'Access control, motion & home network',label:[10.5,.6,7.5]},
  compound:{name:'Compound',icon:'♧',x:-10.6,z:1.0,y:.05,w:5.5,d:15.5,description:'Perimeter security, garden & outdoor lighting',label:[-10.5,.6,7.8]}
};

export function createWorld(canvas, viewport, onSelect, onFrame) {
  const renderer = new THREE.WebGLRenderer({canvas,antialias:true,alpha:true,powerPreference:'high-performance'});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,1.5));
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
  renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.15;
  renderer.outputColorSpace=THREE.SRGBColorSpace;
  const scene=new THREE.Scene();
  const camera=new THREE.PerspectiveCamera(39,1,.1,160);
  const homePosition=new THREE.Vector3(27,29,35),homeTarget=new THREE.Vector3(0,0,1);
  camera.position.copy(homePosition);
  const controls=new OrbitControls(camera,canvas);controls.target.copy(homeTarget);
  controls.enableDamping=true;controls.dampingFactor=.075;controls.maxPolarAngle=Math.PI*.46;
  controls.minDistance=9;controls.maxDistance=75;controls.enablePan=true;
  let cameraMove=null,night=false,roofOn=false,selected='living_room',quality='balanced';
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const hemi=new THREE.HemisphereLight(0xd5e5ec,0x56604d,2.2);scene.add(hemi);
  const sun=new THREE.DirectionalLight(0xffe9c7,3.1);sun.position.set(-12,27,11);sun.castShadow=true;
  sun.shadow.mapSize.set(1024,1024);sun.shadow.camera.left=-23;sun.shadow.camera.right=23;
  sun.shadow.camera.top=23;sun.shadow.camera.bottom=-23;sun.shadow.camera.near=.5;sun.shadow.camera.far=75;
  sun.shadow.normalBias=.035;sun.shadow.bias=-.00015;sun.shadow.radius=3;scene.add(sun);
  const fill=new THREE.DirectionalLight(0xb0c8da,1.3);fill.position.set(15,12,-10);scene.add(fill);
  function mat(color,roughness=.8,metalness=0,extra={}){return new THREE.MeshStandardMaterial({color,roughness,metalness,...extra});}
  const M={
    wall:mat('#e6e2d7'),trim:mat('#f6f0e5'),stone:mat('#c5c2b5'),concrete:mat('#a3a89d'),
    wood:mat('#b58c62'),walnut:mat('#6d4b35'),dark:mat('#34403d',.55),black:mat('#1c2728',.45),
    sofa:mat('#c9bfb0',.95),cushion:mat('#ded5c5',.95),green:mat('#61765a'),rug:mat('#c7b493',1),
    brass:mat('#b89f70',.4,.65),steel:mat('#78827e',.38,.65),water:mat('#6b9fae',.18,.25,{transparent:true,opacity:.65}),
    grass:mat('#536848',1),soil:mat('#54483a'),leaf:mat('#5b7651',1),leaf2:mat('#718b5c',1),
    terracotta:mat('#ac7960'),white:mat('#e8e8de',.5),screen:mat('#183137',.22,.2,{emissive:'#324859',emissiveIntensity:.4}),
    glass:mat('#9fb7ba',.15,.2,{transparent:true,opacity:.38,side:THREE.DoubleSide}),
    led:mat('#a7c6a4',.3,0,{emissive:'#78b882',emissiveIntensity:1}),
    lamp:mat('#fff0c0',.4,0,{emissive:'#ffe4a2',emissiveIntensity:.7})
  };
  const unitBox=new THREE.BoxGeometry(1,1,1),roundBox=new RoundedBoxGeometry(1,1,1,2,.09);
  const sphereGeo=new THREE.SphereGeometry(1,12,9),cylinderGeo=new THREE.CylinderGeometry(1,1,1,16);
  function box(w,h,d,x,y,z,material=M.wall,parent=scene,rounded=false){
    const o=new THREE.Mesh(rounded?roundBox:unitBox,material);o.scale.set(w,h,d);o.position.set(x,y,z);
    o.castShadow=true;o.receiveShadow=true;parent.add(o);return o;
  }
  function sphere(x,y,z,sx,sy,sz,material=M.leaf,parent=scene){
    const o=new THREE.Mesh(sphereGeo,material);o.position.set(x,y,z);o.scale.set(sx,sy,sz);o.castShadow=true;o.receiveShadow=true;parent.add(o);return o;
  }
  function cyl(r,h,x,y,z,material=M.steel,parent=scene){
    const o=new THREE.Mesh(cylinderGeo,material);o.scale.set(r,h,r);o.position.set(x,y,z);o.castShadow=true;o.receiveShadow=true;parent.add(o);return o;
  }
  function pipe(a,b,r=.035,material=M.steel,parent=scene){
    const start=new THREE.Vector3(...a),end=new THREE.Vector3(...b),direction=end.clone().sub(start);
    const o=cyl(r,direction.length(),0,0,0,material,parent);o.position.copy(start.add(end).multiplyScalar(.5));
    o.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),direction.normalize());return o;
  }
  function texture(kind){
    const c=document.createElement('canvas');c.width=c.height=512;const ctx=c.getContext('2d');
    if(kind==='wood'){
      ctx.fillStyle='#b69973';ctx.fillRect(0,0,512,512);
      for(let row=0;row<16;row++){
        ctx.fillStyle=['#b99a75','#c1a580','#ad8d68','#c5a780'][row%4];ctx.fillRect(0,row*32,512,31);
        ctx.strokeStyle='#70573c35';ctx.lineWidth=.7;
        for(let j=0;j<6;j++){ctx.beginPath();ctx.moveTo(0,row*32+4+j*4);ctx.bezierCurveTo(150,row*32+j*4,350,row*32+9+j*3,512,row*32+3+j*4);ctx.stroke();}
        ctx.fillStyle='#6f583f66';ctx.fillRect((row%3)*137,row*32,1,32);
      }
    }else{
      ctx.fillStyle=kind==='tile'?'#ccc9bb':'#76816d';ctx.fillRect(0,0,512,512);
      ctx.strokeStyle=kind==='tile'?'#aaa898':'#677260';ctx.lineWidth=2;
      for(let i=0;i<=512;i+=64){ctx.beginPath();ctx.moveTo(i,0);ctx.lineTo(i,512);ctx.moveTo(0,i);ctx.lineTo(512,i);ctx.stroke();}
    }
    const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.anisotropy=Math.min(4,renderer.capabilities.getMaxAnisotropy());return t;
  }
  const woodFloor=mat('#ffffff',.88,0,{map:texture('wood')});
  const tileFloor=mat('#ffffff',.9,0,{map:texture('tile')});
  const paving=mat('#bfc3b5',.95,0,{map:texture('paving')});
  // Floating site section: grass, stone borders and a readable recessed utility level.
  box(30.4,.55,25.4,0,-1.45,1,M.dark).castShadow=false;
  // Four terrain pieces leave a real opening over the recessed basement.
  for(const[x,z,w,d]of[[-11.0,1,7.8,24.8],[7.3,1,15.2,24.8],[-3.7,-5.15,6.8,12.5],[-3.7,10.2,6.8,6.4]]){
    box(w,.3,d,x,-.38,z,M.soil).castShadow=false;
    box(w,.08,d,x,-.18,z,M.grass).castShadow=false;
  }
  box(6.8,.12,7.1,-3.7,-.03,-2.8,M.stone).castShadow=false;
  box(6.8,.12,13.7,3.05,-.03,.3,M.stone).castShadow=false;
  box(7.8,.09,14.4,10.0,-.07,4.1,paving).castShadow=false;
  box(2,.1,4.6,.5,-.04,9.1,paving).castShadow=false;
  // A sunken basement makes its floor-level leak visible in the cutaway.
  box(6.7,.18,6.2,-3.7,-.78,4.1,M.concrete);
  const pickables=[],roomGroups={},roomOutlines={},roomBulbs={},indoorLights={},fans={},airflows={},hazards={},roomSensors={};
  for(const [id,r]of Object.entries(ROOM_DEFS)){
    const g=new THREE.Group();g.position.set(r.x,r.y,r.z);scene.add(g);roomGroups[id]=g;roomSensors[id]={};
    if(id!=='compound'){
      const floor=box(r.w,.14,r.d,0,-.07,0,id==='kitchen'?tileFloor:id==='garage'||id==='basement'?M.concrete:woodFloor,g);
      floor.userData.room=id;pickables.push(floor);
    }else{
      const floor=box(r.w,.025,r.d,0,-.1,0,M.grass,g);floor.userData.room=id;pickables.push(floor);
    }
    const pts=[[-r.w/2,.015,-r.d/2],[r.w/2,.015,-r.d/2],[r.w/2,.015,r.d/2],[-r.w/2,.015,r.d/2]].map(p=>new THREE.Vector3(...p));
    const outline=new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts),new THREE.LineBasicMaterial({color:0xdcc58c,transparent:true,opacity:id===selected?.8:0}));
    g.add(outline);roomOutlines[id]=outline;
    if(['living_room','kitchen','bedroom','garage'].includes(id)){
      const light=new THREE.PointLight(0xffd99f,0,8,2);light.position.set(0,2.3,0);g.add(light);indoorLights[id]=light;
    }
  }
  // Back walls with actual window openings; front and internal walls are sectioned.
  function windowWall(x,z,w,axis='x',height=2.8){
    const g=new THREE.Group();g.position.set(x,.26,z);if(axis==='z')g.rotation.y=Math.PI/2;scene.add(g);
    box(w,.9,.17,0,.45,0,M.wall,g);box(w,.35,.17,0,height-.175,0,M.wall,g);
    for(const px of[-w/2+.16,w/2-.16])box(.32,height,.19,px,height/2,0,M.wall,g);
    const glass=box(w-.65,1.5,.04,0,1.66,0,M.glass,g);glass.castShadow=false;
    box(w-.6,.07,.13,0,.94,0,M.black,g);box(w-.6,.07,.13,0,2.43,0,M.black,g);
    for(const px of[-(w-.6)/2,0,(w-.6)/2])box(.05,1.54,.1,px,1.68,0,M.black,g);
    box(w,.07,.3,0,.89,0,M.trim,g);return g;
  }
  windowWall(-3.7,-6.12,6.6);windowWall(3.05,-6.12,6.55);
  windowWall(-6.98,-2.8,6.8,'z',2.65);
  box(.2,.95,6.2,-6.98,-.18,4.1,M.wall);
  box(.2,.75,12.8,-.38,.635,.3,M.wall);
  box(6.7,.75,.2,3.05,.635,-.75,M.wall);
  box(.2,.7,12.8,6.35,.61,.3,M.wall);
  box(13.6,.45,.2,-.3,.48,6.92,M.wall);
  // Stone terrace and walnut entrance threshold.
  box(6.6,.16,1.45,3.1,.09,7.6,paving);box(2,.13,1.45,.3,.16,7.6,M.wood);
  for(let i=0;i<4;i++)box(2.1-i*.1,.1,1.0,.3,.05-i*.07,8.25+i*.45,M.stone);
  const doors={};
  function door(id,x,z,width=1.1){
    const pivot=new THREE.Group();pivot.position.set(x,.26,z);scene.add(pivot);
    box(width,1.95,.08,width/2,.975,0,M.dark,pivot);
    box(width-.12,1.15,.025,width/2,1.24,.05,M.glass,pivot).castShadow=false;
    box(.05,.25,.07,width-.15,.98,.08,M.brass,pivot);
    doors[id]={pivot,target:0};return pivot;
  }
  door('living_room',-.8,6.98,1.35);door('bedroom',.05,.9,.95);
  // Living room: sectional sofa, upholstery, rug, coffee table, media console.
  const living=roomGroups.living_room;
  box(4.7,.025,3.7,-.15,.025,.65,M.rug,living);
  for(let i=0;i<14;i++)box(4.68,.006,.018,-.15,.043,-1.1+i*.26,mat(i%2?'#b6a382':'#d2c19e'),living).castShadow=false;
  box(4.35,.38,1.35,-.1,.39,-1.55,M.sofa,living,true);
  box(4.35,.85,.28,-.1,.73,-2.15,M.sofa,living,true);
  box(1.35,.38,2.55,-1.61,.39,-.66,M.sofa,living,true);
  for(let i=0;i<3;i++)box(1.12,.16,1.1,-1.35+i*1.25,.65,-1.5,M.cushion,living,true);
  box(1.1,.16,1.5,-1.6,.65,-.12,M.cushion,living,true);
  for(const[x,z]of[[-2.18,-1.7],[1.96,-1.7],[-1.7,.48]])box(.28,.7,1.1,x,.54,z,M.sofa,living,true);
  const pillow1=box(.65,.55,.22,-1.2,1.0,-1.85,M.green,living,true);pillow1.rotation.z=.14;
  const pillow2=box(.65,.5,.2,1.1,.98,-1.87,mat('#a18465'),living,true);pillow2.rotation.z=-.14;
  box(2.1,.13,1.15,.35,.56,.65,M.walnut,living,true);
  for(const[x,z]of[[-.45,.35],[1.12,.95]])box(.1,.48,.1,x,.28,z,M.dark,living);
  box(.5,.055,.36,-.1,.66,.6,M.white,living);box(.43,.04,.32,-.14,.71,.61,M.green,living);
  cyl(.16,.15,.8,.7,.8,M.brass,living);
  box(3.35,.5,.5,.1,.28,2.5,M.walnut,living,true);
  const tv=box(2.8,1.35,.09,.1,1.28,2.49,M.black,living);tv.rotation.y=Math.PI;
  const tvScreen=box(2.62,1.16,.025,.1,1.29,2.43,M.screen,living);
  box(.55,.06,.3,.1,.61,2.49,M.black,living);
  // Kitchen cabinets, countertop, sink, induction hob, refrigerator and island.
  const kitchen=roomGroups.kitchen;
  box(5.1,.85,.8,0,.44,-1.95,M.green,kitchen);
  box(5.3,.1,.94,0,.91,-1.95,M.white,kitchen);
  for(let i=0;i<6;i++){box(.035,.64,.035,-2.2+i*.85,.46,-1.52,M.brass,kitchen);box(.008,.8,.015,-2.55+i*.85,.47,-1.53,M.dark,kitchen);}
  box(3.9,.63,.42,-.4,1.95,-2.05,M.wall,kitchen);
  for(let i=0;i<5;i++)box(.014,.57,.025,-2.33+i*.78,1.95,-1.82,M.dark,kitchen);
  box(.75,.035,.5,-1.3,.985,-1.93,M.steel,kitchen,true);box(.56,.045,.35,-1.3,1.0,-1.93,M.dark,kitchen,true);
  pipe([-1.0,1,-2.1],[-1.0,1.38,-2.1],.035,M.steel,kitchen);pipe([-1.0,1.38,-2.1],[-1.3,1.38,-1.9],.035,M.steel,kitchen);
  box(1.2,.035,.65,1.35,.99,-1.95,M.black,kitchen,true);
  for(const[x,z]of[[1.05,-2.1],[1.65,-2.1],[1.05,-1.8],[1.65,-1.8]])cyl(.15,.01,x,1.02,z,M.steel,kitchen);
  const freezerMat=M.steel.clone();box(.95,2.05,.85,2.48,1.025,-.5,freezerMat,kitchen,true);
  box(.018,2,.035,2.48,1.025,-.06,M.dark,kitchen);box(.04,.45,.05,2.34,1.1,-.025,M.black,kitchen);
  box(2.75,.85,1.15,-.25,.44,.3,M.walnut,kitchen);
  box(2.98,.12,1.35,-.25,.92,.3,M.white,kitchen,true);
  for(const x of[-1,.4]){cyl(.29,.09,x,.63,1.37,M.dark,kitchen);cyl(.07,.58,x,.3,1.37,M.black,kitchen);cyl(.29,.035,x,.035,1.37,M.black,kitchen);}
  const bowls=[cyl(.23,.11,.45,1.05,.25,M.terracotta,kitchen),sphere(.38,1.15,.25,.1,.1,.1,mat('#c69b57'),kitchen)];
  // Bedroom: linen bed, a walnut headboard and two bedside tables.
  const bedroom=roomGroups.bedroom;
  box(3.3,.02,4.6,.1,.02,.5,mat('#c1b6a2'),bedroom);
  box(2.6,.33,3.6,.1,.26,.3,M.walnut,bedroom,true);
  box(2.55,.28,3.5,.1,.54,.3,M.white,bedroom,true);
  box(2.67,1.15,.16,.1,.68,-1.55,M.walnut,bedroom,true);
  box(2.55,.13,2.15,.1,.74,1,mat('#7d8c7a'),bedroom,true);
  for(const x of[-.55,.75])box(1.02,.18,.7,x,.79,-.78,M.cushion,bedroom,true);
  for(const x of[-1.8,2]){box(.6,.58,.62,x,.3,-1.0,M.walnut,bedroom,true);box(.36,.035,.03,x,.36,-.67,M.brass,bedroom);}
  box(1.0,2.0,.55,2.5,1.02,2.8,M.wall,bedroom);
  for(let i=0;i<6;i++)box(.01,1.9,.02,2.05+i*.18,1.02,2.51,M.wood,bedroom);
  // Basement utility: boiler, laundry, supply pipes, control panel and stairs.
  const basement=roomGroups.basement;
  box(6.4,.9,.18,0,.45,-2.8,M.wall,basement);
  for(const x of[-1.45,-.2]){
    box(1.02,1.12,.85,x,.56,-1.8,M.white,basement,true);
    const drum=cyl(.33,.08,x,.55,-1.32,M.steel,basement);drum.rotation.x=Math.PI/2;
    const glass=cyl(.25,.09,x,.55,-1.26,M.glass,basement);glass.rotation.x=Math.PI/2;
    box(.5,.1,.04,x,.98,-1.34,M.dark,basement);
  }
  cyl(.45,1.8,1.6,.9,-1.7,M.white,basement);
  pipe([1.5,1.8,-1.7],[1.5,2.3,-1.7],.04,M.brass,basement);
  pipe([-2.7,1.5,-2.5],[2.6,1.5,-2.5],.04,M.brass,basement);
  pipe([1.5,2.3,-1.7],[1.5,2.3,-2.5],.04,M.brass,basement);
  box(.6,.8,.15,2.85,1.2,-1.4,M.dark,basement);
  for(let i=0;i<7;i++)box(.85,.13+i*.12,.38,-2.6,(.13+i*.12)/2,-.9+i*.38,M.stone,basement);
  pipe([-3.02,1.0,-1.05],[-3.02,1.85,1.5],.025,M.steel,basement);
  // Garage: parked vehicle, storage/workbench and an eight-port network switch.
  const garage=roomGroups.garage;
  box(5.6,2.6,.18,0,1.3,-3.65,M.wall,garage);box(.18,1.15,7.3,2.75,.575,0,M.wall,garage);
  box(.18,.8,7.3,-2.75,.4,0,M.wall,garage);
  for(const x of[-2.25,2.25])box(.22,2.5,.3,x,1.25,3.55,M.trim,garage);
  box(4.7,.22,.3,0,2.57,3.55,M.trim,garage);
  const garageDoor=new THREE.Group();garageDoor.position.set(0,2.5,3.45);garage.add(garageDoor);
  for(let i=0;i<5;i++)box(4.3,.44,.08,0,-.23-i*.45,0,M.dark,garageDoor);
  doors.garage={pivot:garageDoor,target:0,garage:true};
  const car=new THREE.Group();car.position.set(-.25,0,.3);garage.add(car);
  const carPaint=mat('#657b78',.32,.55);
  box(1.85,.49,3.65,0,.54,0,carPaint,car,true);
  box(1.6,.56,1.86,0,1.03,.15,carPaint,car,true);
  const windshield=box(1.5,.5,.07,0,1.06,1.04,M.glass,car);windshield.rotation.x=-.28;
  box(1.5,.4,.08,0,1.07,-.82,M.glass,car).rotation.x=.2;
  for(const x of[-.82,.82])box(.025,.34,1.65,x,1.1,.15,M.glass,car);
  for(const x of[-.94,.94])for(const z of[-1.12,1.12]){
    const tire=cyl(.34,.19,x,.35,z,M.black,car);tire.rotation.z=Math.PI/2;
    const hub=cyl(.18,.205,x,.35,z,M.steel,car);hub.rotation.z=Math.PI/2;
  }
  for(const x of[-.64,.64])box(.36,.12,.05,x,.66,1.86,M.lamp,car,true);
  box(2.6,.9,.65,0,.45,-3.1,M.walnut,garage);box(2.75,.12,.8,0,.95,-3.1,M.steel,garage);
  box(.9,.42,.55,.2,1.2,-3.1,M.black,garage);
  const networkLeds=[];
  for(let i=0;i<8;i++){
    box(.065,.065,.02,-.15+i*.095,1.2,-2.815,M.steel,garage);
    const led=box(.035,.03,.018,-.15+i*.095,1.3,-2.81,M.led.clone(),garage);networkLeds.push(led);
  }
  // Living plants: layered leaves rather than glowing markers.
  const plants=[];
  function plant(parent,x,z,size=1,id='compound'){
    const g=new THREE.Group();g.position.set(x,0,z);g.scale.setScalar(size);parent.add(g);
    cyl(.25,.42,0,.21,0,M.terracotta,g);cyl(.23,.025,0,.43,0,M.soil,g);
    const leaves=[];
    for(let i=0;i<7;i++){
      const a=i*2.399,h=.72+(i%3)*.22;
      pipe([0,.42,0],[Math.sin(a)*.23,h,Math.cos(a)*.23],.014,M.leaf,g);
      const leaf=sphere(Math.sin(a)*.28,h,Math.cos(a)*.28,.14,.32,.08,(i%2?M.leaf:M.leaf2).clone(),g);
      leaf.rotation.set(Math.sin(a)*.55,a,Math.cos(a)*.55);leaves.push(leaf);
    }
    plants.push({id,leaves});return g;
  }
  plant(living,2.6,-2.5,1.05,'living_room');plant(living,-2.6,2.5,.75,'living_room');
  plant(bedroom,-2.35,2.9,1.05,'bedroom');plant(kitchen,-2.35,-1.9,.42,'kitchen');
  function tree(x,z,size=1){
    const g=new THREE.Group();g.position.set(x,-.13,z);g.scale.setScalar(size);scene.add(g);
    cyl(.14,2.1,0,1.05,0,M.walnut,g);
    sphere(0,2.25,0,.9,1.0,.85,M.leaf,g);
    sphere(-.52,2.0,.18,.62,.73,.65,M.leaf2,g);sphere(.46,2.3,-.16,.63,.75,.65,M.leaf,g);
    cyl(.83,.05,0,.04,0,M.soil,g);
  }
  for(const[x,z,s]of[[-11,-7,1.25],[-12,-3,1],[-12,3,1.1],[-10,9,1.2],[10,-8,1.25],[13,-5,1.1],[13,9,.85]])tree(x,z,s);
  for(let i=0;i<6;i++)box(2,.08,.75,-8.8,-.09,-3+i*1.65,paving);
  for(const x of[-10.6,-8.8])for(const z of[-4,4.2])plant(scene,x,z,.85,'compound');
  // Front landscaping, garden beds and path lights.
  box(5.2,.12,2.5,-5.5,-.06,10.3,M.soil);
  for(let i=0;i<8;i++)sphere(-7.7+i*.63,.17,10.4,.3,.27,.35,i%2?M.leaf2:M.leaf);
  for(let i=0;i<4;i++)box(1.7,.08,.8,-5.3,-.08,7.8+i*.92,paving);
  const fence=new THREE.Group();scene.add(fence);
  box(30,.68,.2,0,.18,-11.35,M.stone,fence);box(.2,.68,24.8,-14.8,.18,1,M.stone,fence);
  box(.2,.68,24.8,14.8,.18,1,M.stone,fence);
  box(20,.68,.2,-4.8,.18,13.35,M.stone,fence);box(3.3,.68,.2,13.15,.18,13.35,M.stone,fence);
  for(const x of[-14.8,14.8])for(let z=-11;z<=13;z+=4)box(.32,1.15,.32,x,.39,z,M.wall,fence);
  const wireMat=new THREE.LineBasicMaterial({color:'#606b62'});
  for(const y of[.75,.88,1.01]){
    const p=[[-14.8,y,13.2],[-14.8,y,-11.35],[14.8,y,-11.35],[14.8,y,13.2]].map(v=>new THREE.Vector3(...v));
    fence.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(p),wireMat));
  }
  const gate=new THREE.Group();gate.position.set(7.6,.4,13.3);scene.add(gate);
  box(6.0,.9,.12,0,0,0,M.dark,gate);for(let i=0;i<19;i++)box(.025,.8,.07,-2.8+i*.31,0,-.08,M.steel,gate);
  box(.5,.06,.25,4.65,.6,13.22,M.black);box(.6,.06,.25,10.65,.6,13.22,M.black);
  const lamps=[];
  for(const[x,z]of[[-8.6,-7.8],[-8.6,6.5],[-1.1,8.5],[2,10.5],[6.5,11.6],[11.5,-4.8],[12,9.5]]){
    box(.12,.68,.12,x,.18,z,M.black);
    const bulb=box(.15,.09,.15,x,.56,z,M.lamp.clone());lamps.push(bulb);
  }
  const acUnits={};
  for(const[id,x,z]of[['living_room',-1.3,-3.12],['bedroom',-.8,-3.4],['kitchen',-.9,-2.56]]){
    const g=roomGroups[id];box(1.1,.27,.21,x,2.15,z,M.white,g,true);
    for(let i=0;i<4;i++)box(.85,.012,.04,x,2.08+i*.035,z+.12,M.steel,g);
    const led=box(.045,.025,.02,x+.38,2.15,z+.12,M.led.clone(),g);acUnits[id]=led;
    const positions=new Float32Array(18*3);const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.BufferAttribute(positions,3));
    const p=new THREE.Points(geo,new THREE.PointsMaterial({color:0x93c9d1,size:.045,transparent:true,opacity:.4}));
    p.position.set(x,2,z+.22);g.add(p);p.visible=false;airflows[id]=p;
  }
  // Ceiling fan and pendants remain visible in the roof-off architectural view.
  const fan=new THREE.Group();fan.position.set(-.2,2.2,-.4);living.add(fan);
  cyl(.12,.15,0,.04,0,M.dark,fan);
  for(let i=0;i<3;i++){const blade=box(.16,.035,1.5,0,0,.65,M.walnut,fan,true);const holder=new THREE.Group();fan.remove(blade);holder.rotation.y=i*Math.PI*2/3;holder.add(blade);fan.add(holder);}fans.living_room=fan;
  for(const[id,x,z]of[['kitchen',-.25,.3],['bedroom',-1.8,-1.0],['bedroom',2,-1.0],['living_room',2.25,1.8]]){
    const g=roomGroups[id],y=id==='bedroom'?.83:2.05;
    cyl(.025,id==='bedroom'?.28:.52,x,y+.22,z,M.brass,g);
    const shade=new THREE.Mesh(new THREE.ConeGeometry(id==='bedroom'?.18:.32,.24,16,1,true),M.brass);shade.position.set(x,y,z);g.add(shade);
    const bulb=sphere(x,y-.08,z,.08,.05,.08,M.lamp.clone(),g);(roomBulbs[id]??=[]).push(bulb);
  }
  const roof=new THREE.Group();scene.add(roof);roof.visible=false;
  for(const[x,z,w,d,y]of[[-3.7,-2.8,7.2,7.3,3.25],[3.1,.25,7.2,14.1,3.05],[-3.7,4.1,7.2,6.7,2.1],[10.1,3.2,6.1,8,2.95]]){
    box(w,.2,d,x,y,z,M.dark,roof);box(w+.05,.17,d+.05,x,y-.15,z,M.wood,roof);
  }
  // A small, recognizable dog. Sensor location drives its movement.
  const pet=new THREE.Group();scene.add(pet);
  const fur=mat('#ae8050'),furDark=mat('#745139');
  sphere(0,.28,0,.2,.22,.4,fur,pet);sphere(0,.47,.37,.2,.22,.21,fur,pet);
  sphere(0,.41,.55,.13,.09,.16,furDark,pet);
  for(const x of[-.16,.16]){sphere(x,.43,.3,.07,.18,.12,furDark,pet);sphere(x*.65,.53,.53,.026,.03,.025,M.black,pet);}
  const petLegs=[];for(const x of[-.13,.13])for(const z of[-.22,.22])petLegs.push(box(.08,.28,.08,x,.13,z,fur,pet,true));
  pipe([0,.34,-.3],[0,.64,-.58],.05,furDark,pet);
  pet.visible=false;let petTarget=new THREE.Vector3(-3.5,.27,-1);
  let petSeen=false,perimeterAlarm=false,perimeterLampLevel=null,sceneName='normal';
  const intruder=new THREE.Group();intruder.position.set(-11.2,-.1,9);intruder.visible=false;scene.add(intruder);
  cyl(.18,.7,0,.85,0,M.dark,intruder);sphere(0,1.4,0,.17,.2,.17,M.sofa,intruder);
  for(const x of[-.13,.13]){box(.13,.55,.14,x,.29,0,M.black,intruder);box(.12,.55,.13,x*2,.88,0,M.dark,intruder);}
  // Camera heads and a translucent, directional detection cone.
  const cameras=[];
  for(const[x,z,angle]of[[-7,-6.1,-.5],[6.4,6.9,.5],[12.8,6.8,1.7]]){
    const g=new THREE.Group();g.position.set(x,2.6,z);g.rotation.y=angle;scene.add(g);
    box(.18,.18,.45,0,0,.12,M.white,g,true);box(.12,.12,.02,0,0,.36,M.black,g);
    const cone=new THREE.Mesh(new THREE.ConeGeometry(1.6,4,24,1,true),new THREE.MeshBasicMaterial({color:0xcab36f,transparent:true,opacity:.065,depthWrite:false,side:THREE.DoubleSide}));
    cone.rotation.x=-Math.PI/2;cone.position.set(0,-.5,2);cone.visible=false;g.add(cone);cameras.push({g,cone,base:angle});
  }
  function glowTexture(){
    const c=document.createElement('canvas');c.width=c.height=64;const ctx=c.getContext('2d');
    const grad=ctx.createRadialGradient(32,32,0,32,32,32);grad.addColorStop(0,'rgba(255,255,240,1)');grad.addColorStop(.2,'rgba(255,210,100,.95)');grad.addColorStop(.55,'rgba(255,100,20,.35)');grad.addColorStop(1,'rgba(255,40,0,0)');
    ctx.fillStyle=grad;ctx.fillRect(0,0,64,64);return new THREE.CanvasTexture(c);
  }
  const fireTex=glowTexture();
  function clearHazard(id){
    if(!hazards[id])return;
    const h=hazards[id];scene.remove(h.group);
    h.group.traverse(o=>{if(o.geometry&&o.geometry!==unitBox&&o.geometry!==sphereGeo)o.geometry.dispose();if(o.material)o.material.dispose();});
    delete hazards[id];
  }
  function hazardKind(s){
    if(s.smoke?.value==='detected'||Number(s.temperature?.value)>45)return'fire';
    if(['leak_detected','detected',true,1].includes(s.water?.value))return'water';
    if(Number(s.freezer_temp?.value)>-5)return'freezer';
    if(s.smoke?.value==='trace'||Number(s.power_watts?.value)>2000||s.smart_switch?.value==='tripped')return'power';
    return'';
  }
  function setHazard(id,kind){
    if((hazards[id]?.kind||'')===kind)return;clearHazard(id);if(!kind)return;
    const r=ROOM_DEFS[id],g=new THREE.Group();g.position.set(r.x,r.y,r.z);scene.add(g);
    const h={kind,group:g,t:0};
    if(kind==='water'){
      const puddle=new THREE.Mesh(new THREE.CircleGeometry(1,40),M.water.clone());puddle.rotation.x=-Math.PI/2;puddle.position.set(.65,.055,-.4);puddle.scale.set(1.7,1.1,1);g.add(puddle);h.puddle=puddle;
      for(let i=0;i<3;i++){const ripple=new THREE.Mesh(new THREE.RingGeometry(.96,1,40),new THREE.MeshBasicMaterial({color:0xc2e9e9,transparent:true,opacity:.25,side:THREE.DoubleSide,depthWrite:false}));ripple.rotation.x=-Math.PI/2;ripple.position.copy(puddle.position);ripple.position.y+=.01;g.add(ripple);(h.ripples??=[]).push(ripple);}
    }else{
      const count=kind==='fire'?90:38,geo=new THREE.BufferGeometry(),arr=new Float32Array(count*3);
      geo.setAttribute('position',new THREE.BufferAttribute(arr,3));
      const material=new THREE.PointsMaterial({map:fireTex,color:kind==='freezer'?0x95e9ff:kind==='power'?0xffd886:0xffa04a,size:kind==='fire'?.8:.28,transparent:true,opacity:.9,depthWrite:false,blending:THREE.AdditiveBlending});
      const p=new THREE.Points(geo,material);p.position.set(kind==='freezer'?2.45:kind==='power'?1.5:.8,.1,kind==='freezer'?-.5:-1.5);g.add(p);h.points=p;h.count=count;
      const light=new THREE.PointLight(kind==='freezer'?0x76c3dc:0xff7b2b,kind==='fire'?12:3,6,2);light.position.copy(p.position);light.position.y=.9;g.add(light);h.light=light;
      if(kind==='fire'){
        const smokeGeo=new THREE.BufferGeometry();smokeGeo.setAttribute('position',new THREE.BufferAttribute(new Float32Array(30*3),3));
        const smoke=new THREE.Points(smokeGeo,new THREE.PointsMaterial({color:0x6e756c,size:1.1,transparent:true,opacity:.22,depthWrite:false,map:fireTex}));smoke.position.copy(p.position);g.add(smoke);h.smoke=smoke;
      }
    }
    hazards[id]=h;
  }
  function setSensor(id,sensor,value,anomaly=false){
    if(sensor==='pet_location'){
      const r=ROOM_DEFS[String(value)];if(r){petTarget.set(r.x+.6,r.y,r.z+.8);if(!petSeen)pet.position.copy(petTarget);petSeen=true;pet.visible=true;}return;
    }
    if(!ROOM_DEFS[id])return;
    const s=roomSensors[id];s[sensor]={value,anomaly};
    setHazard(id,hazardKind(s));
    if(sensor==='door'&&doors[id])doors[id].target=value==='open'?Math.PI*.42:0;
    if(sensor==='electric_field'&&id==='compound'){perimeterAlarm=['disturbed','triggered',true].includes(value);intruder.visible=perimeterAlarm;cameras.forEach(c=>c.cone.visible=perimeterAlarm);}
    if(sensor==='lamp_brightness'&&id==='compound')perimeterLampLevel=Number(value)/100;
    if(sensor==='plant_moisture'){
      const dry=Number(value)<25;
      plants.filter(p=>p.id===id).forEach(p=>p.leaves.forEach((l,i)=>{l.material.color.set(dry?'#a09256':i%2?'#5b7651':'#718b5c');l.scale.y=dry?.22:.32;}));
    }
  }
  function setNetwork(values){networkLeds.forEach((led,i)=>{const v=values[i];led.material.color.set(v==null?'#6d7871':v>85?'#df7157':'#8fbb8c');led.material.emissive.copy(led.material.color);led.material.emissiveIntensity=v==null?.1:1;});}
  function setLighting(value){
    night=value;hemi.intensity=night?.9:2.2;sun.intensity=night?.25:3.1;fill.intensity=night?.65:1.3;renderer.toneMappingExposure=night?1.3:1.15;
  }
  function setScene(value){
    sceneName=value;
    if(value==='movie_night'||value==='sleep')setLighting(true);
    if(value==='morning')setLighting(false);
    tvScreen.material.emissiveIntensity=value==='movie_night'?1.8:value==='sleep'||value==='away'?.03:.4;
  }
  function reset(){
    Object.keys(hazards).forEach(clearHazard);
    for(const id of Object.keys(roomSensors))roomSensors[id]={};
    for(const p of plants)p.leaves.forEach((l,i)=>{l.material.color.set(i%2?'#5b7651':'#718b5c');l.scale.y=.32;});
    Object.values(doors).forEach(d=>d.target=0);pet.visible=false;petSeen=false;perimeterAlarm=false;intruder.visible=false;
    perimeterLampLevel=null;sceneName='normal';cameras.forEach(c=>c.cone.visible=false);setNetwork(Array(8).fill(null));setLighting(false);
  }
  function focus(id){
    if(!ROOM_DEFS[id])return;selected=id;
    const r=ROOM_DEFS[id];cameraMove={pos:new THREE.Vector3(r.x+12,14,r.z+15),target:new THREE.Vector3(r.x,r.y+.2,r.z)};
    Object.entries(roomOutlines).forEach(([key,line])=>line.material.opacity=key===id?.85:0);
  }
  function home(){cameraMove={pos:homePosition.clone(),target:homeTarget.clone()};}
  controls.addEventListener('start',()=>cameraMove=null);
  const ray=new THREE.Raycaster(),mouse=new THREE.Vector2();let pointerStart=null;
  canvas.addEventListener('pointerdown',e=>pointerStart={x:e.clientX,y:e.clientY});
  canvas.addEventListener('pointerup',e=>{
    if(!pointerStart||Math.hypot(e.clientX-pointerStart.x,e.clientY-pointerStart.y)>5)return;
    const b=canvas.getBoundingClientRect();mouse.set((e.clientX-b.left)/b.width*2-1,-(e.clientY-b.top)/b.height*2+1);ray.setFromCamera(mouse,camera);
    const hit=ray.intersectObjects(pickables)[0];if(hit)onSelect(hit.object.userData.room);
  });
  const observer=new ResizeObserver(()=>{
    const w=Math.max(1,viewport.clientWidth),h=Math.max(1,viewport.clientHeight);renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();
  });observer.observe(viewport);
  // Batch only static geometry. Doors, fans, pet, camera heads, and plant
  // leaves keep their own transforms; material-driven indicators stay live.
  const animatedRoots=new Set([roof,fan,pet,intruder,gate,...cameras.map(c=>c.g),...Object.values(doors).map(d=>d.pivot)]);
  const animatedLeaves=new Set(plants.flatMap(p=>p.leaves));
  scene.updateMatrixWorld(true);
  const batches=new Map();
  scene.traverse(o=>{
    if(!o.isMesh||o.isInstancedMesh||o.material.transparent||animatedLeaves.has(o))return;
    for(let p=o;p;p=p.parent)if(animatedRoots.has(p))return;
    const key=[o.geometry.uuid,o.material.uuid,o.castShadow,o.receiveShadow].join('/');
    if(!batches.has(key))batches.set(key,[]);batches.get(key).push(o);
  });
  for(const objects of batches.values()){
    if(objects.length<3)continue;
    const first=objects[0],batch=new THREE.InstancedMesh(first.geometry,first.material,objects.length);
    batch.castShadow=first.castShadow;batch.receiveShadow=first.receiveShadow;
    objects.forEach((o,i)=>{batch.setMatrixAt(i,o.matrixWorld);o.removeFromParent();});
    batch.instanceMatrix.needsUpdate=true;batch.computeBoundingSphere();scene.add(batch);
  }
  let previous=performance.now(),lastFrame=0,frameCount=0,fpsTime=previous,fps=0,alive=true;
  const projected=new THREE.Vector3(),direction=new THREE.Vector3();
  function animate(now){
    if(!alive)return;requestAnimationFrame(animate);
    if(now-lastFrame<(quality==='balanced'?1000/30:1000/60)-1)return;
    lastFrame=now;
    const dt=Math.min((now-previous)/1000,.06);previous=now;
    if(document.hidden)return;
    if(cameraMove){
      const a=reduced?1:1-Math.exp(-dt*4.2);camera.position.lerp(cameraMove.pos,a);controls.target.lerp(cameraMove.target,a);
      if(camera.position.distanceTo(cameraMove.pos)<.03)cameraMove=null;
    }
    controls.update();
    const t=now/1000;
    for(const[id,r]of Object.entries(ROOM_DEFS)){
      const sensors=roomSensors[id],ac=sensors.ac_status?.value==='on',brightness=sensors.lamp_brightness?.value;
      if(indoorLights[id])indoorLights[id].intensity=(night?8:1.0)*(brightness==null?sceneName==='away'?.1:.7:Number(brightness)/100);
      (roomBulbs[id]||[]).forEach(b=>b.material.emissiveIntensity=night?1.8:.45);
      if(fans[id]&&ac&&!reduced)fans[id].rotation.y+=dt*4;
      if(acUnits[id]){acUnits[id].material.emissiveIntensity=ac?2:.04;airflows[id].visible=ac;}
      if(ac&&airflows[id]){
        const a=airflows[id].geometry.attributes.position;for(let i=0;i<a.count;i++){const f=(t*.45+i/18)%1;a.setXYZ(i,(i%3-1)*.22,-f*1.4,f*.7);}a.needsUpdate=true;
      }
      if(roomOutlines[id])roomOutlines[id].material.opacity=Object.values(sensors).some(s=>s.anomaly)?(.5+Math.sin(t*3)*.2):selected===id?.75:0;
    }
    for(const d of Object.values(doors)){
      if(d.garage)d.pivot.rotation.x=THREE.MathUtils.damp(d.pivot.rotation.x,-d.target,5,dt);
      else d.pivot.rotation.y=THREE.MathUtils.damp(d.pivot.rotation.y,d.target,5,dt);
    }
    const level=perimeterLampLevel??(night?.85:.12);lamps.forEach(b=>b.material.emissiveIntensity=level*2);
    wireMat.color.set(perimeterAlarm?(Math.sin(t*5)>0?'#f6b16c':'#8d6246'):'#606b62');
    cameras.forEach((c,i)=>{if(perimeterAlarm&&!reduced)c.g.rotation.y=c.base+Math.sin(t*.7+i)*.25;});
    if(pet.visible){
      const distance=pet.position.distanceTo(petTarget);direction.copy(petTarget).sub(pet.position);
      if(distance>.03){pet.rotation.y=Math.atan2(direction.x,direction.z);pet.position.lerp(petTarget,1-Math.exp(-dt*1.8));}
      petLegs.forEach((leg,i)=>leg.rotation.x=!reduced&&distance>.03?Math.sin(t*10+i*Math.PI)*.35:0);
    }
    for(const h of Object.values(hazards)){
      h.t+=dt;
      if(h.kind==='water'){
        h.puddle.scale.set(1.3+Math.min(h.t*.05,.7),.85+Math.min(h.t*.03,.4),1);
        h.ripples.forEach((r,i)=>{const f=(h.t*.3+i/3)%1;r.scale.setScalar(.2+f*1.6);r.material.opacity=(1-f)*.25;});
      }else{
        const a=h.points.geometry.attributes.position;
        for(let i=0;i<h.count;i++){
          const f=(h.t*(h.kind==='fire'?.65:1.7)+i*.618)%1,angle=i*2.399;
          a.setXYZ(i,Math.sin(angle)*(1-f)*.55,f*(h.kind==='fire'?2.3:.7),Math.cos(angle)*(1-f)*.4);
        }a.needsUpdate=true;h.light.intensity=(h.kind==='fire'?10:3)+Math.sin(t*9)*1.5;
        if(h.smoke){const a=h.smoke.geometry.attributes.position;for(let i=0;i<a.count;i++){const f=(h.t*.18+i*.618)%1;a.setXYZ(i,Math.sin(i*2.4)*f*.7,.8+f*3.2,Math.cos(i*2.4)*f*.5);}a.needsUpdate=true;}
      }
    }
    renderer.render(scene,camera);
    frameCount++;if(now-fpsTime>1000){fps=Math.round(frameCount*1000/(now-fpsTime));frameCount=0;fpsTime=now;}
    const labels={};for(const[id,r]of Object.entries(ROOM_DEFS)){projected.set(...r.label).project(camera);labels[id]={x:(projected.x*.5+.5)*viewport.clientWidth,y:(-.5*projected.y+.5)*viewport.clientHeight,visible:projected.z<1&&projected.x>-1&&projected.x<1&&projected.y>-1&&projected.y<1};}
    onFrame(labels,fps);
  }
  requestAnimationFrame(animate);
  canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();document.getElementById('loading').hidden=false;document.querySelector('#loading strong').textContent='Graphics paused';document.querySelector('#loading>span:last-child').textContent='Reload this page to restore the 3D view.';});
  return{
    focus,home,setSensor,setScene,setNetwork,reset,setNight:setLighting,
    toggleNight(){setLighting(!night);return night;},
    toggleRoof(){roofOn=!roofOn;roof.visible=roofOn;return roofOn;},
    toggleQuality(){quality=quality==='balanced'?'cinematic':'balanced';renderer.setPixelRatio(Math.min(devicePixelRatio||1,quality==='balanced'?1.5:2));sun.shadow.mapSize.set(quality==='balanced'?1024:2048,quality==='balanced'?1024:2048);if(sun.shadow.map){sun.shadow.map.dispose();sun.shadow.map=null;}renderer.setSize(viewport.clientWidth,viewport.clientHeight,false);return quality;},
    getStats(){return{drawCalls:renderer.info.render.calls,triangles:renderer.info.render.triangles,hazards:Object.fromEntries(Object.entries(hazards).map(([id,h])=>[id,h.kind])),doors:Object.fromEntries(Object.entries(doors).map(([id,d])=>[id,d.target])),perimeterAlarm,night,roofOn,quality};},
    dispose(){alive=false;observer.disconnect();controls.dispose();renderer.dispose();}
  };
}
