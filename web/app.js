'use strict';
const $=s=>document.querySelector(s), app=$('#app'), dialog=$('#modal')
const stages={brief:'项目简报',research:'桌面调研',definition:'产品定义',reference:'参考图',model:'建模渲染',shots:'分镜',motion:'动画预演',delivery:'成片验收'}
const labels={name:'名称',mode:'项目入口',goal:'设计任务',audience:'目标用户',scenario:'使用场景',promise:'核心表达',width:'宽度 px',height:'高度 px',fps:'帧率',seconds:'时长 s',id:'编号',title:'标题',url:'来源',date:'访问日期',fact:'观察事实',interpretation:'设计推论',position:'定位',choice:'方案取舍',limits:'待验证项',checks:'验收条件',what:'需求',evidence:'证据编号',parts:'关联部件',test:'判断标准',seen:'可见特征',use:'借鉴范围',rights:'素材用途',notes:'制作说明',label:'部件名',spec:'规格假设',color:'基础色',view:'取景',action:'镜内动作',shows:'需求编号',camera:'相机名',frames:'总帧',key:'分镜帧',parameter:'参数名',amount:'动作幅度',review:'验收记录'}
const addRows={research:{id:'E',title:'',url:'',date:'',fact:'',interpretation:''},reference:{id:'V',title:'',url:'',seen:'',use:'',rights:''},parts:{id:'part',label:'',spec:'',color:'#CCCCCC'},checks:{id:'R',what:'',evidence:'',parts:'',test:''},shots:{id:'S',name:'',view:'',action:'',shows:'',camera:'',frames:24,key:12}}
const help={brief:'先说清谁在什么场景下使用，片子要让人看懂什么。',research:'分开记录可核查的事实和设计推论。引用或导入资料时保留来源。',definition:'选择方案，给每条需求匹配证据和可观察的验收条件。',reference:'点击出处查看原图。检索、用户素材和生图都要记录借鉴范围。',model:'稳定的部件编号连接定义、材质和 Blender 对象。',shots:'分镜帧从每镜第 1 帧开始计数。画面和镜头表共用一个时间轴。',motion:'先确认动态预演，再渲染完整帧序列。',delivery:'核查视觉表现和技术规格，再决定是否接受当前版本。'}
const tabNames={flow:'流程',assets:'素材',requests:'协作',history:'记录'}
const esc=v=>String(v??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]))
const flag=s=>`<span class="flag" data-color="${tone(s)}">${s}</span>`
const tone=s=>s==='已确认'?'ok':s==='待修改'||s==='需复核'?'warn':s==='待补充'?'off':''
const fmt=n=>Number(n).toFixed(2)+'s'
const btn=(id,name,cls='',attr='')=>`<button type="button" data-act="${id}" class="${cls}" ${attr}>${esc(name)}</button>`
const link=(url,name,cls='')=>url?`<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)}</a>`:''
const sectionView={n:96,draw:null,three:false}
let stopOrbit=null,collapsed=false,study=false
let S,stage='brief',tab='flow',mode='',shot=0,version='',draft=null,pending=false,timer,serial=0,hasConflict=false
function toast(msg){let n=$('#toast');n.textContent=msg;n.hidden=false;clearTimeout(timer);timer=setTimeout(()=>n.hidden=true,3700)}
async function req(url,opts){
  const r=await fetch(url,opts), val=await r.json()
  if(!r.ok){if(r.status===409)conflict();throw new Error(val.error||'未能完成操作')}
  return val
}
function conflict(){hasConflict=true;$('#conflict').hidden=false;$('#conflict').innerHTML='项目已更新。请先复制未保存的草稿，再重新载入。 '+btn('copyDraft','复制草稿','outline')+btn('reload','重新载入','outline')}
function resetConflict(){hasConflict=false;$('#conflict').hidden=true}
function adopt(s,init=false){
  if(!init&&!draft&&s.id===S?.id&&s.takes?.[0]?.film&&!S.takes?.[0]?.film&&mode==='preview')mode='film'
  S=s;resetConflict();draft=null
  if(init){sectionView.n=96;sectionView.three=false;collapsed=false;study=false;tab='flow';stage='brief';shot=0;mode='';version=''}
  if(!baseTake()?.study)study=false
  if(S.id)history.replaceState(null,'','?id='+encodeURIComponent(S.id))
  $('#sync').textContent='已同步'; $('#reel').hidden=!s.showcase; render()
}
async function load(id,init=true){let n=++serial;let next=await req('/api/state'+(id?'?id='+encodeURIComponent(id):''));if(serial===n)adopt(next,init)}
async function post(body){
  if(pending)throw new Error('正在保存')
  pending=true;serial++
  try{
    const s=await req('/api/change',{method:'POST',headers:{'Content-Type':'application/json','X-Studio':S.token},body:JSON.stringify({id:S.id,rev:S.rev,stage,...body})})
    if(['restore','edit','render'].includes(body.op)){mode='';version='';shot=0}
    if(['restore','edit','render'].includes(body.op))study=false
    adopt(s,['create','clone'].includes(body.op))
  }finally{pending=false}
}
const baseTake=()=>S.takes?.find(t=>t.id===version)||S.takes?.[0]
const chosen=()=>study&&baseTake()?.study||baseTake()
const openTasks=()=>S.log.map((e,i)=>({...e,i})).filter(e=>e.type==='request'&&!S.log.some(r=>r.reply===e.i))
const projectHint=()=>S.project.brief.mode
function orbitSurface(){return '<div class="interactive"><canvas tabindex="0" aria-label="旋转检查，方向键旋转，加减号缩放，0 复位"></canvas><div class="tools"><select aria-label="查看部件"><option value="-1">全部部件</option></select><button type="button">复位</button></div><small class="orbitInfo">载入模型中…</small></div>'}
function layersViewer(t,nav){
  const a=t.layers,three=sectionView.three&&a.orbit,n=sectionView.n
  const view=three?'<div class="layerOrbit">'+orbitSurface()+'</div>':`<div class="layersVideo"><video muted playsinline preload="auto" src="${a.clip}" poster="${a.poster}" aria-label="从整机装配状态展开至各层"></video></div>`
  const switchMode=a.orbit?btn('layer3d',three?'返回影片':'3D 拆解',three?'pinAction':'soft'):''
  return `<div class="panel viewer">${nav}
     ${view}
     <div class="layerControls">
       <div class="scrub">${three?'':btn('roll','▶ 播放','pinAction')}${switchMode}<input aria-label="拆解帧号" type="range" min="1" max="${a.frames}" step="1" value="${n}"><output>F${String(n).padStart(2,'0')}</output></div>
       <div class="layerJumps">${btn('scrub:1','装配','outline')}${btn('scrub:48','中段','outline')}${btn('scrub:96','展开','outline')}${link(a.poster,'4K 全图 ↗','linkBtn')}${link(a.closeup,'4K 特写 ↗','linkBtn')}</div>
     ${three?'<p class="hint">拖动旋转，点选后滚轮缩放。下拉选择单组，滑杆查看分层。返回影片可标注当前帧。</p>':''}
     </div></div><section class="panel layerInfo">
       <div class="spread"><h3>拆解工程 · ${a.parts.length} 组</h3>${link(a.source,'下载 .blend','linkBtn')}</div>
       <p>${esc(a.notes)}</p><details><summary>查看零件分组</summary>${a.parts.map(name=>'<p>'+esc(name)+'</p>').join('')}</details>
       <div class="files">${link(a.clip,'拆解动画','linkBtn')}${link(a.audit,'几何与取景核查','linkBtn')}</div>
     </section>
     ${t.current?'':'<div class="message">正在查看历史拆解画面。流程节点仍是当前数据。</div>'}`
}
function layerFiles(t){
  const a=t?.layers
  if(!a)return ''
  return `<section class="mechanism"><div class="spread"><h3>整机分层拆解</h3>${btn('viewLayers:'+t.id,'拖动检查','soft')}</div>
    <p class="muted">${esc(a.notes)}</p>
    <div class="grid">${[[a.poster,'4K 拆解图'],[a.closeup,'4K 零件特写']].map(([u,n])=>'<a href="'+u+'" target="_blank" rel="noopener"><img loading="lazy" src="'+u+'" alt="'+n+'">'+n+' ↗</a>').join('')}</div>
    <div class="files">${link(a.source,'分层工程','linkBtn')}${link(a.clip,'拆解动画','linkBtn')}${link(a.audit,'拆解检查','linkBtn')}</div></section>`
}
function layerSeek(n){
  const a=baseTake()?.layers, video=$('.layersVideo video')
  if(!a)return
  n=sectionView.n=Math.max(1,Math.min(n,a.frames))
  if(video){
    video.pause()
    video.currentTime=(n-.5)/a.fps
  }else sectionView.draw?.()
  $('.scrub input').value=n
  $('.scrub output').textContent='F'+String(n).padStart(2,'0')
}
function bindScrub(video){
  const a=baseTake().layers,control=$('.scrub input'),readout=$('.scrub output'),roll=$('[data-act="roll"]')
  control.oninput=()=>{video.dataset.touch='1';layerSeek(Number(control.value))}
  const show=()=>{
    const n=Math.max(1,Math.min(a.frames,Math.floor(video.currentTime*a.fps+.00001)+1))
    if(!video.isConnected)return
    sectionView.n=n
    control.value=n;readout.textContent='F'+String(n).padStart(2,'0')
  }
  const frameWanted=sectionView.n
  const initial=()=>{if(!video.dataset.touch&&video.isConnected)layerSeek(frameWanted)}
  if(video.readyState>=1)initial()
  else video.onloadedmetadata=initial
  video.onplay=()=>{roll.textContent='Ⅱ 暂停'}
  video.onpause=video.onended=()=>{roll.textContent='▶ 播放';show()}
  video.ontimeupdate=show
  video.onseeked=show
}
function preview(){
  const t=chosen(), b=S.project.brief
  if(!t)return `<div class="panel viewer"><div class="media"><div class="none"><h2>从${esc(b.mode.slice(1))}</h2><p>${b.mode.includes('已有')?'先在素材页导入现有资料':'编辑简报，再将设计意图交给 Codex'}</p></div></div></div>`
  const f=t.shots[shot]||t.shots[0], formats={film:'成片',preview:'预演',board:'分镜',clay:'白模',orbit:'3D 检查'}
  const avail=Object.keys(formats).filter(k=>t[k]||f?.[k])
  if(!(mode==='layers'&&t.layers)&&!avail.includes(mode))mode=avail[0]
  const vid=t[mode]
  const media=mode==='orbit'?orbitSurface():vid?`<video controls playsinline preload="metadata" src="${vid}" poster="${t.shots[0]?.board||''}"></video>`:f?.[mode]?`<a href="${f[mode]}" target="_blank"><img alt="${esc(f.name)}" src="${f[mode]}"></a>`:'<div class="none">正在生成画面</div>'
  if(mode==='layers'&&!t.layers?.orbit)sectionView.three=false
  const pinBtn=mode!=='orbit'&&!(mode==='layers'&&sectionView.three)&&(vid||mode==='layers'||f?.[mode])?btn('pin','标注画面','pinAction'):''
  const base=baseTake()
  const viewControls=base?.study||base?.layers?`<div class="seg">${btn('switch:main','产品全貌',!study&&mode!=='layers'?'active':'')}${base.study?btn('switch:study','结构演示',study?'active':''):''}${base.layers?btn('switch:layers','分层拆解',mode==='layers'?'active':''):''}</div>`:'<small>当前画面</small>'
  const nav='<div class="switcher">'+viewControls+(pinBtn||'<small>几何检查</small>')+'</div>'
  if(mode==='layers'&&t.layers)return layersViewer(t,nav)
  return `<div class="panel viewer">${nav}<div class="media">${media}</div><div class="spec"><div class="seg">${avail.map(k=>btn('media:'+k,formats[k],k===mode?'active':'')).join('')}</div>
      <small>${t.current?esc(t.seconds||b.seconds)+' s · '+esc(t.fps||b.fps)+' fps':'历史预览'} · v${t.version}</small></div>
    ${mode==='orbit'?'<p class="hint">拖动旋转，点选模型后滚轮缩放，按住 Shift 拖动平移。视图取自 Blender 工程，使用简化材质。</p>':''}<div class="shotlist">${t.shots.map((s,i)=>s.board||s.clay?`<button class="shot ${i===shot?'active':''}" data-act="shot:${i}"><img src="${mode==='clay'?s.clay:s.board||s.clay}" alt="${esc(s.name)}"><span>${esc(s.id)} · ${esc(s.name)}</span></button>`:'').join('')}</div></div>
    ${!t.current?'<div class="message">正在查看历史画面。流程节点仍是当前数据。 '+(S.takes.some(v=>v.current)?btn("latest","返回当前画面","outline"):"")+'</div>':''}`
}
function display(v,k){
  if(k==='url'&&/^https?:\/\//i.test(v))return link(v,'打开来源 ↗')
  if(k==='color'&&/^#[0-9a-f]{6}$/i.test(v))return `<i class="swatch" style="background:${v}"></i>${esc(v)}`
  return esc(v)||'<span class="muted">待补充</span>'
}
function field(k,v,path){
  let value=display(v,k),name=labels[k]||k
  if(draft){
    const props=`aria-label="${esc(name)}" data-path="${path}"`
    if(k==='mode')value=`<select ${props}>${['从想法开始','从已有资料开始'].map(x=>`<option ${v===x?'selected':''}>${x}</option>`).join('')}</select>`
    else if(typeof v==='number'||k==='color'||['id','camera','date','url','label','evidence','shows','parts'].includes(k))
      value=`<input type="${typeof v==='number'?'number':k==='color'?'color':'text'}" step="any" ${props} value="${esc(v)}">`
    else value=`<textarea rows="${Math.min(6,Math.max(2,Math.ceil(String(v).length/18)))}" ${props}>${esc(v)}</textarea>`
  }
  return `<div class="pair"><span>${esc(name)}</span>${draft?value:'<p>'+value+'</p>'}</div>`
}
function fields(row,prefix=''){
  return '<div class="fields '+(draft?'editor':'')+'">'+Object.entries(row).map(([k,v])=>Array.isArray(v)?rows(v,k,k+'.'):field(k,v,prefix+k)).join('')+'</div>'
}
function rows(items,key,prefix=''){
  let cursor=0
  let html=items.map((v,i)=>{
    const pic=key==='shots'?S.takes.find(t=>t.current)?.shots[i]?.board:''
    let title=(v.id||'')+'  '+(v.title||v.name||v.label||v.what||'')
    let time=key==='shots'?fmt(cursor/S.project.brief.fps)+' – '+fmt((cursor+=v.frames)/S.project.brief.fps):''
    let copy={...v}
    if(!draft){for(let k of ['title','name','label','what','id'])delete copy[k]}
    return `<div class="item"><div class="spread"><h3>${esc(title)}</h3>${draft?btn('del:'+key+':'+i,'移除','danger'):''}</div>${time?'<p class="muted">'+time+'</p>':''}
       ${pic?'<a href="'+pic+'" target="_blank"><img src="'+pic+'" alt="分镜图"></a>':''}${fields(copy,prefix+i+'.')}</div>`
  }).join('')
  return `<div class="list">${html||'<div class="empty">还没有条目</div>'}${draft?btn('add:'+key,'＋ 添加条目','outline block'):''}</div>`
}
function flow(){
  const v=draft||S.project[stage],preset=S.project.preset,current=S.takes.find(t=>t.current)
  let ndx=Object.keys(stages).indexOf(stage)
  const steps=Object.keys(stages).map((s,i)=>`<button data-act="stage:${s}" aria-label="${stages[s]} ${S.status[s]}" class="${s===stage?'active':''}"><span class="idx">0${i+1}<i class="dot ${tone(S.status[s])}"></i></span>${stages[s]}</button>`).join('')
  const editor=Array.isArray(v)?rows(v,stage):fields(v)
  let spec=''
  if(preset==='recipe'&&['model','motion','shots'].includes(stage))spec='参数模型会按部件色号、镜头帧数和动作幅度重新生成。几何、布光和运镜由 Codex 更新参数文件。'
  else if(draft&&S.project.scene)spec='已登记 Blender 工程。颜色、几何和动作有改动时，请交给 Codex 在副本中同步。'
  else if(stage==='motion'&&!S.project.scene)spec='请先让 Codex 建模或核对已有 Blender 工程。'
  const action=draft?btn('cancel','取消','outline')+btn('save','保存修改','primary'):btn('edit','编辑节点','primary')+btn('approve','确认节点','outline',S.status[stage]==='已确认'?'disabled':'')+btn('request','交给 Codex','soft')
  return `<div class="steps">${steps}</div><div class="panel ${draft?'edited':''}"><div class="spread"><h2>${stages[stage]}</h2>${flag(S.status[stage])}</div><p class="muted" style="margin-top:6px">${help[stage]}</p>
    ${spec?'<div class="note">'+spec+'</div>':''}
    ${!draft?'<div class="actions">'+action+'</div>':''}${editor}
    ${draft?'<label>本次修改说明<input id="reason" placeholder="可选，留在记录中"></label><div class="actions">'+action+'</div>':''}
    ${!draft&&stage==='brief'?btn('clone','用这套参数新建项目','outline block'):''}${!draft&&stage==='reference'?referenceGallery(current):''}${!draft&&stage==='model'?details(current):''}${!draft&&['model','motion','delivery'].includes(stage)?layerFiles(current)+mechanism(current):''}${!draft&&ndx>=4?outputs(current):''}
    ${!draft&&ndx<7?btn('stage:'+Object.keys(stages)[ndx+1],'下一步 · '+Object.values(stages)[ndx+1]+' →','block soft'):''}</div>`
}
function outputs(t){
  const links=t?link(t.source,'Blender 工程','linkBtn')+link(t.storyboard,'图文分镜表','linkBtn')+link(t.orbit?t.orbit+'json':'','模型检查','linkBtn')+link(t.preview,'动态预演','linkBtn')+link(t.film,'查看成片','linkBtn')+link(t.check,'技术检查','linkBtn'):''
  let actions=btn('build:clay','出白模','outline')+btn('build:views','出三视图','outline')+btn('build:board','出分镜','outline')+btn('build:preview','生成预演','outline')+btn('build:film','渲染成片','soft')
  return `<div class="files">${links}</div>${S.errors.length?'<div class="message">'+S.errors.map(esc).join(' · ')+'</div>':''}
   ${S.job.active?'<p class="note" id="job">渲染中</p>':S.errors.length?'':('<div class="actions">'+actions+'</div>')}<div class="note">仅对本地工程执行。图像和动画由 Blender 制作，视频由 FFmpeg 编码。相同参数复用已生成的文件。</div>`
}

function mechanism(t){
  if(!t?.study)return ''
  const m=t.study
  return `<section class="mechanism"><div class="spread"><h3>${esc(m.name.split('·').pop().trim())}</h3>${btn('viewStudy','查看结构演示','soft')}</div>
    ${m.hero?'<a href="'+m.hero+'" target="_blank"><img alt="机构特写" src="'+m.hero+'"></a>':''}
    <p>${esc(m.purpose)}</p><p class="muted">${esc(m.limit)}</p>
    <div class="files">${link(m.source,'机构工程','linkBtn')}${link(m.hero,'高清图','linkBtn')}${link(m.film,'演示片','linkBtn')}${link(m.orbit?m.orbit+'json':'','联动检查','linkBtn')}</div></section>`
}
function referenceGallery(t,withInputs=true){
  const images=(withInputs?S.assets:[]).filter(a=>a.stage==='reference'&&/\.(jpg|jpeg|png|webp)$/i.test(a.name))
  const names=['正视图','侧视图','俯视图']
  return (images.length?'<h3>本地参考</h3><div class="grid">'+images.map(a=>'<a href="'+a.url+'" target="_blank"><img src="'+a.url+'" alt="参考图">'+esc(a.name)+'</a>').join('')+'</div>':'')+
    (t?.orthos?.every(Boolean)?'<h3>模型正投影</h3><p class="muted">由这一版 Blender 工程输出，供后续改型对照。</p><div class="grid">'+t.orthos.map((u,i)=>'<a href="'+u+'" target="_blank"><img alt="'+names[i]+'" src="'+u+'">'+names[i]+'</a>').join('')+'</div>':'')
}
function details(t){
  if(!t?.detail?.some(Boolean))return ''
  const names=t.detailNames||t.detail.map((_,i)=>'细节 '+(i+1))
  return '<h3>细节图 · 2304 × 1296</h3><div class="grid">'+t.detail.map((f,i)=>f?'<a href="'+f+'" target="_blank"><img src="'+f+'" alt="'+esc(names[i])+'">'+esc(names[i])+' ↗</a>':'').join('')+'</div>'
}
function library(){
  const t=baseTake()
  return `<div class="panel"><div class="spread"><h2>项目素材</h2>${btn('upload','＋ 导入','primary')}</div>
    <p class="muted" style="margin-top:8px">支持图片、视频、文档、Blender、STEP 和常用三维文件，单份不超过 128 MB。文件只保存在本机。</p>
    <input id="upload" type="file" multiple hidden>
    <div class="list">${S.assets.map(a=>`<div class="item">${/\.(jpg|jpeg|png|webp)$/i.test(a.name)?'<img alt="素材" src="'+a.url+'">':''}${link(a.url,a.name)} <small>${stages[a.stage]}</small></div>`).join('')}</div>
    <h3>参考图出处</h3>${S.project.reference.map(x=>'<p>'+(/^https?:\/\//i.test(x.url)?link(x.url,x.title+' ↗'):esc(x.title+' · '+x.url))+'</p>').join('')||'<p class="muted">还没有来源</p>'}
    ${t?`<br>${details(t)}${layerFiles(t)}${mechanism(t)}${referenceGallery(t,false)}<h3>${t.current?'当前':'历史'}画面 · v${t.version} </h3>
    <div class="grid">${t.shots.map(v=>['clay','board'].map(k=>v[k]?`<a href="${v[k]}" target="_blank"><img alt="${esc(v.name)}" src="${v[k]}">${esc(v.id)} · ${k==='clay'?'白模':'渲染'}</a>`:'').join('')).join('')}</div>${outputs(t)}`:''}</div>`
}
const pinMedia={assembly:'拆解',film:'成片',preview:'预演',board:'分镜',clay:'白模'}
function pinLabel(p){
  return (p.study?'结构':'整机')+' · '+pinMedia[p.medium]+' · '+p.shot+' · F'+String(p.frame).padStart(3,'0')+'　'+p.take
}
function frameNote(saved=null){
  const base=saved?S.takes.find(t=>t.id===saved.take):baseTake()
  const section=saved?saved.study:study, t=section?base?.study:base
  if(!t)throw Error('未找到对应的画面版本')
  const medium=saved?saved.medium:(mode==='layers'?'assembly':mode)
  const layered=medium==='assembly'
  const moving=layered||medium==='film'||medium==='preview'
  const live=$('.viewer video')
  if(live)live.pause()
  const total=layered?t.layers?.frames:t.shots.reduce((a,b)=>a+b.frames,0)
  const fps=layered?t.layers?.fps:t.fps
  const active=t.shots[shot]||t.shots[0]
  const frame=saved?saved.frame:moving?Math.min(total,1+Math.floor((live?.currentTime||0)*fps+.00001)):Math.round(active.start*t.fps)+active.key
  let shown=t.shots.find(q=>frame>Math.round(q.start*t.fps)&&frame<=Math.round(q.start*t.fps)+q.frames)
  const src=layered?t.layers?.clip:t[medium]
  if(layered)shown={id:'D01'}
  if(!shown||!(moving?src:shown[medium]))throw Error('找不到该帧的文件')
  const pin=saved||{take:base.id,medium,study:section,shot:shown.id,frame}
  const view=moving?'<video muted playsinline preload="auto" src="'+esc(src)+'"></video>':'<img src="'+esc(shown[medium])+'" alt="'+esc(shown.name)+'">'
  const summary='<div class="pinTitle">'+esc(pinLabel(pin))+'</div>'
  const image='<div class="pinSurface" '+(saved?'':'role="button" tabindex="0" aria-label="点击画面或用方向键定位修改位置"')+'>'+view+'<i hidden></i></div><div class="pinCoords" aria-live="polite"></div>'
  if(saved){
    dialog.innerHTML='<div class="spread"><h2>原始标注</h2>'+btn('close','关闭','outline')+'</div>'+summary+image
    dialog.showModal()
  }else{
    const target=['motion','model','shots','delivery'].includes(stage)?stage:'shots'
    const options=Object.keys(stages).map(s=>'<option value="'+s+'" '+(s===target?'selected':'')+'>'+stages[s]+'</option>').join('')
    modal('标注画面',summary+image+'<label>需要修改的阶段<select name="stage">'+options+'</select></label><label>修改意见<textarea name="message" required maxlength="7600" rows="3" placeholder="调整哪里，保留什么？"></textarea></label><div class="muted">保存后，在项目对话里发“处理工作台修改单”。</div>','保存修改单',async fd=>{
      if(pin.x==null)throw Error('请先在画面上点选修改位置')
      await post({op:'request',...Object.fromEntries(fd),pin})
      tab='requests';right();toast('已保存到协作页，可回看原始标注')
    })
  }
  dialog.classList.add('pinWindow')
  const area=dialog.querySelector('.pinSurface'),pointer=area.querySelector('i'),coords=dialog.querySelector('.pinCoords')
  const target=area.querySelector('video')
  if(target){
    const seek=()=>{target.currentTime=(frame-.5)/fps}
    if(target.readyState>=1)seek()
    else target.onloadedmetadata=seek
  }
  const clamp=x=>Math.max(0,Math.min(100,Math.round(x*100)/100))
  function highlight(x,y){
    pointer.hidden=false;pointer.style.left=x+'%';pointer.style.top=y+'%'
    coords.textContent='距左 '+x+'%　距上 '+y+'%'+(medium==='preview'?'　·　预演按间隔采样':'')
  }
  if(saved)highlight(pin.x,pin.y)
  else{
    coords.textContent='点选需要修改的位置，或用方向键定位'
    function mark(x,y){pin.x=clamp(x);pin.y=clamp(y);highlight(pin.x,pin.y)}
    area.onclick=e=>{
      const rect=area.getBoundingClientRect()
      mark(100*(e.clientX-rect.left)/rect.width,100*(e.clientY-rect.top)/rect.height)
    }
    area.onkeydown=e=>{
      const d={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0],Enter:[0,0],' ':[0,0]}[e.key]
      if(d){e.preventDefault();mark((pin.x??50)+d[0],(pin.y??50)+d[1])}
    }
  }
}
function tasks(){
  const list=S.log.map((e,i)=>({...e,i})).filter(e=>e.type==='request').reverse()
  return `<div class="panel"><div class="spread"><h2>修改单</h2>${btn('request','＋ 新建修改单','primary')}</div>
    <p class="note">保存后，在 Codex 对话里发“处理工作台修改单”。Codex 会读取项目记录，完成修改后在这里回复。工作台不会自行发送对话。</p>
    <div class="list">${list.map(t=>{
      const reply=S.log.find(e=>e.reply===t.i)
      return `<div class="item"><div class="spread"><h3>${stages[t.stage]} · #${t.i+1}</h3>${flag(reply?'已处理':'待修改')}</div><p>${esc(t.message)}</p>${t.pin?btn('showPin:'+t.i,'查看标注 · '+pinLabel(t.pin),'pinAction pinLink'):''}${reply?'<div class="note">Codex · '+esc(reply.message)+'</div>':btn('copy:'+t.i,'复制给 Codex','outline')}</div>`
    }).join('')||'<div class="empty">所有阶段都可以留下具体的修改意见。</div>'}</div></div>`
}
function changes(e){
  if(!e.delta?.length)return ''
  const rows=[]
  for(const d of e.delta){
    const title=stages[d.stage]||d.stage
    if(!Array.isArray(d.after)||!Array.isArray(d.before)){rows.push({title:title+' · '+(labels[d.key]||d.key),a:d.before,b:d.after});continue}
    const left=d.before,right=d.after,n=Math.max(left.length,right.length)
    for(let k=0;k<n;k++){
      const x=left[k],y=right[k]
      if(JSON.stringify(x)===JSON.stringify(y))continue
      const id=y?.id||x?.id||String(k+1)
      if(!x||!y){rows.push({title:title+' · '+id+(x?' 移除':' 新增'),a:x,b:y});continue}
      for(let field in y)if(x[field]!==y[field])rows.push({title:title+' · '+id+' · '+(labels[field]||field),a:x[field],b:y[field]})
    }
  }
  const value=x=>x&&typeof x==='object'?Object.entries(x).map(([k,v])=>(labels[k]||k)+'  '+v).join('\n'):String(x||x===0?x:'（空）')
  return rows.length?'<details class="diff"><summary>查看 '+rows.length+' 处变化</summary>'+rows.map(d=>'<div><h3>'+esc(d.title)+'</h3><small>修改前</small><pre>'+esc(value(d.a))+'</pre><small>修改后</small><pre>'+esc(value(d.b))+'</pre></div>').join('')+'</details>':''
}
function journal(){
  return `<div class="panel"><h2>修改记录</h2><p class="muted">恢复操作会新增一条记录。原始素材和修改单始终保留。</p><div class="list">${S.log.map((e,i)=>{
    let v=S.takes.find(t=>t.id===e.take),time=e.time?new Date(e.time).toLocaleString('zh-CN',{hour12:false}):'早期记录'
    return `<div class="item"><div class="spread"><h3>#${i+1} · ${stages[e.stage]} · ${esc(e.by)}</h3><small>${esc(time)}</small></div>
      <p>${esc(e.message)}</p>${changes(e)}<div class="actions">${v?.preview?btn('take:'+v.id,'查看这版画面','soft'):''}${e.restore&&S.log.slice(i+1).some(j=>j.restore)?btn('restore:'+i,'恢复此版','outline'):''}</div></div>`
  }).reverse().join('')}</div></div>`
}
function right(){
  let n=openTasks().length
  $('.right').innerHTML='<div class="tabs">'+Object.keys(tabNames).map(k=>btn('tab:'+k,tabNames[k],tab===k?'active':'').replace('</button>',k==='requests'&&n?'<em>'+n+'</em></button>':'</button>')).join('')+'</div>'+
      (S.job.error?'<div class="message">'+esc(S.job.error)+'</div>':'')+
      ({flow,assets:library,requests:tasks,history:journal}[tab])()
}
function left(){
  stopOrbit?.();stopOrbit=null
  $('.left').innerHTML=preview()+`<p class="objective">${esc(study?chosen().purpose:S.project.brief.promise||S.project.brief.goal)}</p>${study?'<p class="muted studyhint">独立演示 · 以下节点记录整机项目。<br>'+esc(chosen().limit)+'</p>':''}`
  if($('.layerOrbit')&&!collapsed){
    const input=$('.scrub input')
    input.oninput=()=>layerSeek(Number(input.value))
    stopOrbit=orbitViewer($('.interactive'),chosen().layers.orbit,sectionView)
    return
  }
  if($('.interactive')&&!collapsed)stopOrbit=orbitViewer($('.interactive'),chosen().orbit)
  const video=$('.viewer video')
  if(video&&mode==='layers')return bindScrub(video)
  if(video)video.ontimeupdate=()=>{
    const items=chosen().shots;let idx=0
    items.forEach((s,i)=>{if(video.currentTime>=s.start)idx=i})
    shot=idx;document.querySelectorAll('.shot').forEach((b,i)=>b.classList.toggle('active',i===shot))
  }
}
function render(){
  if(!S.id){
    app.innerHTML='<section class="welcome panel"><div class="eyebrow">形场　/　产品工作台</div><h1>开始第一个产品项目</h1><p>从一句想法开始，或带上已有的设计资料。每一步都能编辑、提交修改单和查看记录。</p><div class="welcomeChoices">'+btn('begin:idea','从想法开始','primary')+btn('begin:files','从已有资料开始','outline')+'</div><p class="muted">项目保存在本机。需要 AI 协作时，在 Codex 对话里说「处理工作台修改单」。</p></section>'
    return
  }
  app.innerHTML=`<div class="bar"><div class="proj"><div class="eyebrow">${esc(projectHint())}</div><select id="project" aria-label="切换项目">${S.projects.map(p=>`<option value="${esc(p.id)}" ${p.id===S.id?'selected':''}>${esc(p.name)}</option>`).join('')}</select></div>
    ${S.takes.length?btn('compact',collapsed?'展开预览':'收起预览','outline'):''}<span class="pill">${S.job.active?'渲染中':(Object.values(S.status).every(s=>s==='待确认')?'待你验收':Object.values(S.status).filter(s=>s==='已确认').length+' / 8 已确认')}</span></div>
    <div class="layout"><section class="left"></section><section class="right"></section></div>`
  app.classList.toggle('compact',collapsed);left();right()
}
function modal(title,body,accept,fn){
  dialog.innerHTML=`<form><h2>${esc(title)}</h2>${body}<div class="message" id="error" hidden></div><div class="actions">${btn('close','取消','outline')}<button class="primary" type="submit">${esc(accept)}</button></div></form>`
  dialog.showModal()
  dialog.querySelector('form').onsubmit=async e=>{
    e.preventDefault()
    const go=dialog.querySelector('button[type=submit]');go.disabled=true
    try{await fn(new FormData(e.currentTarget));dialog.close()}
    catch(e){$('#error').hidden=false;$('#error').textContent=e.message}
    finally{go.disabled=false}
  }
}
function create(){
  if(draft)return toast('先保存或取消当前编辑')
  modal('新建项目',`<label>项目名称<input name="name" required maxlength="100" autocomplete="off" placeholder="例如，桌面音箱"></label><label>入口<select name="mode"><option>从想法开始</option><option>从已有资料开始</option></select></label><label>希望解决什么问题<textarea name="goal" rows="3" placeholder="一句话就够，也可以稍后补充。"></textarea></label>`,'创建项目',async fd=>{
    await post({op:'create',...Object.fromEntries(fd)})
    if(S.project.brief.mode.includes('已有')){tab='assets';right()}
    toast('项目已创建')
  })
}
async function copyText(v){
  try{await navigator.clipboard.writeText(v);toast('已复制，可粘贴到当前对话')}
  catch{modal('复制以下内容','<textarea rows="6" readonly>'+esc(v)+'</textarea>','关闭',async()=>{})}
}
function draftList(key){return Array.isArray(draft)?draft:draft[key]}
function editArray(key,i){
  const list=draftList(key)
  if(i!==undefined)list.splice(i,1)
  else{
    let r={...addRows[key]},n=list.length+1
    while(list.some(v=>v.id===r.id+n))n++
    r.id+=n;list.push(r)
  }
  const reason=$('#reason').value;right();$('#reason').value=reason
}
async function click(action){
  let [op,arg,i]=action.split(':')
  if(op==='begin'){create();dialog.querySelector('[name=mode]').value=arg==='files'?'从已有资料开始':'从想法开始';return}
  if(op==='close'){dialog.close();return}
  if(op==='cut'){dialog.querySelector('video')?.pause();reel(arg==='full');return}
  if(op==='chapter'){
    const film=dialog.querySelector('video')
    film.currentTime=Number(arg);await film.play();return
  }
  if(op==='reload'){await load(S.id,false);return}
  if(op==='copyDraft'){await copyText(JSON.stringify(draft||{},null,2));return}
  if(draft&&['tab','stage','request','approve','take','pin','viewLayers'].includes(op))return toast('先保存或取消当前编辑')
  if(op==='pin'){frameNote();return}
  if(op==='showPin'){frameNote(S.log[arg].pin);return}
  if(op==='compact'){const reason=$('#reason')?.value;collapsed=!collapsed;render();if(reason)$('#reason').value=reason;return}
  if(op==='layer3d'){
    const film=$('.layersVideo video')
    if(film&&film.readyState>=1){
      film.pause()
      const a=baseTake().layers
      sectionView.n=Math.min(a.frames,Math.floor(film.currentTime*a.fps+.00001)+1)
    }
    sectionView.three=!sectionView.three;left();return
  }
  if(op==='roll'){
    const movie=$('.layersVideo video')
    if(movie){
      movie.dataset.touch='1'
      if(!movie.paused){movie.pause();return}
      if(movie.ended||movie.duration-movie.currentTime<.045)movie.currentTime=0
      await movie.play()
    }
    return
  }
  if(op==='scrub'){
    const movie=$('.layersVideo video')
    if(movie)movie.dataset.touch='1'
    layerSeek(Number(arg));return
  }
  if(['switch','viewStudy','viewLayers','latest'].includes(op)){
    study=op==='viewStudy'||arg==='study'
    if(op==='latest')version=''
    if(op==='viewStudy')version=tab==='assets'?version:''
    if(op==='viewLayers')version=arg
    sectionView.n=96;sectionView.three=false
    shot=0;mode=op==='viewLayers'||arg==='layers'?'layers':'';collapsed=false;app.classList.remove('compact');left()
    const control=$('[data-act="compact"]');if(control)control.textContent='收起预览'
    if(op!=='switch')scrollTo(0,0)
    return
  }
  if(op==='clone'&&!draft){
    modal('沿用当前参数','<label>新项目名称<input name="name" maxlength="100" required autocomplete="off" value="'+esc(S.project.brief.name.slice(0,84))+' · 副本"></label><p class="muted">保留节点内容和已登记的模型副本。素材、修改记录、确认和已渲染画面留在原项目。请重新核对引用的本地资料。</p>','创建副本',async fd=>{await post({op:'clone',name:fd.get('name')});toast('已创建独立项目')})
    return
  }
  if(op==='stage'){stage=arg;right();if($('.tabs')?.getBoundingClientRect().top<0)$('.tabs').scrollIntoView({block:'start'})}
  else if(op==='tab'){tab=arg;right()}
  else if(op==='media'){mode=arg;left()}
  else if(op==='shot'){
    shot=Number(arg);const vid=$('video')
    if(vid){vid.pause();vid.currentTime=chosen().shots[shot].start+.02}
    else {if(mode==='orbit')mode='board';left()}
  }
  else if(op==='edit'){draft=structuredClone(S.project[stage]);right()}
  else if(op==='cancel'){draft=null;right()}
  else if(op==='add'||op==='del')editArray(arg,i)
  else if(op==='save'){await post({op:'edit',message:$('#reason').value,data:draft});toast('已保存，受影响的节点需要复核')}
  else if(op==='approve')modal('确认'+stages[stage],'<p class="note">仅确认本节点。后续若修改上游内容，会提示重新核对。</p>','确认',async()=>{await post({op:'approve'});toast('已记录本次确认')})
  else if(op==='request')modal('交给 Codex',`<label>需要修改的阶段<select name="stage">${Object.keys(stages).map(s=>'<option value="'+s+'" '+(s===stage?'selected':'')+'>'+stages[s]+'</option>').join('')}</select></label><label>修改意见<textarea name="message" required rows="4" placeholder="写明要改什么、保留什么，例如 S02 再停留半秒，保持总时长不变。"></textarea></label><p class="muted">保存到项目。回到对话发送“处理工作台修改单”即可继续。</p>`,'保存修改单',async fd=>{
      await post({op:'request',...Object.fromEntries(fd)});tab='requests';right();toast('已保存到协作页')
  })
  else if(op==='copy')await copyText('请读取本地工作台项目 '+S.id+' 的修改单 #'+(+arg+1)+'，执行并记录结果。意见为“'+S.log[arg].message+'”'+(S.log[arg].pin?' 画面位置见修改单的标注。':''))
  else if(op==='restore')modal('恢复项目数据','<p class="note">恢复到记录 #'+(+arg+1)+' 对应的项目参数，保留素材和全部历史。</p>','恢复',async()=>{await post({op:'restore',index:+arg});toast('已恢复')})
  else if(op==='take'){study=false;version=arg;mode='preview';shot=0;collapsed=false;render();scrollTo(0,0)}
  else if(op==='upload')$('#upload').click()
  else if(op==='build')modal('交给 Blender',`<p class="note">按当前已保存参数运行，已有相同版本会直接复用。仅修改文字不会改变几何和运镜，需要时请提交修改单。</p>`,'开始',async()=>{await post({op:'render',until:arg});toast('任务已提交')})
}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-act]')
  if(b)click(b.dataset.act).catch(e=>toast(e.message))
})
$('#new').onclick=create
function reel(full){
  if(!S?.showcase)return
  if($('.viewer video'))$('.viewer video').pause()
  dialog.classList.add('cinema')
  const cut=S.reels[full?'full':'short']
  if(!cut)return
  const links=cut.chapters.map(c=>btn('chapter:'+Number(c.start),fmt(c.start)+' · '+c.name,'outline')).join('')
  const more=S.extended?btn('cut:'+(full?'short':'full'),full?'切换到短版':'切换到完整版','soft'):''
  dialog.innerHTML='<div class="spread"><h2>项目合集 · '+fmt(cut.seconds)+'</h2>'+btn('close','关闭','outline')+'</div><video controls autoplay playsinline src="'+(full?'/full.mp4':'/showcase.mp4')+'"></video><div class="cinemaNav">'+links+more+'</div><p class="muted">'+(full?'含各项目已生成的结构演示和分层拆解。':'各项目成片和已有的结构演示。')+'</p>'
  if(!dialog.open)dialog.showModal()
}
$('#reel').onclick=()=>reel(S?.extended)
dialog.addEventListener('close',()=>{dialog.querySelector('video')?.pause();dialog.classList.remove('cinema','pinWindow');dialog.replaceChildren()})
app.addEventListener('input',e=>{
  const path=e.target.dataset.path
  if(!path||!draft)return
  const keys=path.split('.'),last=keys.pop()
  let node=draft;for(const k of keys)node=node[k]
  node[last]=e.target.type==='number'?Number(e.target.value):e.target.value
})
app.addEventListener('change',async e=>{
  try{
    if(e.target.id==='project'){
      if(draft){e.target.value=S.id;return toast('先保存或取消当前编辑')}
      await load(e.target.value)
    }
    if(e.target.id==='upload'){
      const files=[...e.target.files];pending=true;serial++
      for(let file of files){
        const q=new URLSearchParams({id:S.id,stage,rev:S.rev,name:file.name})
        const v=await req('/api/import?'+q,{method:'POST',headers:{'X-Studio':S.token},body:file})
        adopt(v,false)
      }
      toast('已导入 '+files.length+' 个文件')
    }
  }catch(e){toast(e.message)}
  finally{pending=false}
})
window.onbeforeunload=e=>{if(draft){e.preventDefault();e.returnValue=''}}
async function poll(){
  if(!S||pending||hasConflict||dialog.open||document.hidden)return
  const id=S.id,n=serial
  try{
    const data=await req('/api/state'+(id?'?id='+encodeURIComponent(id):''))
    if(n!==serial||id!==S.id||pending||dialog.open)return
    $('#sync').textContent='已同步'
    if(!S.id){if(data.id||data.token!==S.token)adopt(data,true);return}
    S.reels=data.reels
    S.extended=data.extended
    if(!draft&&JSON.stringify(S.projects)!==JSON.stringify(data.projects)){adopt(data);return}
    if(data.showcase!==S.showcase){S.showcase=data.showcase;$('#reel').hidden=!data.showcase}
    if(data.rev!==S.rev||data.token!==S.token){
      if(draft)return conflict()
      adopt(data);toast('已同步项目更新');return
    }
    if(data.job.active){
      if(!S.job.active&&!draft){adopt(data);return}
      const status=data.job.label+(data.job.frames?' · '+data.job.frames+' 帧':'')
      $('#sync').textContent=status
      if($('#job'))$('#job').textContent=status
    }else if(S.job.active&&!draft)adopt(data)
    else if(!draft&&JSON.stringify(data.takes)!==JSON.stringify(S.takes)){if(mode==='orbit'){S=data;right()}else adopt(data)}
  }catch{$('#sync').textContent='连接中断'}
}
load(new URLSearchParams(location.search).get('id')).catch(()=>load()).catch(e=>{app.textContent=e.message;$('#sync').textContent='未连接'})
setInterval(poll,3500)
