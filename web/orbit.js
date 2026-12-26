'use strict';
// A read-only, simplified material view of Blender's evaluated geometry. Only draw on interaction.
function orbitViewer(host, url, scrub=null) {
  let closed=false, gl, buffer, prog, observer, frame
  const note=host.querySelector('.orbitInfo'), canvas=host.querySelector('canvas')
  const parts=host.querySelector('select'),reset=host.querySelector('button')
  const vert=`#version 300 es
  precision highp float;
  layout(location=0) in vec3 pos;
  layout(location=1) in vec3 normal;
  layout(location=2) in vec4 base;
  uniform mat3 camera;
  uniform mat3 rotation;
  uniform vec3 shift;
  uniform vec3 center;
  uniform vec3 scale;
  uniform vec2 offset;
  out vec3 N;
  out vec4 albedo;
  void main(){
    vec3 p=camera*(rotation*pos+shift-center);
    gl_Position=vec4(p*scale+vec3(offset,0.),1.);
    N=camera*rotation*normal;albedo=base;
  }`
  const frag=`#version 300 es
  precision highp float;
  in vec3 N;
  in vec4 albedo;
  out vec4 outColor;
  void main(){
    vec3 n=normalize(N);
    if(!gl_FrontFacing)n=-n;
    vec3 v=vec3(0,0,1);
    vec3 k=normalize(vec3(-.5,.87,.78)), f=normalize(vec3(.68,.3,.45));
    float a=max(dot(n,k),0.),b=max(dot(n,f),0.);
    float rim=pow(1.-clamp(n.z,0.,1.),3.)*.22;
    float spec=pow(max(0.,dot(n,normalize(k+v))),38.)+.59*pow(max(0.,dot(n,normalize(f+v))),81.);
    float metal=albedo.a;
    vec3 c=pow(albedo.rgb,vec3(2.2));
    c*=.24+.78*a+.32*b;
    c+=mix(vec3(.09),vec3(.41),metal)*spec+vec3(.6,.76,.96)*rim*(.23+.58*metal);
    c+=max(dot(n,normalize(vec3(.23,.86,-.6))),0.)*vec3(.07,.12,.18);
    outColor=vec4(pow(c,vec3(1./2.2)),1.);
  }`
  async function start(){
    const [info,raw]=await Promise.all([fetch(url+'json').then(r=>r.json()),fetch(url+'bin').then(r=>r.arrayBuffer())])
    if(closed)return
    if(raw.byteLength!==info.triangles*60)throw new Error('模型缓存不完整')
    gl=canvas.getContext('webgl2',{antialias:true,alpha:false,preserveDrawingBuffer:true})
    if(!gl)throw new Error('当前浏览器未启用 WebGL 2，请切换到细节图')
    function shader(type,src){
      const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s)
      if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(s))
      gl.attachShader(prog,s);gl.deleteShader(s)
    }
    prog=gl.createProgram();shader(gl.VERTEX_SHADER,vert);shader(gl.FRAGMENT_SHADER,frag)
    gl.linkProgram(prog);if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw new Error('着色器不可用')
    gl.useProgram(prog);buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer)
    gl.bufferData(gl.ARRAY_BUFFER,raw,gl.STATIC_DRAW)
    for(let i=0;i<3;i++)gl.enableVertexAttribArray(i)
    gl.vertexAttribPointer(0,3,gl.FLOAT,false,20,0)
    gl.vertexAttribPointer(1,3,gl.BYTE,true,20,12)
    gl.vertexAttribPointer(2,4,gl.UNSIGNED_BYTE,true,20,16)
    gl.enable(gl.DEPTH_TEST)
    const uni=k=>gl.getUniformLocation(prog,k)
    const rotate=uni('rotation'), shift=uni('shift')
    const identity=[1,0,0,0,1,0,0,0,1]
    gl.uniformMatrix3fv(rotate,false,identity)
    gl.uniform3f(shift,0,0,0)
    const tracked=!!(scrub&&info.tracks?.length)
    if(scrub&&!tracked)throw new Error('缺少拆解运动记录')
    const affine=(m,t)=>t.map((v,j)=>m[j]*t[0]+m[j+3]*t[1]+m[j+6]*t[2]+m[j+9])
    if(tracked)scrub.draw=draw
    let yaw,pitch,z,dx,dy,target,span,origin=0,count=info.triangles*3,drag
    for(let [i,p] of info.parts.entries()){
      parts.add(new Option(p.label,String(i)))
    }
    function fit(){
      const selected=Number(parts.value)
      let a=selected===-1?info.parts:[info.parts[selected]]
      const lo=[0,1,2].map(j=>Math.min(...a.map(p=>p.minimum[j])))
      const hi=[0,1,2].map(j=>Math.max(...a.map(p=>p.maximum[j])))
      target=hi.map((v,i)=>(v+lo[i])/2)
      span=Math.max(...hi.map((v,i)=>v-lo[i]),.001)
      origin=selected===-1?0:info.parts.slice(0,selected).reduce((n,p)=>n+3*p.triangles,0)
      count=a.reduce((n,p)=>n+p.triangles*3,0)
      const wide=(hi[0]-lo[0])>1.93*(hi[1]-lo[1])
      yaw=wide?.245:.635;pitch=wide?.8:.48;z=wide?1.52:.84;dx=dy=0
      if(tracked){
        if(selected===-1){yaw=pitch=0;z=1}
        else {yaw=.34;pitch=.53;z=.75}
      }
      note.textContent=(count/3).toLocaleString('zh-CN')+' 个三角面 · '+(tracked?'可拖动检查':'静态检查')+'，材质简化'
      draw()
    }
    function draw(){
      if(closed||frame)return
      frame=requestAnimationFrame(()=>{
        frame=null
        const scale=Math.min(2,devicePixelRatio||1)
        const w=Math.max(1,Math.floor(canvas.clientWidth*scale)),h=Math.max(1,Math.floor(canvas.clientHeight*scale))
        if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
        gl.viewport(0,0,w,h);gl.clearColor(.093,.125,.18,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT)
        const track=tracked?info.tracks[scrub.n-1]:null
        const selection=Number(parts.value)
        const full=track&&selection===-1
        const az=yaw+(full?track.u:0),el=pitch+(full?track.v:0)
        const cx=Math.cos(az),sx=Math.sin(az),cy=Math.cos(el),sy=Math.sin(el)
        gl.uniformMatrix3fv(uni('camera'),false,[cx,-sy*sx,cy*sx,sx,sy*cx,-cy*cx,0,cy,sy])
        const center=full?track.c:track?affine(track.m[selection],target):target
        const width=full?track.w*Math.max(1,.75*w/h):span*w/h
        gl.uniform3fv(uni('center'),center);gl.uniform2f(uni('offset'),dx,dy)
        gl.uniform3f(uni('scale'),2*z/width,2*z*w/h/width,full?-.52/width:-.86/span)
        if(!tracked)gl.drawArrays(gl.TRIANGLES,origin,count)
        else{
          let offset=0
          for(const [i,m] of track.m.entries()){
            const size=info.parts[i].triangles*3
            if(selection===-1||i===selection){
              gl.uniformMatrix3fv(rotate,false,m.slice(0,9))
              gl.uniform3fv(shift,m.slice(9))
              gl.drawArrays(gl.TRIANGLES,offset,size)
            }
            offset+=size
          }
        }
      })
    }
    parts.onchange=reset.onclick=fit
    const zoom=f=>{z=Math.max(.2,Math.min(14,z*f));draw()}
    canvas.onwheel=e=>{if(document.activeElement!==canvas)return;e.preventDefault();zoom(Math.exp(-Math.max(-320,Math.min(e.deltaY,320))*.00135))}
    canvas.onpointerdown=e=>{canvas.focus({preventScroll:true});canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY]}
    canvas.onpointerup=canvas.onpointercancel=()=>{drag=null}
    canvas.onpointermove=e=>{
      if(!drag)return
      const x=e.clientX-drag[0],y=e.clientY-drag[1]
      if(e.shiftKey||e.buttons===2){dx+=x*2/canvas.clientWidth;dy-=y*2/canvas.clientHeight}
      else{yaw-=x*.009;pitch=Math.max(-1.56,Math.min(1.56,pitch+y*.009))}
      drag=[e.clientX,e.clientY];draw()
    }
    canvas.oncontextmenu=e=>e.preventDefault()
    canvas.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','+','-','0','='].includes(e.key))return
      e.preventDefault()
      if(e.key==='0')fit()
      else if(['+','=','-'].includes(e.key))zoom(e.key==='-'?.8:1.25)
      else {yaw+=e.key==='ArrowLeft'?-.14:e.key==='ArrowRight'?.14:0;pitch+=e.key==='ArrowUp'?.14:e.key==='ArrowDown'?-.14:0;draw()}
    }
    observer=new ResizeObserver(draw);observer.observe(canvas);fit()
  }
  start().catch(e=>{note.textContent=e.message})
  return ()=>{closed=true;if(scrub)scrub.draw=null;observer?.disconnect();if(frame)cancelAnimationFrame(frame);if(gl){if(buffer)gl.deleteBuffer(buffer);if(prog)gl.deleteProgram(prog);gl.getExtension('WEBGL_lose_context')?.loseContext()}}
}
