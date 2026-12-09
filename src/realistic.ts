// The realistic view, chosen in View: light from a sky drawn in code (no image to download), the model's sun casting
// shadows, ambient occlusion where surfaces meet (GTAO), temporal anti-aliasing (TRAA), and each unit's colour with a
// texture drawn in code for its material (sand grains, gravel, layered clay, jointed rock, mixed fill, peat).
// The engineering view stays the default: exact legend colours, no shadows, no post-processing.
import * as THREE from "three/webgpu";
import {builtinAOContext,color,float,mix,mrt,mx_fractal_noise_float,mx_noise_float,mx_worley_noise_float,normalView,output,pass,
  positionLocal,screenUV,smoothstep,uniform,velocity,vec3} from "three/tsl";
import {ao} from "three/addons/tsl/display/GTAONode.js";
import {traa} from "three/addons/tsl/display/TRAANode.js";
import {SkyMesh} from "three/addons/objects/SkyMesh.js";

export type MaterialKind="gravel"|"sand"|"clay"|"rock"|"fill"|"peat"|"sediment";
// The material a unit's name says, in the languages of the logs the app reads.
export function materialKind(name:string):MaterialKind{
  const n=name.toLowerCase();
  if(/fill|made ground|盛土|埋土|dolgu|ophoging|aanvul|remblai/.test(n))return "fill";
  if(/peat|organic|腐植|ピート|泥炭|turba|veen|tourbe/.test(n))return "peat";
  if(/gravel|cobble|boulder|礫|玉石|çakıl|grind|grint|gravier|kies/.test(n))return "gravel";
  if(/rock|bedrock|stone|mudstone|sandstone|siltstone|granite|basalt|andesite|tuff|schist|shale|岩|kaya|rots|roche|fels|group|層群/.test(n))return "rock";
  if(/sand|砂|kum|zand|sable/.test(n))return "sand";
  if(/clay|silt|loam|粘土|シルト|ローム|kil|silt|klei|leem|argile|lehm|ton/.test(n))return "clay";
  return "sediment";
}

// The pattern scale follows the model's size, so textures read at the zoom a model is viewed at.
export const textureScale=uniform(1);

// A unit's colour with its material's texture: the colour stays the legend's, changed by at most about ±18 %.
export function realisticMaterial(hex:string,kind:MaterialKind){
  // Model coordinates (positionLocal), so textures do not stretch with the vertical exaggeration.
  const base=color(hex),p=positionLocal.div(textureScale);
  let shade;
  switch(kind){
    case "sand":     // fine grains with a few darker specks
      shade=float(1).add(mx_noise_float(p.mul(9)).mul(0.08)).sub(smoothstep(0.55,0.75,mx_noise_float(p.mul(23))).mul(0.1));break;
    case "gravel":   // rounded stones in a finer matrix
      shade=mix(float(0.84),float(1.12),smoothstep(0.18,0.32,mx_worley_noise_float(p.mul(3.2)))).add(mx_noise_float(p.mul(14)).mul(0.04));break;
    case "clay":     // smooth, with faint horizontal laminations
      shade=float(1).add(mx_noise_float(vec3(p.x.mul(0.6),p.y.mul(0.6),p.z.mul(7))).mul(0.07)).add(mx_noise_float(p.mul(2)).mul(0.03));break;
    case "rock":     // massive blocks cut by joints
      shade=float(1.02).sub(smoothstep(0.06,0.0,mx_worley_noise_float(p.mul(1.4))).mul(0.22)).add(mx_fractal_noise_float(p.mul(3)).mul(0.05));break;
    case "fill":     // mixed fragments of other materials
      shade=float(1).add(mx_worley_noise_float(p.mul(5)).sub(0.25).mul(0.3)).add(mx_noise_float(p.mul(17)).mul(0.05));break;
    case "peat":     // dark fibrous streaks
      shade=float(0.94).add(mx_noise_float(vec3(p.x.mul(9),p.y.mul(9),p.z.mul(1.5))).mul(0.1));break;
    default:         // other sediments: a soft mottle
      shade=float(1).add(mx_fractal_noise_float(p.mul(2.5)).mul(0.06));
  }
  const m=new THREE.MeshStandardNodeMaterial({roughness:kind==="rock"?0.75:0.95,metalness:0});
  m.colorNode=base.mul(shade.clamp(0.8,1.18));
  return m;
}

// The sky, its light on the scene, the shadows, and the post-processing pipeline.
export function createRealistic(renderer:THREE.WebGPURenderer,scene:THREE.Scene,camera:THREE.PerspectiveCamera){
  let pipeline:THREE.RenderPipeline|undefined,environment:THREE.Texture|undefined,settle=0,on=false;
  const pmrem=new THREE.PMREMGenerator(renderer);
  function makeEnvironment(sunDirection:THREE.Vector3){
    const sky=new SkyMesh(),skyScene=new THREE.Scene();
    sky.scale.setScalar(1000);
    sky.turbidity.value=3;sky.rayleigh.value=1.2;sky.mieCoefficient.value=0.004;sky.mieDirectionalG.value=0.8;
    // The sky is built with y up; the model is z up.
    sky.sunPosition.value.set(sunDirection.x,sunDirection.z,-sunDirection.y);
    skyScene.add(sky);
    skyScene.rotation.x=Math.PI/2;
    environment?.dispose();
    environment=pmrem.fromScene(skyScene,0.02).texture;
    sky.geometry.dispose();(sky.material as THREE.Material).dispose();
  }
  function makePipeline(){
    const prePass=pass(scene,camera);
    prePass.setMRT(mrt({output:normalView}));
    const aoPass=ao(prePass.getTextureNode("depth"),prePass.getTextureNode(),camera);
    aoPass.resolutionScale=0.5;
    const scenePass=pass(scene,camera);
    scenePass.setMRT(mrt({output,velocity}));
    scenePass.contextNode=builtinAOContext(aoPass.getTextureNode().sample(screenUV).r);
    pipeline=new THREE.RenderPipeline(renderer);
    pipeline.outputNode=traa(scenePass.getTextureNode("output"),scenePass.getTextureNode("depth"),scenePass.getTextureNode("velocity"),camera);
  }
  return {
    get on(){return on},
    // `sun`: the model's sun, placed by the app around the model's bounding sphere.
    set(enable:boolean,sun:THREE.DirectionalLight,sphere:THREE.Sphere,hemisphere:THREE.HemisphereLight){
      on=enable;
      renderer.shadowMap.enabled=enable;
      // Neutral tone mapping keeps hues and saturation closest to the legend colours.
      renderer.toneMapping=enable?THREE.NeutralToneMapping:THREE.NoToneMapping;renderer.toneMappingExposure=1;
      sun.castShadow=enable;
      // Most of the ambient light stays the hemisphere's (as in the engineering view), so the legend colours hold.
      hemisphere.intensity=enable?1.1:2.1;
      sun.intensity=enable?2.2:2.4;
      if(!enable){scene.environment=null;return}
      // The shadow camera covers the model's bounding sphere, seen from the sun.
      const r=Math.max(sphere.radius,1),cam=sun.shadow.camera as THREE.OrthographicCamera;
      cam.left=cam.bottom=-r;cam.right=cam.top=r;cam.near=0.01*r;cam.far=sun.position.distanceTo(sphere.center)+2*r;
      cam.updateProjectionMatrix();
      sun.target.position.copy(sphere.center);sun.target.updateMatrixWorld();
      // A texel of the 2048² map spans 2r/2048 of the model: the normal offset is about two texels, against acne.
      sun.shadow.mapSize.set(2048,2048);sun.shadow.bias=-0.0002;sun.shadow.normalBias=r/512;
      makeEnvironment(sun.position.clone().sub(sphere.center).normalize());
      // The sky is HDR and blue (radiance near 5 overhead): a small share of it shades the model by direction; more
      // greys the upward faces and washes the legend colours out.
      scene.environment=environment!;scene.environmentIntensity=0.04;
      textureScale.value=Math.max(r/60,0.5);
      if(!pipeline)makePipeline();
      settle=12;
    },
    // Temporal anti-aliasing builds up over frames: a few more are drawn after each change.
    changed(){if(on)settle=12},
    pending(){return on&&settle>0},
    render(){
      if(settle>0)settle--;
      pipeline!.render();
    },
    dispose(){pipeline?.dispose();environment?.dispose();pmrem.dispose()}
  };
}
