'use strict';
const $ = q => document.querySelector(q);
const main = $('main');
const token = $('meta[name=session]').content;
const esc = v => String(v ?? '').replace(/[&<>"']/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
const human = v => esc(v).replaceAll('_',' ');
const pretty = obj => '<pre>'+esc(JSON.stringify(obj,null,2))+'</pre>';
const paths = {
 Plus:'M5 12H19M12 5V19',Send:'M12 20V4M5 11L12 4L19 11',Stop:'M6 6H18V18H6Z',
 Workflows:'M3 3H9V9H3ZM15 15H21V21H15ZM6 9V18H15M9 6H18V15',
 Chat:'M3 4H21V17H10L4 21V17H3Z M8 9H16M8 13H13',
 Agent:'M4 7H20V20H4Z M12 7V3M9 12V14M15 12V14M2 11V16M22 11V16',
 Home:'M3 10 12 3 21 10V21H15V14H9V21H3Z',
 Monitor:'M1 12H6L10 3 14 21 18 12H23',
 Files:'M2 6Q2 4 4 4H9L12 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z M2 11H22',
 Graph:'M9 5a3 3 0 1 0 6 0a3 3 0 1 0-6 0M2 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0M16 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0M6 15 11 8M13 8 18 15M8 18H16',
 Learning:'M3 3V21H22M8 16V11M13 16V5M18 16V8',
 History:'M3 11A9 9 0 1 1 5 18M3 5V11H9M12 7V12L16 14',
 Data:'M3 6C3 1 21 1 21 6S3 11 3 6V18C3 23 21 23 21 18V6M3 12C3 17 21 17 21 12',
 Code:'M7 7 2 12 7 17M17 7 22 12 17 17M14 3 10 21',
 Search:'M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M15 15 22 22',
 Work:'M3 7H21V20H3ZM9 7V4H15V7M3 12Q12 16 21 12M12 13V16',
 Attach:'M18 11 9 20A5 5 0 1 1 2 13L13 2A4 4 0 1 1 19 8L9 18A2 2 0 1 1 6 15L15 6',
 Settings:'M3 7H8M12 7H21M3 17H14M18 17H21M8 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0M14 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
 Arrow:'M5 12H19M13 6 19 12 13 18', Up:'M5 19 19 5M6 5H19V18',
 Help:'M22 12a10 10 0 1 0-20 0a10 10 0 1 0 20 0M9 9Q10 5 14 7Q17 10 12 12V14M12 17V17.2',
 Lab:'M9 3H15M10 3V10L4 19Q3 21 6 21H18Q21 21 20 19L14 10V3M7 15H17'
};
const icon = n => '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[n]+'"/></svg>';
const names = {Home:'Home',Chat:'Chat',Agent:'Agent workspace',Workflows:'Workflows',Monitor:'Run monitor',Files:'Workspace files',Graph:'Knowledge graph',Learning:'Learning insights',History:'Run history'};
const domains = [
 ['Data Science','Data','Train a classifier','Train a classifier on customers.csv with target purchased.'],
 ['Software Engineering','Code','Check Python syntax','Check Python syntax of total = 7 without executing code.'],
 ['Research Assistant','Search','Find cited passages','Search document handbook.md for returns.'],
 ['Business Automation','Work','Route a support ticket','Route ticket OP-530 with category returns.']
];
const lab = '<div class="row lab"><div><h3>'+icon('Lab')+' &nbsp;Try the recovery lab</h3><p>Explore four connected goals with sample files and real local tools.</p></div><button class="outline" data-act="sample">Preview sample '+icon('Arrow')+'</button></div>';
const empty = (i,t,p) => '<div class="card empty"><span class="icon">'+icon(i)+'</span><h2>'+t+'</h2><p>'+p+'</p><button class="outline" data-page="Home">Start a task</button></div>';
const badge = (s,busy=false) => '<span class="badge '+(busy?'live':['verified','corroborated','answered','checked'].includes(s)?'ok':['stopped','error','failed','stale','blocked'].includes(s)?'bad':['review_required','partial','declined','withheld'].includes(s)?'warn':'')+'">'+human(s)+'</span>';
let page='Home', generation=0, mode='plan', draft='', limit=12, chain=false, model='', run={}, historyRows=[], sample=false;
let graph, trace, chosen, filter='', ref='', saved, timer, posting=false, lastStamp='', loading=false;
const pending = () => run.busy || ['preview','review_required'].includes(run.status);
$('nav').innerHTML=Object.entries(names).map(([k,v])=>'<button data-page="'+k+'">'+icon(k)+v+'</button>').join('');
$('#help').insertAdjacentHTML('afterbegin',icon('Help'));
function toast(message){
 clearTimeout(timer);$('#toast').textContent=message;timer=setTimeout(()=>$('#toast').textContent='',5500);
}
async function api(action,data={}){
 const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Studio':token},body:JSON.stringify(data)});
 const result=await r.json();
 if(!r.ok) throw Error(result.error||'Request failed');
 return result;
}
function modal(title,html){
 $('#title').textContent=title;$('#dialogbody').innerHTML=html;$('dialog').showModal();
}
async function health(){
 try{
  const info=await api('health');model=info.model;
  $('#health').textContent='Ollama · '+info.status;
  $('#led').className=info.status==='online'?'up':'';
  if($('.model')) $('.model').textContent=model;
 }catch(e){$('#health').textContent='Server unavailable';$('#led').className='';}
}
function waves(){
 const canvas=$('canvas'), ctx=canvas.getContext('2d'), reduced=matchMedia('(prefers-reduced-motion: reduce)');
 let last=-100;
 function frame(t){
  if(!canvas.isConnected)return;
  if(!reduced.matches)requestAnimationFrame(frame);
  if(t-last<33||document.hidden)return;
  last=t;
  const w=canvas.clientWidth,h=canvas.clientHeight,d=Math.min(devicePixelRatio,2);
  if(!w)return;
  if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=w*d;canvas.height=h*d;}
  ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);
  const grad=ctx.createLinearGradient(0,0,w,0);
  ['#7845ff00','#8454ff','#67bcff','#20e7ff','#896bff','#7e4aff00'].forEach((c,i)=>grad.addColorStop(i/5,c));
  ctx.strokeStyle=grad;
  for(let j=0;j<35;j++){
   ctx.beginPath();ctx.lineWidth=.85;ctx.globalAlpha=.14+.26*Math.sin(j/35*Math.PI);
   for(let i=0;i<=200;i++){
    let x=i/200,a=Math.abs(x-.5),f=j/34;
    const y=.57+.15*Math.sin(x*13+f*2+t*.00048)+.23*(f-.5)*Math.cos(x*14+t*.00035)+.05*Math.sin(x*23-f*3);
    ctx.lineTo(w*x,h*(.56+(y-.56)*Math.min(a*5,1)));
   }ctx.stroke();
  }
  ctx.globalAlpha=1;
  const glow=ctx.createRadialGradient(w/2,h*.56,24,w/2,h*.56,Math.min(115,w*.36));
  glow.addColorStop(0,'#644ee488');glow.addColorStop(1,'#644ee400');ctx.fillStyle=glow;ctx.fillRect(0,0,w,h);
 }
 frame(0);
}
let selectedRun, storageInfo={}, depth=0;
function route(next,restore){
 const id=next==='Graph'?kgMode+kgKey:next==='Chat'?thread:next==='Monitor'?run.id:next==='Archive'?saved?.id:next==='Execution'?selectedRun?.id:'';
 const previous=history.state;
 const push=!restore && previous?.studio && (previous.page!==next||previous.id!==id);
 if(push)depth++;
 history[push?'pushState':'replaceState']({studio:true,page:next,id,depth,sample,filter,ref,thread,fresh,kgMode,kgFilter:{...kgFilter},kgKey},'');
 $('#back').hidden=!depth&&!historyRows.length&&!run.id;
 $('#back').textContent=depth?'← Back':'← Last run';
}
async function restorePage(state){
 if(!state?.studio)return show('Home',true);
 depth=state.depth;sample=state.sample;filter=state.filter;ref=state.ref;
 let next=state.page;
 if(next==='Graph'){kgMode=state.kgMode||'runs';kgFilter=state.kgFilter||{};kgKey=state.kgKey||'';}
 if(next==='Chat'){thread=state.thread||'';fresh=!!state.fresh;}
 const gen=++generation;
 try{
  if(state.id && ['Execution','Monitor','Archive'].includes(next)){
   const current=run.id===state.id;
   const item=current?run:await api('archive',{id:state.id});
   if(gen!==generation)return;
   if(next==='Execution')selectedRun=item;
   else if(current)next='Monitor';
   else {saved=item;next='Archive';}
  }
  return show(next,true);
 }catch(e){toast(e.message);return show('Home',true);}
}
window.addEventListener('popstate',e=>restorePage(e.state));
function execution(s){
 const scope=s.preview.scope,p=s.progress;
 const steps=Object.values(s.results||{}).flatMap(r=>r.steps);
 const failures=steps.filter(t=>t.status==='failed').length;
 const node=(label,name,detail,kind='')=>'<details class="vertex '+kind+'"><summary><small>'+esc(label)+'</small><strong>'+human(name)+'</strong></summary>'+pretty(detail)+'</details>';
 const branches=scope.order.map(id=>{
  const g=p.goals.find(x=>x.id===id),spec=scope.goals.find(x=>x.id===id),result=s.results?.[id];
  const calls=result?.steps||[];
  const nodes=[node('Goal',id,spec)];
  if(!calls.length)nodes.push(node('No recorded output',g.reason||g.status,p.events.filter(e=>e.goal===id)));
  calls.forEach((step,i)=>nodes.push(node('Call '+(i+1)+' · '+step.status,step.tool,step,step.status)));
  nodes.push(node('Outcome · '+g.status,g.proofs.join(', ')||g.reason||g.status,g,g.status));
  return '<section class="card branch"><div class="row"><h2>'+agentMark(g.domains[0])+g.domains.map(human).join(' / ')+'</h2>'+badge(g.status)+'</div><p>'+esc(spec.objective)+'</p><small>'+
    (spec.after.length?'Requires '+spec.after.map(human).join(' + '):'Independent goal')+'</small><div class="flow">'+nodes.join('<i aria-hidden="true"></i>')+'</div>'+
    (g.status==='verified'?highlights(result):'')+'<details><summary>Decision events</summary>'+pretty(p.events.filter(e=>e.goal===id))+'</details></section>';
 }).join('');
 main.innerHTML=title('Run graph',badge(s.status))+'<p class="wrap">'+esc(s.text)+'</p>'+
 metrics({Goals:scope.order.length,Calls:p.calls,Failed_steps:failures,Verified:p.goals.filter(g=>g.status==='verified').length})+
 '<div class="row"><p>Select a node to inspect its data. '+(failures?'Failed steps remain visible after a repair.':'No failed tool steps recorded. First-pass success adds no failure evidence.')+'</p><button class="outline" data-act="incidents">'+icon('Graph')+' Browse failure history</button>'+(s.stored?graphButton('task:'+s.id):'')+'</div>'+branches;
}

let thread='',fresh=false,jobs=[],proposals=[],agentWorking=false;
const unsent=new Map();
function renderReview(container,plan,inline){
   container.innerHTML='<section class="card"><small>02 / '+esc(plan.planner)+' planner</small><h2>'+plan.stages.length+' execution steps</h2>'+(plan.retry_of?'<p class="evidence6">'+plan.reused+' unchanged local results eligible for reuse. Review changed sources and corrections. All dependent checks run again.</p>':'')+(plan.repair_once?'<p>One extra local draft allowed per Python step after failed verification.</p>':'')+'<p>Public URLs receive the displayed queries. Code and email drafts may use local Ollama. Sending requires separate approval.</p>'+plan.stages.map(flowStep).join('')+
   (plan.intelligence?'<label id="wfRiskLabel" class="check" '+(plan.needs_review?'':'hidden')+'><input type="checkbox" id="wfRisk"> I confirm the flagged decisions and any alternative sources selected after preflight.</label>':'')+
   '<label class="check"><input id="wfCheck" type="checkbox"> I reviewed the steps, sources, writes and dependencies.</label><button class="primary" data-act="'+(inline?'uRun':'wfRun')+'">Approve and run</button>'+(inline?' <button data-act="uDismiss">Discard plan</button>':'')+'</section>';
   plan.stages.filter(s=>s.tool==='research'&&s.options?.length>1).forEach(suggestBackup);
}
let chatMode='auto',reviewKey='',reviewText='',chatTests='',repairChat=false,splitChat=false;
function resultCard(m){
 if(m.workflow){
  return '<section class="chatResult" data-flow="'+esc(m.workflow)+'">'+activity9(m)+report10(m.report_text)+m.steps.map((s,i)=>'<details><summary>'+esc((i+1)+' · '+s.label)+' '+scope14(s)+'</summary>'+pretty(s)+'</details>').join('')+
   '<div class="bar">'+graphButton('workflow:'+m.workflow)+
   (m.retry?'<button class="primary" data-act="uRetry" data-key="'+esc(m.workflow)+'">Review recovery plan</button>':'')+
   (m.active?'<button class="outline" data-act="wfStop" data-key="'+esc(m.workflow)+'">Stop workflow</button>':'')+'</div></section>';
 }
 if(m.status==='task')return '<button class="outline" '+(run.id===m.id.slice(5)?'data-page="Monitor"':'data-act="archive" data-key="'+esc(m.id.slice(5))+'"')+'>Open task</button>';
 return ['answered','writing','recap'].includes(m.status)?'':'<p>'+human(m.status)+' · Excluded from model memory</p>';
}
function growChat(){
 const area=$('#ask');
 if(!area)return;
 area.style.height='auto';
 area.style.height=area.scrollHeight+'px';
}
// Guided requests are editable. Only the server can create an executable plan.
const guides9=[
 ['Data Science','Data',/\.csv$/i,'Choose a CSV. For model training, select the column to predict.'],
 ['Software Engineering','Code',/\.py$/i,'Use a Python file or generate a new function. Simple arithmetic tests are proposed automatically.'],
 ['Research Assistant','Search',/\.(pdf|md|txt|html)$/i,'Use a local document or choose an online topic. Review public queries before running.'],
 ['Business Automation','Work',/\.(txt|md|pdf|html|json)$/i,'Verify invoices, draft emails or route a ticket. Drafts are not sent.']
];
let selected9='',domain9=0,guideVersion=0;
function domainRow(){
 return '<div class="domainRow">'+guides9.map(([name,i],n)=>'<button data-act="guide" data-key="'+n+'">'+icon(i)+name+'</button>').join('')+'</div>';
}
function templates9(n,f,target){
 const data=f||'dataset.csv',py=f||'calculator.py',doc=f||'policy.pdf',bill=f||'invoice.txt';
 return [
 [['Analyze dataset','Analyze '+data],['Find missing values','Find missing values in '+data],
  ['Train classifier','Analyze '+data+' then train a classifier with target '+target,true],
  ['Train regressor','Analyze '+data+' then train a regressor with target '+target,true],
  ['Run AutoML','Run AutoML search on '+data+' with target '+target,true],
  ['Generate report','Analyze '+data+' for a profile report']],
 [['Debug file','Debug '+py],['Test addition','Debug '+py+' to add two numbers'],
  ['Generate a function','Generate Python function to multiply two numbers'],
  ['Check syntax','Check Python syntax of total = 7']],
 [['Summarize document','Summarize '+doc],['Find a passage','Research refund policy in '+doc],
  ['Extract key findings','Extract key findings from '+doc],['Cited report','Create a referenced report from '+doc],
  ['Draft an email','Draft an email from '+doc],['Online research','Research artificial intelligence in education'],
  ['Find papers','Find papers on autonomous agents']],
 [['Check invoice','Check invoice '+bill],['Draft email','Draft an email from '+bill],
  ['Verify and brief','Check invoice '+bill+' then draft a summary email'],
  ['Route a ticket','Route ticket OP-530 with category late_delivery']]
 ][n];
}
async function openGuide(n,file=''){
 const gen=generation,version=++guideVersion;
 domain9=n;
 const [label,i,eligible,help]=guides9[n];
 const files=(await api('files')).map(x=>x.name).filter(f=>eligible.test(f));
 if(gen!==generation||version!==guideVersion)return;
 const chosen=files.includes(file)?file:files.length===1?files[0]:'';
 selected9=chosen;
 const choices=files.map(f=>'<option '+(f===chosen?'selected':'')+' value="'+esc(f)+'">'+esc(f)+'</option>').join('');
 let columns=[];
 if(n===0&&chosen){
  try{columns=(await api('columns',{name:chosen})).columns;}catch(e){toast(e.message);}
 }
 if(gen!==generation||version!==guideVersion)return;
 const panel=$('#guide9');
 panel.hidden=false;
 panel.innerHTML='<div class="row"><b>'+icon(i)+esc(label)+'</b><button data-act="hideGuide" aria-label="Close suggestions">✕</button></div><p>'+esc(help)+'</p>'+
 '<div class="guideFiles"><select id="guideFile" aria-label="Workspace input"><option value="">'+(files.length?'Choose a file':'Import a file to get started')+'</option>'+choices+'</select>'+
 (columns.length?'<select id="guideTarget" aria-label="Target column"><option value="">Target column</option>'+columns.map(c=>'<option>'+esc(c)+'</option>').join('')+'</select>':'')+
 '<button class="outline" data-act="upload">'+icon('Plus')+' Import</button></div>'+
 '<div class="guideTasks">'+templates9(n,chosen,'').map(([name],idx)=>'<button data-act="choose9" data-key="'+idx+'">'+esc(name)+icon('Up')+'</button>').join('')+'</div>'+
 '<p>Choose a task to edit the prompt before sending.</p>';
}
function pick9(idx){
 const f=$('#guideFile').value,target=$('#guideTarget')?.value||'';
 const [,prompt,training]=templates9(domain9,f,target)[idx];
 if(training&&!target)return toast('Choose a dataset and its target column first.');
 if(!f&&[domain9===0,domain9===1&&idx<2,domain9===2&&idx<5,domain9===3&&idx<3].some(Boolean))
  return toast('Choose or import a file first.');
 if(domain9===3&&/\.json$/i.test(f)&&idx!==3)return toast('Choose a PDF or text document. JSON is for ticket routing.');
 selected9=f;
 $('#uMode').value=chatMode==='chat'?'auto':chatMode;
 chatMode=$('#uMode').value;
 const input=$('#ask');
 input.value=prompt;
 input.dispatchEvent(new Event('input',{bubbles:true}));
 $('#guide9').hidden=true;
 input.focus();
}
function activity9(m){
 const done=m.steps.filter(s=>s.status==='checked').length;
 const stage=m.steps.find(s=>s.status==='running');
 return '<div role="status" class="activity9"><progress value="'+done+'" max="'+m.steps.length+'"></progress>'+
 esc(m.preparing?'Preparing recovery for review':stage?stage.agent+' · '+stage.label:m.active?'Waiting for the next check':'Saved locally · '+human(m.state))+'</div>';
}
async function observePlan(id,gen,box){
 while(posting&&gen===generation&&box.querySelector?.('.planning9')){
  await new Promise(resolve=>setTimeout(resolve,350));
  if(!posting||gen!==generation||!box.querySelector('.planning9'))return;
  try{
   const r=await api('activity',{watch:id});
   const line=box.querySelector('.planning9');
   if(r.events.length&&line&&gen===generation&&line.dataset.watch===id)line.textContent=r.events.join(' → ');
  }catch{return;}
 }
}

function chatComposer(active){
 const modes=[['auto','Auto · local'],['vectors','Auto · embeddings'],['chat','Chat only']];
 return '<div class="chatDock"><section id="guide9" hidden></section><div class="chatBox">'+
 '<textarea id="ask" rows="1" maxlength="12000" aria-label="Chat message" placeholder="Ask anything">'+esc(unsent.get(thread))+'</textarea>'+
 '<div class="chatTools"><button class="roundTool" title="Import file to workspace" aria-label="Import file" data-act="upload">'+icon('Plus')+'</button>'+
 '<details id="chatOptions"><summary title="Tools and settings">'+icon('Settings')+'<span>Tools</span></summary>'+
 '<div class="toolPanel"><button data-act="browse9">'+icon('Search')+' Browse tasks</button><button data-act="uExample">'+icon('Workflows')+' Four-domain example</button>'+
 '<label>Arithmetic examples<input id="uExamples" placeholder="[[2,3,5]]" value="'+esc(chatTests)+'"></label>'+
 '<label class="check"><input id="uRepair" type="checkbox" '+(repairChat?'checked':'')+'> Allow one Python retry</label>'+
 '<label class="check"><input id="uSplit" type="checkbox" '+(splitChat?'checked':'')+'> Split goals with local Ollama</label>'+
 '<p>Auto checks local inputs. Embeddings use Ollama. Review sources and actions before execution.</p></div></details>'+
 '<div class="spacer"></div><select aria-label="Routing mode" id="uMode">'+modes.map(([v,t])=>'<option value="'+v+'" '+(v===chatMode?'selected':'')+'>'+t+'</option>').join('')+'</select>'+
 '<button class="roundSend" data-act="'+(active?'stopChat':'ask')+'" aria-label="'+(active?'Stop generating':'Send message')+'" title="'+(active?'Stop generating':'Send message (Enter)')+'">'+icon(active?'Stop':'Send')+'</button></div></div>'+
 '<div class="chatNote">Saved locally · '+esc(model)+' · Review important results</div></div>';
}
function chatHistory(rows){
 $('#chatSearch').value='';
 $('#chatList').innerHTML=rows.map(t=>'<button data-act="thread" data-key="'+esc(t.id)+'" title="'+esc(t.title)+'" '+(thread===t.id?'aria-current="true"':'')+'><span>'+esc(t.title)+'</span></button>').join('')||'<p>No saved chats yet</p>';
}
async function conversation(gen){
 reviewKey='';

 const data=await api('chats',{thread});
 if(gen!==generation)return;
 if(!fresh)thread=data.thread;
 history.replaceState({...history.state,thread,fresh},'');
 const messages=fresh?[]:data.messages;
 const active=run.thread===thread&&run.busy;
 chatHistory(data.threads);
 const turns=messages.map(m=>'<div class="bubble">'+esc(m.text)+'</div><article class="answer"><div class="chatText" '+(m.status==='writing'?'id="typing"':'')+'>'+esc(m.status==='writing'&&active?run.reply:(m.workflow||m.status==='recap'?m.reply.replace('steps checked · checked.', 'steps checked.'):m.reply))+'</div>'+resultCard(m)+'</article>').join('');
 main.innerHTML='<section class="talk"><div id="messages" aria-label="Conversation"><div class="reading">'+turns+
 (run.thread===thread&&run.message?'<p>'+esc(run.message)+'</p>':'')+
 '<div id="assistReview" aria-live="polite"></div></div></div>'+
 (!messages.length?'<h1 class="welcome" aria-label="Start a conversation">What can I help with?</h1>':'')+chatComposer(active)+(!messages.length?'<div class="starters9">'+domainRow()+'</div>':'')+'</section>';
 growChat();
 $('#messages').scrollTop=$('#messages').scrollHeight;
 if(messages.some(m=>m.active))watchFlow(gen);
}
function watchFlow(gen){setTimeout(async()=>{
  if(gen!==generation)return;
  try{
   const state=await api('chats',{thread});
   if(gen!==generation)return;
   if(state.messages.some(m=>m.active)){
    for(const m of state.messages.filter(x=>x.active)){
     const current=$('.chatResult[data-flow="'+m.workflow+'"]');
     if(current){
      const opened=[...current.querySelectorAll('details')].map(d=>d.open);
      current.previousElementSibling.textContent=m.reply;
      const staging=document.createElement('div');
      staging.innerHTML=resultCard(m);
      staging.querySelectorAll('details').forEach((d,i)=>d.open=opened[i]);
      current.replaceWith(staging.firstElementChild);
     }
    }
    return watchFlow(gen);
   }
   await show('Chat',true);
  }catch(e){toast(e.message);}
 },650);
}
async function chatAction(a,k){
 if(a==='thread'||a==='newchat'){if(a==='newchat'){unsent.delete('');chatTests='';repairChat=false;splitChat=false;}thread=k||'';fresh=a==='newchat';return show('Chat');}
 if(a==='stopChat'){await api('cancel',{id:run.id});return;}
 if(posting||pending())return toast('Finish or stop the active run first.');
 const gen=generation,key=thread,box=$('#assistReview'),input=$('#ask');
 if(a==='uDismiss'){box.innerHTML='';reviewKey='';return;}
 if(a==='uExample'){
  $('#uMode').value=chatMode='auto';
  $('#chatOptions').open=false;input.value=flowExample;growChat();unsent.set(key,input.value);$('#uExamples').value=chatTests='[[2,3,5],[4,6,10]]';
  box.innerHTML='';reviewKey='';return;
 }
 const text=(input.value||'').trim();
 if(a==='ask'&&!text)return;
 posting=true;
 try{
  if(a==='uRun'){
   if(!reviewKey||text!==reviewText)return toast('The request changed. Build a fresh plan.');
   if(!$('#wfCheck').checked)return toast('Review the plan first.');
   const choices=bindSources();
   if(Object.values(choices).some(ids=>new Set(ids).size!==ids.length))return toast('Choose a different fallback.');
   const r=await api('runFlow',{confirm_risk:!!$('#wfRisk')?.checked,approve:true,choices,token:flowPlan.token});
   if(!text||text===flowPlan.goal||!flowPlan.retry_of||/^(fix|retry|try again|dobara)/i.test(text))unsent.delete(key);
   if(gen===generation){thread=r.thread;fresh=false;await show('Chat',true);}
   return;
  }
  chatMode=$('#uMode').value||'auto';
  chatTests=($('#uExamples').value||'').trim();repairChat=$('#uRepair').checked;splitChat=$('#uSplit').checked;
  $('#guide9').hidden=true;guideVersion++;
  const watch=Date.now().toString(36)+Math.random().toString(36).slice(2);
  reviewKey='';box.innerHTML='<p role="status" class="planning9" data-watch="'+watch+'">Checking request…</p>';
  if(chatMode!=='chat')observePlan(watch,gen,box);
  box.scrollIntoView({block:'end'});
  const r=chatMode==='chat'&&a!=='uRetry'?{route:'chat',state:await api('new',{mode:'chat',text,thread:key,stream:true})}:
   await api('assist',{skills13:true,enhanced:true,selected:selected9,watch,thread:key,text:a==='uRetry'?'Retry':text,retry:a==='uRetry'?k:null,vectors:chatMode==='vectors',examples:chatTests,repair_once:repairChat,model:splitChat});
  if(r.route==='workflow'){
   if(gen!==generation)return;
   if(text!==input.value.trim()){box.innerHTML='';return;}
   flowPlan=r.plan;reviewKey=r.thread;reviewText=text;
   renderReview(box,flowPlan,true);bindSources();box.scrollIntoView({block:'start'});return;
  }
  unsent.delete(key);
  if(r.state)update(r.state);
  if(gen!==generation)return;
  thread=r.thread||r.state.thread;fresh=false;
  if(r.route==='task'){
   history.replaceState({...history.state,thread,fresh},'');
   return await show('Monitor');
  }
  await show('Chat',true);
 }catch(e){if(gen===generation){if(!reviewKey){box.innerHTML='<p class="danger">'+esc(e.message)+'</p><button class="outline" data-act="upload">Import file</button>'+domainRow();box.scrollIntoView({block:'end'});}toast(e.message);}}
 finally{posting=false;}
}
function scope14(r){
 const out=r.output||{};
 if(r.status==='checked'&&out.syntax==='valid'&&out.examples_passed===0)
  return '<span class="badge warn">Syntax only · behavior untested</span>';
 return badge(r.status,r.status==='running');
}
function checks14(out){
 if(!out.examples_passed)return '<p class="danger">Syntax only. Add input and expected output examples to check logic.</p>';
 const v=out.verification14||{};
 const branch=v.branches_total?' · '+esc(v.branches_checked)+'/'+esc(v.branches_total)+' branch outcomes covered':'';
 return '<p>Static checks · '+esc(out.examples_passed)+' examples passed'+branch+' · Review before running downloaded code</p>';
}
function jobCard(r,i){
 const out=r.output||{};
 return '<section class="card"><div class="row"><h2>'+esc(r.goal)+'</h2>'+scope14(r)+'</div><p>'+esc(r.name)+' · '+new Date(r.created*1000).toLocaleString()+'</p><p>'+r.events.map(esc).join(' → ')+'</p>'+
 (r.error?'<p class="danger">'+esc(r.error)+'</p><button class="outline" data-act="retryJob" data-key="'+i+'">Review another attempt</button>':
 '<details '+(i===0?'open':'')+'><summary>Inspect output</summary>'+(out.references?out.references.map(q=>'<blockquote>'+esc(q.quote)+'<p>'+esc(q.reference)+' · '+esc(q.location)+'</p></blockquote>').join(''):out.code?'<pre>'+esc(out.code)+'</pre>'+checks14(out):out.draft?'<pre>'+esc(out.body)+'</pre><p>Unsent email draft</p>':pretty(out))+'</details><button class="outline" data-act="downloadJob" data-key="'+i+'">Download result</button>')+
 graphButton(r.parent_workflow?'workflow:'+r.parent_workflow:r.graph_key)+'<details><summary>Source and checks</summary>'+pretty({review:r.preflight13,recovery:r.recovery12,audit:r.audit13,url:r.url,sha256:r.sha256,workflow:r.tool,prior:r.memory,examples:r.examples})+'</details></section>';
}
let flowText='',flowTests='',flowQuery='',flowPlan,flowHistory=[],flowApproval,flowBusy=false;
const flowExample='Analyze demo.csv\nDebug calc.py\nResearch refund policy in policy.pdf\nCheck invoice bill.txt\nDraft a summary email';
function recovery12Card(s){
 const r=s.recovery12;
 if(!r)return '';
 const trace=r.trace?'<details class="trace13"><summary>Inspect '+r.probes+' method checks</summary>'+r.trace.map(t=>'<p>'+esc(t.method)+' · '+esc(t.state)+'<br>'+esc(t.cause)+' · history '+esc(t.score)+(t.neural&&t.state==='candidate'?' · Local neural ranking favored '+esc(t.neural.method)+' (score '+esc(t.neural.score)+', previous first choice '+esc(t.neural.previous_first)+')':'')+(t.negative14?' · Similar inputs with no match '+esc(t.negative14.misses)+' · failed audits '+esc(t.negative14.failures)+(t.negative14.demoted?' · lower priority':''):'')+(t.prior_context?.length?' · Prior sequence in '+esc(t.prior_context.join(', ')):'')+'</p>').join('')+'</details>':'';
 return '<details class="repair12" open><summary>Studio '+(r.studio15?'15':r.studio14?'14':r.version===13?'13':'12')+' · '+esc(r.method)+'</summary><p>'+esc(r.cause)+'</p>'+
 trace+(r.intervention15?'<details><summary>Check each repair step</summary><p>'+esc(r.intervention15.reason||'Same source and plan, one step omitted at a time. Local checks only.')+'</p>'+r.intervention15.trials.map(t=>'<p>Without '+esc(t.omitted)+' · '+esc(t.outcome)+'</p>').join('')+'</details>':'')+(r.preview?'<pre>'+esc(r.preview)+'</pre>':'')+
 '<p>Review required · original file preserved</p><p>'+((r.wins+r.losses)?'History score '+r.score:'No prior outcomes')+
 (r.transfer.length?' · Shared method from '+esc(r.transfer.join(', ')):'')+'</p></details>';
}
function specialist(s){
 if(!s.agent)return '';
 const a=s.advice;
 const team='<div class="team7"><b>'+esc(s.agent)+'</b>'+(s.handoff.length?' · Receives checked results from '+esc([...new Set(s.handoff)].join(', ')):'')+'</div>';
 if(!a)return team;
 const history=a.matches.map(m=>'<div class="item"><div class="row"><b>'+esc(m.source||m.tool)+'</b>'+badge(m.state)+'</div><p>'+esc(m.path.join(' → '))+'</p><small>Similarity '+esc(m.score)+' · step '+m.stage+'</small> '+graphButton('workflow:'+m.workflow).replace('Explore graph','View prior run')+'</div>').join('');
 return team+'<div class="review7 '+esc(a.confidence)+'"><small>'+esc(a.confidence==='standard'?'Preflight':a.confidence==='confirm'?'Confirmation required':'Clarification required')+' · '+esc(a.source)+'</small><p>'+esc(a.message)+'</p>'+recovery12Card(s)+(a.alternatives?.length?'<details><summary>Review alternatives</summary>'+a.alternatives.map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>':'')+'<details><summary>'+a.matches.length+' similar steps · '+esc(a.method)+'</summary><p>Similarity describes the goal text. It does not predict success. Open a prior graph to inspect the path.</p>'+history+'</details></div>';
}
function recovery7(r){
 if(r.preparing)return '<p role="status">Preparing a recovery plan…</p>';
 if(!r.proposal)return '';
 const p=r.proposal;
 return '<div class="review7"><small>Automatic recovery plan · awaiting review</small>'+(p.error?'<p>'+esc(p.error)+'</p>':'<p>'+p.reused+' eligible for reuse · '+(p.steps.length-p.reused)+' to check again</p><details><summary>Proposed actions</summary>'+p.steps.map(t=>'<div class="item"><b>'+esc(t.action)+' · '+esc(t.label)+'</b><p>'+esc([t.source,t.message].filter(Boolean).join(' · '))+'</p></div>').join('')+'</details>')+'<p>Review rebuilds this proposal against current inputs. No retry has run.</p></div>';
}
function evaluation7(rows){
 const rate=(n,d)=>d?Math.round(100*n/d)+'%':'—';
 const cards=Object.entries(rows).map(([domain,m])=>'<div class="metric"><small>'+esc(domain)+'</small><strong>'+m.checked+' / '+m.attempts+'</strong><p>Checked / attempted · '+rate(m.checked,m.attempts)+'</p><p>Recovery · '+rate(m.recovered,m.retries)+' of '+m.retries+' attempts<br>Mean step time · '+(m.timed?(m.elapsed_ms/m.timed/1000).toFixed(3)+' s':'—')+'</p><p>'+m.recovered+' recovered · '+m.blocked+' blocked<br>'+m.reused+' reused · '+m.with_memory+' with recall</p></div>');
 return cards.length?'<details class="card"><summary>Studio 15 · Performance by domain</summary><div class="grid strip">'+cards.join('')+'</div><p>Counts are per step. Reuse and blocks are excluded from attempts. Recovery counts steps checked after failure or fallback. Mean time uses timed steps only. Recall measures use of related history, not its benefit.</p></details>':'';
}

function flowStep(s){
 const options=s.options||[];
 const indexes=options.map((o,i)=>'<option value="'+i+'">'+esc(o.name)+(o.url?' · Web':' · Local')+'</option>');
 return '<section class="flowStep"><div class="row"><small>'+String(s.id).padStart(2,'0')+' / '+esc(s.domain)+'</small>'+badge(s.after.length?'After '+s.after.join(' + '):'Independent')+'</div><h3>'+esc(s.label)+'</h3>'+
 specialist(s)+(s.previous?'<p>Previous state · '+badge(s.previous)+'</p>':'')+
 (s.reuse?'<p class="evidence6">Reuse '+esc(s.reuse.name)+' after checking its fingerprint again.</p>':'')+
 (s.change?'<p class="evidence6">Review target correction · '+esc(s.change.before)+' → '+esc(s.change.after)+'</p>':'')+
 (s.goal?'<p>'+esc(s.goal)+'</p>':'')+(s.generated_cases?'<p>Suggested arithmetic tests · the last number is the expected answer. Review before running.</p>':'')+(s.examples?.length?pretty(s.examples):'')+
 (options.length?'<label>Resource<select class="flowSource" '+(s.pinned?'disabled':'')+' id="src'+s.id+'">'+indexes.join('')+'</select></label>'+
 (s.tool==='research'&&options.length>1?'<label>On failure · review optional source<select class="flowSource" id="alt'+s.id+'"><option value="">Stop this branch</option>'+indexes.join('')+'</select></label>':'')+
 '<div class="bound" id="bound'+s.id+'"></div>':'')+'</section>';
}
function suggestBackup(s){
 const secondary=$('#alt'+s.id);
 if(!secondary)return;
 const primary=s.options[Number($('#src'+s.id).value)];
 const other=primary.name==='Wikipedia search'?'Crossref':primary.name==='Crossref'?'Wikipedia search':'';
 const index=s.options.findIndex(x=>x.name===other);
 secondary.value=index<0?'':String(index);
}
function bindSources(){
 const choices={};
 for(const s of flowPlan.stages.filter(s=>s.options)){
  const i=Number($('#src'+s.id).value),alt=$('#alt'+s.id)?.value;
  const ids=alt?[i,Number(alt)]:[i];
  choices[s.id]=ids;
  $('#bound'+s.id).innerHTML=ids.map((n,k)=>{
   const o=s.options[n];
   return '<p>'+ (k?'Fallback · ':'')+esc(o.url?'GET '+o.url:o.name)+
    (o.url&&o.tool==='analysis'?' · creates datasets/'+esc(o.name):'')+' · Prior check '+human(o.memory)+'</p>';
  }).join('');
 }
 return choices;
}
function researchStatus(s){
 if(s.tool!=='research'||!s.attempts?.length)return '';
 const attempts=s.attempts.map(a=>'<p><b>'+esc(a.name)+'</b> '+badge(a.status)+' '+esc(a.error||'')+'</p>').join('');
 const output=s.output?.references||[];
 const refs=output.map((q,i)=>{
  const link=String(q.reference||'');
  const label=/^https:\/\/(en\.wikipedia\.org|doi\.org)\//i.test(link)?'<a href="'+esc(link)+'" target="_blank" rel="noopener noreferrer">'+esc(q.location)+'</a>':esc(q.location)+' · '+esc(link);
  return '<blockquote><b>['+(i+1)+'] '+label+'</b><p>'+esc(q.quote)+'</p></blockquote>';
 }).join('');
 return '<div class="sourceReport">'+attempts+(s.output?.relevance?'<p class="evidence6">'+esc(s.output.relevance)+' · '+Number(s.output.excluded)+' excluded · Keyword matching only</p>':'')+(refs||'<p>Review the source settings with Use goal again, or import a local PDF and name it in the goal.</p>')+'</div>';
}
function report10(text){
 if(!text)return '';
 return '<details class="taskLine"><summary>Workflow report</summary><div class="report10">'+esc(text)+'</div></details>';
}
function renderWorkflow(r,smtp){
 const visibleWarning=s=>s.output?.warning&&!s.after?.some(i=>r.stages[i-1]?.output?.warning===s.output.warning);
 const finished=r.stages.filter(s=>s.status==='checked').length;
 return '<section class="card wfResult"><div class="row"><small>'+esc(new Date(r.created*1000).toLocaleString())+' · '+esc(r.planner)+'</small>'+badge(r.status,r.status==='running')+'</div><h2 class="wrap">'+esc(r.goal)+'</h2><progress value="'+finished+'" max="'+r.stages.length+'"></progress><p>'+finished+' of '+r.stages.length+' steps checked</p>'+
 (r.stages.some(s=>s.output?.verification14?.scope==='syntax_only')?'<p class="danger">Python syntax checked only. Behavior remains untested.</p>':'')+report10(r.report_text)+recovery7(r)+(r.retry_of?'<p class="evidence6">Recovery run · '+r.stages.filter(s=>s.reused_from).length+' saved results reused</p>'+graphButton('workflow:'+r.retry_of).replace('Explore graph','Previous graph'):'')+
 r.stages.map(s=>(s.reused_from?'<p>Evidence reused · '+esc(s.name)+'</p>':'')+(visibleWarning(s)?'<p class="danger">'+esc(s.output.warning)+'</p>':'')+researchStatus(s)+'<details class="taskLine"><summary>'+s.id+' · '+esc(s.label)+' '+scope14(s)+'</summary>'+
 (s.error?'<p class="danger">'+esc(s.error)+'</p>':'')+pretty({blocked_by:s.blocked_by,recovery:s.recovery12,diagnosis:s.diagnosis,memory:s.memory11,agent:s.agent,handoff:s.handoff,verified_by:s.verified_by,after:s.after,attempts:s.attempts,sha256:s.sha256,result:s.output})+
 (smtp&&r.status==='checked'&&s.output?.draft?'<button class="outline" data-act="wfMail" data-key="'+r.id+'-'+s.id+'">Review email delivery</button>':'')+'</details>').join('')+
 '<div class="bar">'+(r.rows&&['failed','partial','interrupted'].includes(r.status)?'<button class="primary" data-act="wfRetry" data-key="'+esc(r.id)+'">'+(r.proposal?'Review recovery plan':'Replan failed steps')+'</button>':'')+graphButton('workflow:'+r.id)+(r.status==='running'?'<button data-act="wfStop" class="danger" data-key="'+r.id+'">Stop remaining steps</button>':'<button class="outline" data-act="wfExport" data-key="'+r.id+'">Export results</button>'+(r.report_text?'<button class="outline" data-act="wfText" data-key="'+r.id+'">Download report</button>':'')+'<button data-act="wfReuse" data-key="'+r.id+'">Use goal again</button>')+'</div></section>';
}
async function refreshFlows(gen){
 const d=await api('flows');
 if(!d.records.some(r=>r.status==='running'||r.preparing)){
  const totals=await api('evaluation7');
  if(gen===generation&&page==='Workflows')$('#wfEval').innerHTML=evaluation7(totals);
 }
 if(gen!==generation||page!=='Workflows')return;
 flowHistory=d.records;
 const opened=[...document.querySelectorAll('#wfRecords details')].map(x=>x.open);
 $('#wfHealth').innerHTML=Object.keys(d.learning||{}).length?'<details class="card"><summary>Verification by domain · latest 12 workflows</summary><p>Counts cover steps. Recovered steps are included in checked. Reused outputs are excluded.</p>'+Object.entries(d.learning).map(([name,m])=>'<div class="item"><b>'+esc(name)+'</b><div class="bar">'+Object.entries(m).map(([k,n])=>badge(k+' · '+n)).join('')+'</div></div>').join('')+'</details>':'';
 $('#wfRecords').innerHTML=d.records.map(r=>renderWorkflow(r,d.smtp)).join('')||'<p>No workflows yet. Build your first plan above.</p>';
 document.querySelectorAll('#wfRecords details').forEach((el,i)=>el.open=!!opened[i]);
 if(d.records.some(r=>r.status==='running'||r.preparing))setTimeout(()=>{if(gen===generation)refreshFlows(gen).catch(e=>toast(e.message));},900);
}
async function workflows(gen){
 main.innerHTML=title('Workflows','<button class="outline" data-act="upload">Import file</button>')+
 '<p>Plan and review several actions together. Use a new line for independent goals. Use “then” for a dependency. Review every resource before starting.</p>'+
 '<section class="card agentForm"><small>01 / Objective</small><textarea id="wfGoal" maxlength="1800" aria-label="Workflow objective" placeholder="Analyze iris.csv then train a classifier with target species">'+esc(flowText)+'</textarea>'+
 '<div class="bar presets"><button data-act="wfExample">Four-domain example</button><button data-act="wfResearch">Online research</button><button data-page="Agent">Source catalog</button></div>'+
 '<label>Workflow mode<select id="wfMode"><option value="concepts">Studio 15 · Local experience</option><option value="vectors">Studio 15 · Local embeddings</option><option value="legacy">Studio 6 · Classic</option></select></label><p>Adaptive modes inspect suggested local inputs during planning. Embeddings send matching goal text to local Ollama. Execution and revised plans require approval.</p>'+
 '<label class="check"><input id="wfEnhanced" type="checkbox" checked> Review local recovery suggestions in adaptive modes</label><details><summary>Planner and verification settings</summary><label class="check"><input id="wfSkills13" type="checkbox" checked> Studio 15 · Combine verified local recovery skills</label><label class="check"><input id="wfModel" type="checkbox"> Ask local Ollama to split the goal into steps</label><label class="check"><input id="wfRepair" type="checkbox"> Allow one extra local Python draft if the first fails verification</label><label>Research query override<input id="wfQuery" value="'+esc(flowQuery)+'" placeholder="Derived from your research request by default"></label><label>Python arithmetic tests · expected value last<input id="wfTests" value="'+esc(flowTests)+'" placeholder="[[2,3,5]]"></label></details>'+
 '<div class="bar"><button class="primary" data-act="wfPlan">'+icon('Workflows')+' Build plan</button></div></section><div id="wfReview" aria-live="polite"></div><div class="row section"><h2>Execution history</h2><small>SQLite · Latest 12</small></div><div id="wfEval"></div><div id="wfHealth"></div><div id="wfRecords"></div>';
 await refreshFlows(gen);
}
async function wfAction(a,k){
 const gen=generation;
 if(a==='wfOpen'){flowText=$('#goal').value;flowTests=$('#examples').value;flowQuery=$('#publicQuery').value;return show('Workflows');}
 if(a==='wfExample'||a==='wfResearch'||a==='wfReuse'){
  const old=flowHistory.find(r=>r.id===k);
  flowText=old?.goal||(a==='wfExample'?flowExample:'Research artificial intelligence in education');
  flowTests=a==='wfExample'?'[[2,3,5],[4,6,10]]':old?.stages.find(s=>s.examples?.length)?JSON.stringify(old.stages.find(s=>s.examples?.length).examples):'';
  flowQuery='';return show('Workflows',true);
 }
 if(a==='wfExport'||a==='wfText'){
  const r=flowHistory.find(x=>x.id===k),el=document.createElement('a');
  el.href=URL.createObjectURL(new Blob([a==='wfText'?r.report_text:JSON.stringify(r,null,2)],{type:a==='wfText'?'text/plain;charset=utf-8':'application/json'}));
  el.download='workflow-'+r.id+(a==='wfText'?'.txt':'.json');el.click();setTimeout(()=>URL.revokeObjectURL(el.href),5000);return;
 }
 if(a==='wfStop'){await api('stopFlow',{id:k});return toast('Stopping at the next step boundary.');}
 if(flowBusy)return;
 flowBusy=true;
 try{
  if(a==='wfMail'){
   const [id,n]=k.split('-');
   const m=await api('reviewMail',{id,stage:Number(n)});
   if(gen!==generation)return;
   flowApproval=m.token;
   return modal('Review outgoing email','<p>From '+esc(m.sender)+'</p><p>To '+esc(m.recipient)+'</p><h3>'+esc(m.subject)+'</h3><pre>'+esc(m.body)+'</pre><label class="check"><input id="wfSendCheck" type="checkbox"> I approve sending this exact message.</label><button class="primary" data-act="wfSend">Send email now</button>');
  }
  if(a==='wfSend'){
   if(!$('#wfSendCheck').checked)return toast('Confirm delivery first.');
   $('dialog').close();await api('deliver',{token:flowApproval,approve:true});return toast('Accepted by SMTP server.');
  }
  if(a==='wfPlan'||a==='wfRetry'){
   const retry=a==='wfRetry';
   if(retry){
    const old=flowHistory.find(r=>r.id===k);
    $('#wfGoal').value=old.goal;$('#wfTests').value=old.examples;$('#wfQuery').value=old.query;
    $('#wfMode').value=old.intelligence||'legacy';$('#wfRepair').checked=old.repair_once;$('#wfModel').checked=false;
   }
   flowText=$('#wfGoal').value;flowQuery=$('#wfQuery').value;flowTests=$('#wfTests').value;
   $('#wfReview').innerHTML='<p>Checking resources and dependencies…</p>';
   const skills13=$('#wfSkills13').checked, intelligence=$('#wfMode').value, enhanced=$('#wfEnhanced').checked, split=$('#wfModel').checked;
   const plan=retry?await api('retryFlow',{id:k,enhanced,skills13}):await api('planFlow',{enhanced,skills13,intelligence,goal:flowText,repair_once:$('#wfRepair').checked,examples:flowTests.trim(),query:flowQuery,model:$('#wfModel').checked});
   if(gen!==generation||$('#wfSkills13').checked!==skills13||$('#wfEnhanced').checked!==enhanced||$('#wfMode').value!==intelligence||$('#wfModel').checked!==split||$('#wfGoal').value.trim()!==plan.goal||$('#wfTests').value!==flowTests||$('#wfQuery').value!==flowQuery||$('#wfRepair').checked!==plan.repair_once)return;
   flowPlan=plan;
   renderReview($('#wfReview'),plan,false);
   bindSources();$('#wfReview').scrollIntoView({block:'start'});return;
  }
  if(a==='wfRun'){
   if(!$('#wfCheck').checked)return toast('Review the plan first.');
   const choices=bindSources();
   if(Object.values(choices).some(ids=>new Set(ids).size!==ids.length))return toast('Choose a different fallback.');
   await api('runFlow',{confirm_risk:!!$('#wfRisk')?.checked,approve:true,choices,token:flowPlan.token});
   if(gen===generation){$('#wfReview').innerHTML='';await refreshFlows(gen);$('#wfRecords').scrollIntoView({block:'start'});}
  }
 }catch(e){toast(e.message);if(gen===generation&&['wfPlan','wfRetry'].includes(a))$('#wfReview').innerHTML='<p class="danger">'+esc(e.message)+'</p>';}
 finally{flowBusy=false;}
}

async function agentView(gen){
 const data=await api('resources');
 if(gen!==generation)return;
 jobs=data.jobs;
 main.innerHTML=title('Agent workspace','<button class="outline" data-act="upload">Import file</button>')+
 '<p>Run one action on a file or source. Use Workflows for linked steps and Chat for follow-up questions.</p>'+
 '<section class="card agentForm"><small>01 / Goal</small><textarea id="goal" aria-label="Goal" placeholder="Analyze the iris dataset" maxlength="1800"></textarea>'+
 '<select id="workflow" aria-label="Workflow"><option value="">Detect workflow from goal</option>'+Object.entries(data.tools).map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join('')+'</select>'+
 '<div class="bar presets">'+['Analyze the iris dataset','Generate Python function add(a,b) returning a+b','Research refund policy','Check invoice bill.txt'].map((g,i)=>'<button data-act="preset" data-key="'+esc(g)+'">'+icon(domains[i][1])+domains[i][0]+'</button>').join('')+'</div>'+
 '<details><summary>Public search or Python test cases</summary><label>Wikipedia search query<input id="publicQuery" maxlength="150" placeholder="Only this query goes to Wikipedia"></label><label>Arithmetic examples, expected answer last<input id="examples" placeholder="[[2,3,5],[4,5,9]]"></label></details>'+
 '<div class="bar"><button class="primary" data-act="discover">'+icon('Search')+' Discover resources</button><button class="outline" data-act="wfOpen">Multi-step workflow →</button></div></section>'+
 '<div id="proposals" aria-live="polite"></div>'+
 '<details class="card"><summary>External source catalog</summary><p>Register a direct public HTTPS file. Use trusted sources only. No credentials or private links.</p><div id="catalog">'+
 data.sources.map(s=>'<p>'+esc(s.name)+' · '+esc(s.url)+'</p>').join('')+
 '</div><div class="agentForm"><input id="sourceName" placeholder="resource.csv" aria-label="Resource name"><input id="sourceUrl" placeholder="https://…" aria-label="Source URL"><button class="outline" data-act="register">Save source</button></div></details>'+
 '<div class="row section"><h2>Agent history</h2><small>Latest 100 · SQLite</small></div>'+jobs.map(jobCard).join('');
}
function choices(){
 const item=proposals[Number($('#resource').value)];
 $('#consent').innerHTML='<p>'+esc(item.goal)+'</p><p>'+(item.url?'GET '+esc(item.url)+(item.tool==='analysis'?' · Save a new CSV in datasets':''):'Local · '+esc(item.name))+'</p>'+
 (['generate','debug','email'].includes(item.tool)?'<p>May send selected text and goal to local Ollama. Draft only. No email delivery or code execution.</p>':'')+
 (['debug','generate'].includes(item.tool)&&!item.examples.length?'<p class="danger">Syntax only. To check logic, add examples and discover again.</p>':'')+
 (item.generated_cases?'<p>Suggested arithmetic examples. Check each expected value before approval.</p>':'')+(item.examples.length?pretty(item.examples):'')+
 '<p>Last matching check · '+human(item.memory)+'</p>'+
 (item.blocked13?'<p class="danger" role="alert"><b>Clarification required</b> · '+esc(item.blocked13)+'</p>':
 (item.preflight13?'<p>'+esc(item.preflight13)+'</p>':'')+recovery12Card(item)+
 (item.review13?'<label class="check"><input type="checkbox" id="jobRecovery"> I reviewed the proposed changes and warnings.</label>':'')+
 '<label class="check"><input type="checkbox" id="jobConfirm"> I approve this resource and action.</label><button class="primary" data-act="execute">Run approved action</button>');
}
async function agentAction(a,k){
 if(agentWorking)return toast('An agent action is already running.');
 if(a==='preset'||a==='retryJob'){
  const job=a==='retryJob'?jobs[k]:{goal:k,tool:'',examples:k.startsWith('Generate')?[[2,3,5],[1,9,10]]:[]};
  $('#goal').value=job.goal;$('#workflow').value=job.tool;$('#examples').value=JSON.stringify(job.examples);
  $('#publicQuery').value='';$('#proposals').innerHTML='';$('#goal').focus();return;
 }
 if(a==='downloadJob'){
  const out=jobs[k].output;
  const body=out.code||out.draft||(out.references?[out.title,...out.references.map(q=>q.quote+'\n'+q.reference+' · '+q.location)].join('\n\n'):JSON.stringify(out,null,2));
  const el=document.createElement('a');el.href=URL.createObjectURL(new Blob([body],{type:'text/plain;charset=utf-8'}));
  el.download='AutoCurix-'+jobs[k].created+(out.code?'.py':out.draft?'.eml':out.references?'.txt':'.json');
  el.click();setTimeout(()=>URL.revokeObjectURL(el.href),5000);return;
 }
 const gen=generation;
 agentWorking=true;
 try{
  if(a==='register'){
   const name=$('#sourceName').value.trim(),url=$('#sourceUrl').value.trim();
   await api('register',{name,url});
   if(gen===generation){toast('Source added. Run discovery again.');$('#catalog').insertAdjacentHTML('beforeend','<p>'+esc(name)+' · '+esc(url)+'</p>');$('#sourceName').value='';$('#sourceUrl').value='';}
   return;
  }
  if(a==='discover'){
   const goal=$('#goal').value.trim();
   if(/^(what happened|why did it fail|show results|explain the results|kya hua)[?.! ]*$/i.test(goal)){
    $('#proposals').innerHTML='<p>For a single job, open Inspect output in Agent history. For a chat workflow, ask in its original conversation.</p><button class="outline" data-page="Chat">Open Chat</button>';return;
   }
   if(/\bthen\b|\n|\btrain\b/i.test(goal))return wfAction('wfOpen');
   $('#proposals').innerHTML='<p role="status">Checking local files and the catalog…</p>';
   const params={goal,tool:$('#workflow').value,examples:$('#examples').value.trim(),query:$('#publicQuery').value.trim()};
   const plan=await api('discover',params);
   if(gen!==generation||goal!==$('#goal').value.trim()||params.tool!==$('#workflow').value||params.examples!==$('#examples').value.trim()||params.query!==$('#publicQuery').value.trim())return;
   proposals=plan.options;
   $('#proposals').innerHTML='<section class="card"><small>02 / Review</small><h2>'+esc(plan.action)+'</h2>'+
    (proposals.length?'<select id="resource" aria-label="Resource">'+proposals.map((o,i)=>'<option value="'+i+'">'+esc(o.name)+(o.url?' · External':' · Local')+'</option>').join('')+'</select><div id="consent"></div>':'<p>No eligible resource. Import '+esc(plan.extensions.join(', '))+' or register a public source below. For research add a Wikipedia query.</p>')+'</section>';
   if(proposals.length)choices();
   $('#proposals').scrollIntoView({block:'nearest'});return;
  }
  const confirm_recovery=$('#jobRecovery')?.checked===true;
  if($('#jobRecovery')&&!confirm_recovery)return toast('Review the proposed recovery first.');
  if(!$('#jobConfirm').checked)return toast('Review and confirm the proposed action.');
  const token=proposals[Number($('#resource').value)].token;
  $('#proposals').innerHTML='<p role="status">Running and checking the result…</p>';
  const result=await api('execute',{token,confirm_recovery});
  if(gen===generation){await show('Agent',true);$('main .section')?.scrollIntoView({block:'center'});}
  toast(result.error||(result.output?.verification14?.scope==='syntax_only'?'Syntax only. Behavior untested.':'Checks completed. Result saved.'));
 }catch(e){if(gen===generation)$('#proposals').innerHTML='<p class="danger">'+esc(e.message)+'</p>';else toast(e.message);}
 finally{agentWorking=false;}
}

function composer(){
 return '<div class="box"><textarea aria-label="Request" maxlength="12000" id="prompt" placeholder="'+(mode==='plan'?'Describe a task, or add one goal per line…':'Ask your local AI a question…')+'">'+esc(draft)+'</textarea><div class="bar"><button title="Import a workspace file" aria-label="Import file" data-act="upload">'+icon('Attach')+'</button><select aria-label="Interaction mode" id="mode"><option value="plan">Task</option><option value="agent">Agent</option><option value="flows">Workflows</option><option value="chat" '+(mode==='chat'?'selected':'')+'>Chat</option></select><button data-act="options" title="Run settings" aria-label="Run settings">'+icon('Settings')+'</button><div class="spacer"></div><span class="model">'+esc(model)+'</span><button class="primary" data-act="submit">'+(mode==='plan'?'Plan task':'Send')+' '+icon('Arrow')+'</button></div></div>';
}
function lastRun(){
 const item=run.id?run:historyRows[0];
 if(!item||!$('#resume'))return;
 $('#resume').innerHTML='<button '+(run.id?'data-page="Monitor"':'data-act="archive" data-key="'+esc(item.id)+'"')+'>'+icon('History')+'<b>Return to task</b><span>'+esc(item.text.slice(0,90))+'</span>'+icon('Arrow')+'</button>';
}
function home(){
 main.innerHTML='<div class="home"><div id="resume"></div><div class="hero"><canvas aria-hidden="true"></canvas><img src="/autocurix.png" alt="AutoCurix AI"><h1>What should we <em>solve?</em></h1><p>'+(mode==='plan'?'Give your agent a goal. Review the plan before it runs.':'Chat with your local model. No tools or workspace access.')+'</p></div>'+composer()+
 '<div class="bar assistantBar"><button class="outline" data-page="Chat">Open Studio 8 chat →</button><span>Questions, tasks and multi-step workflows</span></div><div class="row section"><h2>Start with a domain</h2><small>Editable prompts</small></div><div class="grid">'+domains.map(([name,i,p],j)=>'<button class="starter" data-act="starter" data-key="'+j+'"><span class="icon c'+j+'">'+icon(i)+'</span>'+icon('Up')+'<b>'+name+'</b><span class="muted">'+p+'</span></button>').join('')+'</div>'+lab+'</div>';
 lastRun();waves();
}
function plan(scope){
 return scope.order.map(id=>{
  const g=scope.goals.find(v=>v.id===id),p=scope.plans[id];
  return '<div class="item"><b>'+human(id)+'</b> · '+esc(g.objective)+'<p>After '+(g.after.map(human).join(', ')||'no prerequisites')+'</p>'+
   p.steps.map(s=>'<div class="tags">'+badge(s.domain)+'<b>'+human(s.capability)+'</b> · '+esc(s.permission)+'</div>'+pretty(s.arguments)).join('')+'</div>';
 }).join('')+'<details><summary>Full plan, constraints and dependencies</summary>'+pretty(scope)+'</details>';
}
function review(r){
 const b=r.body,p=b.change,c=p.change;
 return '<section class="card review"><small>'+human(b.kind)+' · '+human(b.goal)+'</small><h2>Review the '+human(c.field)+' change</h2><p>'+human(p.failure_code||p.reason||'Prevent a recurring failure')+' · '+b.calls_left+' calls left</p>'+
 '<div class="diff"><div class="output removed"><b>Previous</b>'+esc(JSON.stringify(c.old))+'</div><div class="output added"><b>Proposed</b>'+esc(JSON.stringify(c.new))+'</div></div><p>Downstream goals · '+(b.downstream.map(human).join(', ')||'None')+'</p><p>'+esc(p.revised_plan?.objective)+'</p><details><summary>Revised plan and evidence</summary>'+pretty(p)+'</details><label class="check"><input type="checkbox" id="confirm"> I reviewed the revised plan and its impact.</label><div class="bar"><button class="primary" data-act="accept">Approve correction</button><button class="outline" data-act="decline">Decline this goal</button></div><p class="tight">Independent goals may continue. Cancel the run to stop remaining work.</p></section>';
}
function highlights(result){
 const v=result?.steps.at(-1)?.output;
 if(!v||typeof v!=='object')return '';
 const keys=['model','accuracy','macro_f1','mae','rmse','r2','train_rows','test_rows','valid','node_count','matching_lines','ticket','category','queue','response_hours','dispatched'];
 return '<div class="tags">'+keys.filter(k=>Object.hasOwn(v,k)).map(k=>'<span class="badge">'+human(k)+' · '+esc(typeof v[k]==='number'?Number(v[k].toFixed(4)):v[k])+'</span>').join('')+'</div>'+
 (Array.isArray(v.citations)?v.citations.slice(0,3).map(c=>'<p class="wrap">'+esc(v.document)+' · line '+esc(c.line)+' — '+esc(c.quote)+'</p>').join(''):'');
}
function agentMark(domain){
 const index=['data_science','software_engineering','research_assistant','business_automation'].indexOf(domain);
 return index<0?'':'<span class="icon mini c'+index+'">'+icon(domains[index][1])+'</span>';
}
function renderRun(s,archive=false){
 if(!s.id){main.innerHTML=empty('Monitor','No active run','Submit a task to preview its plan or try the isolated recovery lab.')+lab;return;}
 const p=s.progress||{},scope=s.preview?.scope, active=!archive && pending();
 const status=s.busy?(s.cancelling?'cancelling':scope?'running':s.mode==='chat'?'thinking':'planning'):s.status;
 let html='<div class="row"><div><small>'+(s.sample?'Isolated lab':s.mode==='chat'?'Private chat':'Local execution')+' · '+new Date(s.created*1000).toLocaleTimeString()+'</small><h1>'+(s.mode==='chat'?'Conversation':status==='preview'?'Review your plan':'Run monitor')+'</h1></div>'+badge(status,s.busy)+'</div>';
 html+='<div class="bubble">'+esc(s.text)+'</div>';
 if(s.message)html+='<section class="card"><h2>Unable to continue</h2><p>'+esc(s.message)+'</p><button data-act="edit" class="outline">Edit request</button></section>';
 if(s.mode==='chat'&&s.reply)html+='<section class="card reply">'+esc(s.reply)+'</section>'+(archive?'':composer());
 if(s.busy&&!scope) html+='<p role="status">Waiting for '+(s.sample?'the local tools':esc(model))+'…</p>';
 if(scope){
  if(!active)html+='<div class="row ribbon"><div><small>'+ (archive?'Archived task':'Execution report')+'</small><h2>'+p.goals.filter(g=>g.status==='verified').length+' of '+scope.order.length+' goals verified</h2></div><button class="primary" data-act="related">'+icon('Graph')+' Explore graph</button></div>';
  html+='<div class="row"><div class="tags">'+badge((p.calls||0)+' / '+scope.budget.max_calls+' calls')+badge(scope.order.length+' goals')+badge('15 min limit')+'</div>'+(active?'<button class="danger" data-act="cancel">Cancel run</button>':'')+'</div>';
  if(status==='preview')html+='<section class="card"><h2>Execution order</h2><p>Minimum '+scope.minimum_calls+' tool calls. Independent goals continue after a decline. Each revision requires a new approval.</p>'+plan(scope)+'<label class="check"><input id="confirm" type="checkbox"> I reviewed all inputs, permissions and dependencies.</label><div class="bar"><button class="primary" data-act="start">Approve &amp; run</button>'+(s.sample?'':'<button data-act="edit">Edit request</button>')+'</div></section>';
  else {
   if(status==='review_required')html+=review(p.review);
   html+='<div class="split"><section class="card"><h2>Goal progress</h2>'+scope.order.map(id=>{
    const g=p.goals.find(x=>x.id===id),result=s.results?.[id];
    return '<div class="item"><div class="row"><b>'+agentMark(g.domains[0])+human(id)+' · '+g.domains.map(human).join(', ')+'</b>'+badge(g.status)+'</div><p>'+g.calls+' calls · '+(g.proofs.map(human).join(', ')||human(g.reason||'Awaiting verification'))+'</p>'+
     (g.status==='verified'?highlights(result):'')+(result?result.steps.map(step=>'<details><summary>'+human(step.tool)+' · '+human(step.status)+' · View output</summary>'+pretty(step.output)+'</details>').join('')+
     '<details><summary>Recovery evidence and ranking</summary>'+pretty({reason:result.reason,ranking:result.ranking,evidence:result.evidence})+'</details>':'')+'</div>';
   }).join('')+'<details><summary>Original plan</summary>'+plan(scope)+'</details></section>';
   if(p.events.length)html+='<section class="card activity"><h2>Decision timeline</h2><div class="timeline">'+[...p.events].reverse().map(e=>'<div class="event"><b>'+e.sequence+' · '+human(e.event)+'</b> &nbsp; '+human(e.goal)+'<p>'+human(e.reason||e.step||e.kind)+' · '+e.calls+' calls</p></div>').join('')+'</div></section>';
   html+='</div>';
  }
 }
 if(active&&!scope)html+='<button class="danger" data-act="cancel">Cancel request</button>';
 if(!active)html+='<div class="bar"><button class="primary" data-page="Home">New task</button>'+(scope?'<button data-act="export">Export timeline</button>':'')+'</div>';
 main.innerHTML=html;
}
function scopeChoice(){
 return '<select aria-label="History source" id="source"><option value="active">My workspace</option><option value="sample" '+(sample?'selected':'')+'>Recovery lab</option></select>';
}
function title(text,controls=''){
 return '<div class="row"><h1>'+text+'</h1>'+controls+'</div>';
}
function metrics(data){
 return '<div class="grid strip">'+Object.entries(data).map(([k,v])=>'<div class="metric"><small>'+human(k)+'</small><strong>'+esc(v)+'</strong></div>').join('')+'</div>';
}
function files(rows){
 main.innerHTML=title('Workspace files','<button data-act="upload" class="primary">Import file</button>')+'<p>Local inputs only. Existing files stay unchanged. Click to preview the first 8,000 characters.</p>'+
 '<div class="card"><h3>Supported inputs</h3><p>CSV up to 5 MB · Python up to 128 KB · PDF up to 5 MB · HTML, Markdown or text up to 1 MB · routing.json up to 32 KB</p><p class="tight">Use UTF-8 and simple filenames. Studio 15 also accepts marked UTF-16 and UTF-32 for local CSV profiles, Python, Markdown and text up to 512 KB within each file limit. Python is inspected statically. Policies route locally without sending tickets.</p></div>'+
 (rows.length?rows.map((f,i)=>'<button class="tile" data-act="read" data-key="'+esc(f.name)+'">'+icon('Files')+'<span>'+esc(f.name)+'</span><div class="spacer"></div><span class="muted">'+esc(f.folder)+' · '+Math.ceil(f.size/1000)+' KB</span></button>').join(''):empty('Files','No files yet','Import an input or try the syntax check without a file.'));
}
function rankerPanel(models,feedback={}){
 if(!models)return '';
 const cards=Object.entries(models).map(([key,m])=>{
  const info=Object.entries(m.counts||{}).map(([k,v])=>'<p>'+esc(k)+' · '+esc(v)+'</p>').join('');
  return '<article class="skill13"><small>'+esc(key)+'</small><h3>'+esc(m.status)+' · '+esc(m.unique)+' distinct inputs</h3>'+info+
   (m.validation?'<p>Training '+esc(m.trained)+' · validation '+esc(m.correct)+'/'+esc(m.validation)+' · most frequent class '+esc(m.baseline)+'/'+esc(m.validation)+'</p>':'')+'</article>';
 }).join('');
 return '<details id="neural13" open><summary>Studio 15 · Local neural ranking</summary>'+
 '<p>Only audited outcomes count. Each model needs three distinct files per method for at least two methods. The validation score must reach 80% and beat the most frequent method. Small samples are preliminary.</p>'+
 '<div class="skills13">'+cards+'</div><p>Matching layouts · '+esc(feedback.miss||0)+' rejected method probes · '+esc(feedback.audit||0)+' terminal audit failures. Counts are distinct sources per method and layout. Repeated failures can lower priority.</p><p>These networks order eligible methods. Each repair still requires review and verification. Ollama weights stay unchanged.</p></details>';
}
function dashboard11(d){
 if(!d)return '';
 const rate=(a,b)=>b?Math.round(a*100/b)+'% ('+a+'/'+b+')':'No observations';
 const cards=Object.entries(d.domains).map(([name,t])=>'<article class="metric"><small>'+esc(name)+'</small><strong>'+t.checked+' / '+(t.checked+t.failed)+'</strong>'+
 '<p>Checked steps · '+t.failed+' failed</p><p>'+t.repairs+' repair drafts · '+t.recall+' related inputs<br>'+t.transfers+' cross-domain alerts</p>'+
 '<p>Memory changed choice<br><b>'+rate(t.assisted_ok,t.assisted)+'</b></p><p>Default choice<br><b>'+rate(t.baseline_ok,t.baseline)+'</b></p></article>').join('');
 const failures=d.failures.map(f=>'<article class="item"><div class="row"><b>'+esc(f.domain)+' · '+esc(f.cause)+'</b>'+graphButton('workflow:'+f.id)+'</div><p>'+esc(f.evidence)+'</p><p>Next action · '+esc(f.action)+'</p></article>').join('');
 const recovered=(d.recovery12||[]).map(t=>'<article class="item"><b>'+esc(t.domain)+' · '+esc(t.method)+'</b><p>Verified '+rate(t.verified,t.attempts)+' · '+t.transfers+' with cross-domain evidence</p></article>').join('');
 const methods=(d.skills13||[]).map(t=>'<article class="skill13"><small>'+esc(t.domain)+'</small><h3>'+esc(t.method)+'</h3><p>Verified '+rate(t.verified,t.verified+t.failed)+'</p><p>'+(t.portable?t.transferred+' with shared evidence':'Domain specific')+'</p></article>').join('');
 const ranking=d.ranked.map(r=>'<div class="item"><b>'+esc(r.domain)+' · '+esc(r.method)+'</b><p>'+esc(r.cause)+' · '+rate(r.wins,r.total)+' · ranking score '+r.score+'</p></div>').join('');
 return '<section id="learning11" class="card"><small>Studio 15 · Workflow history</small><h2>Learning across domains</h2><p>'+d.workflows+' finished workflows in the latest 128 records. Counts exclude blocked and reused steps.</p><div class="grid strip">'+cards+'</div>'+
 '<p>Choice rates cover Studio 11 input steps only. A repair draft can pass in the first run. Only a linked retry counts below. These groups may differ in difficulty.</p>'+
 rankerPanel(d.neural13,d.feedback14)+'<details id="skills13" open><summary>Studio 15 · Recovery skills</summary><p>Includes audited standalone recoveries. Each method in a chain shares the final audit result. Shared evidence can change search order. It does not grant approval.</p><div class="skills13">'+(methods||'<p>No audited methods in this window.</p>')+'</div></details>'+
 '<details id="recoveries12" open><summary>Studio 12 · Reviewed local recovery</summary><p>Includes first runs and retries. Verification requires the downstream check. Reused inputs are excluded.</p>'+(recovered||'<p>No local recovery attempts yet.</p>')+'</details>'+
 '<details><summary>Ranked recovery strategies</summary><p>Score = (successful retries + 1) / (attempts + 2). Small samples are preliminary.</p>'+(ranking||'<p>No linked retries with an available parent.</p>')+'</details>'+
 '<details><summary>Recent failures and likely causes · '+d.failures.length+'</summary>'+(failures||'<p>No failed steps in this window.</p>')+'</details></section><h2>Task recovery evidence</h2>';
}
function learning(a,evidence){

 const c=a.counts;
 main.innerHTML=title('Learning insights',scopeChoice())+dashboard11(evidence)+metrics({Workflows:c.workflows,Incidents:c.cases,Patterns:c.patterns,Corroborated:c.corroborated_groups})+
 '<p>Evidence from the latest '+a.policy.window+' workflows. Support requires four resolved workflows, two verified contexts and consistent results. Prior failures can still block a strategy.</p>'+
 (a.groups.length?'<div class="card"><h2>Incidents by domain</h2>'+Object.entries(a.domain_incidents).map(([key,n])=>'<div class="item"><div class="row"><b>'+human(key)+'</b>'+n+'</div><progress max="'+Math.max(1,c.cases)+'" value="'+n+'"></progress></div>').join('')+'</div><h2>Recovery strategies</h2>'+a.groups.map(g=>{
 const s=g.current;
 return '<section class="card"><div class="row"><b>'+human(g.context.capability)+' · '+human(g.context.strategy||g.context.code)+'</b>'+badge(g.quality)+'</div><p>'+human(g.context.domain)+' · '+g.verified_contexts+' verified contexts</p><p>'+s.counts.verified+' verified · '+s.counts.failed+' failed · Support score '+(s.support_score==null?'unavailable':s.support_score.toFixed(3))+'</p><p>'+g.reasons.map(human).join(' · ')+'</p><details><summary>Evidence breakdown</summary>'+pretty(g)+'</details></section>';
 }).join(''):empty('Learning','No recorded incidents','Verified recoveries and failure evidence will appear here.'));
}
function draw(){
 const nodes=trace.nodes, edges=trace.edges, focus=nodes.find(n=>n.id===trace.focus)||nodes[0];
 const rest=nodes.filter(n=>n!==focus), pos=new Map([[focus.id,[420,225]]]);
 rest.forEach((n,i)=>{
  const a=2*Math.PI*i/rest.length;
  pos.set(n.id,[420+298*Math.cos(a),225+179*Math.sin(a)]);
 });
 const links=edges.filter(e=>e.source===chosen||e.target===chosen);
 const lines=edges.map(e=>{
  const [x,y]=pos.get(e.source),[a,b]=pos.get(e.target);
  return '<line x1="'+x+'" y1="'+y+'" x2="'+a+'" y2="'+b+'" class="'+(links.includes(e)?'hot':'')+'"/>';
 }).join('');
 const get=id=>nodes.find(n=>n.id===id);
 const label=n=>human(n.label||n.kind);
 const dots=nodes.map(n=>{
  const [x,y]=pos.get(n.id);
  return '<g role="button" tabindex="0" aria-label="'+label(n)+'" data-act="node" data-key="'+esc(n.id)+'" class="'+(chosen===n.id?'chosen':'')+'"><title>'+label(n)+'</title><circle cx="'+x+'" cy="'+y+'" r="'+(n===focus?19:12)+'"/><text text-anchor="middle" x="'+x+'" y="'+(y+33)+'">'+human(n.kind)+'</text></g>';
 }).join('');
 $('#plot').innerHTML='<div class="trace"><svg viewBox="0 0 840 460" aria-label="Incident relationships">'+lines+dots+'</svg></div><h3>'+label(get(chosen))+'</h3>'+
 links.map(e=>'<button class="tile" data-act="node" data-key="'+esc(e.source===chosen?e.target:e.source)+'"><span>'+label(get(e.source))+' → '+human(e.relation)+' → '+label(get(e.target))+'</span></button>').join('')+
 '<details><summary>Incident evidence</summary>'+pretty(trace.incidents)+'</details>';
}
let kgMode='runs',kgKey='',kgFilter={},kgData,kgScale=1,kgFocus=0;
const graphButton=key=>'<button class="outline" data-act="kgOpen" data-key="'+esc(key)+'">'+icon('Graph')+' Explore graph</button>';
function graphTabs(){
 return '<div class="bar kgTabs"><button class="'+(kgMode==='runs'?'primary':'outline')+'" data-act="kgRuns">Execution graphs</button><button class="'+(kgMode==='failure'?'primary':'outline')+'" data-act="kgFailures">Failure history</button></div>';
}
function kgSelect(id,label,values){
 return '<select id="kg'+id+'" aria-label="'+label+'"><option value="">'+label+'</option>'+values.map(v=>'<option '+(kgFilter[id]===v?'selected':'')+' value="'+esc(v)+'">'+human(v)+'</option>').join('')+'</select>';
}
async function knowledgeView(gen){
 const list=await api('knowledge',kgFilter);
 if(gen!==generation)return;
 const records=list.records, offset=kgFilter.offset||0;
 kgKey=kgKey||records[0]?.key||'';
 const data=kgKey?await api('network',{key:kgKey}):null;
 if(gen!==generation)return;
 kgData=data;kgFocus=0;kgScale=1;
 route('Graph',true);
 if(data&&!records.some(x=>x.key===kgKey))records.unshift(data.item);
 main.innerHTML=title('Knowledge graph')+graphTabs()+
 '<p>Explore saved workflows, agent jobs and tasks. Select a node for evidence below the graph. Drag the background to pan. Lab incidents are in Failure history.</p>'+
 '<div class="bar kgFilters">'+kgSelect('domain','All domains',['Data science','Software engineering','Research assistant','Business automation'])+
 kgSelect('kind','All types',['workflow','agent','task'])+kgSelect('status','All states',['checked','verified','failed','partial','blocked','stopped','cancelled','error','running'])+
 '<input id="kgSearch" placeholder="Search goals" aria-label="Search goals" value="'+esc(kgFilter.search)+'"><button class="outline" data-act="kgApply">Search</button><button data-act="kgRuns">Reset</button></div>'+
 (list.skipped?'<p class="danger">'+list.skipped+' unreadable records skipped.</p>':'')+
 (data?'<div class="bar kgPicker"><select id="kgRecord" aria-label="Saved execution">'+records.map(r=>'<option value="'+esc(r.key)+'" '+(r.key===kgKey?'selected':'')+'>'+esc(new Date(r.created*1000).toLocaleString()+' · '+r.kind+' · '+r.status+' · '+r.goal.slice(0,110))+'</option>').join('')+'</select>'+
 (offset?'<button data-act="kgPrev">Newer</button>':'')+(offset+40<list.total?'<button data-act="kgNext">Older</button>':'')+
 '<small>'+list.total+' matching records</small></div>'+
 '<section class="card kgPanel"><div class="row"><small>'+esc(data.item.kind+' / '+data.item.domains.join(' · '))+'</small>'+badge(data.item.status)+'</div><h2 class="wrap">'+esc(data.item.goal)+'</h2>'+
 '<div class="row"><div class="bar"><button class="outline" data-act="kgOut" aria-label="Zoom out">−</button><button class="outline" data-act="kgFit">Fit</button><button class="outline" data-act="kgIn" aria-label="Zoom in">+</button><button class="outline" data-act="kgReset" aria-label="Reset zoom to 100 percent">100%</button><span id="kgPct" aria-live="polite"></span></div><small>'+data.nodes.length+' nodes · '+data.edges.length+' connections</small></div>'+
 '<div id="kgMap" tabindex="0" aria-label="Drag to pan or use arrow keys to scroll"></div><div id="kgInfo" aria-live="polite"></div></section>'+
 '<p>Older agent jobs can also appear inside a workflow. Record counts include unlinked historical jobs. Checks describe the saved run at execution time.</p>':
 empty('Graph','No matching executions','Reset filters or run a workflow. Chats are kept separate.'));
 if(data){kgDraw();kgPan();}
}
function kgDraw(){
 const {nodes,edges}=kgData, levels=[], rows=[];
 for(const n of nodes){
  const d=Math.max(0,...edges.filter(e=>e.target===n.id).map(e=>levels[e.source]+1));
  levels.push(d);(rows[d]??=[]).push(n);
 }
 const w=Math.max(...rows.map(r=>r.length))*190+24,h=rows.length*106+18;
 const positions=[];
 rows.forEach((r,i)=>r.forEach((n,j)=>positions[n.id]=[w/2+(j-(r.length-1)/2)*190,48+i*106]));
 const links=edges.map(e=>{
  const [x,y]=positions[e.source],[a,b]=positions[e.target];
  return '<path class="kgLink '+([e.source,e.target].includes(kgFocus)?'active':'')+'" d="M'+x+' '+(y+32)+' C'+x+' '+(y+57)+' '+a+' '+(b-57)+' '+a+' '+(b-33)+'" marker-end="url(#kgArrow)"/>';
 }).join('');
 const short=(s,n)=>s.length>n?s.slice(0,n-1)+'…':s;
 const boxes=nodes.map(n=>{
  const [x,y]=positions[n.id], state=['checked','verified','succeeded'].includes(n.status)?'pass':['failed','error','blocked'].includes(n.status)?'fail':'';
  return '<g role="button" tabindex="0" aria-label="'+esc(n.kind+' '+n.label+' '+n.status)+'" data-act="kgNode" data-key="'+n.id+'" class="'+state+(n.id===kgFocus?' focus':'')+'" transform="translate('+x+' '+y+')"><title>'+esc(n.label)+'</title><rect x="-86" y="-32" width="172" height="64" rx="12"/><text y="-12">'+esc(short(n.kind,21))+'</text><text y="5">'+human(short(n.label,21))+'</text><text y="21">'+human(n.status)+'</text></g>';
 }).join('');
 const map=$('#kgMap');
 map.innerHTML='<svg width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'" aria-label="Execution from top to bottom"><defs><marker id="kgArrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path fill="#65dbef" d="M0 0L6 3L0 6Z"/></marker></defs>'+links+boxes+'</svg>';
 kgZoom('reset');kgInspect();
}
function kgInspect(){
 const n=kgData.nodes[kgFocus];
 const links=kgData.edges.filter(e=>[e.source,e.target].includes(kgFocus)).map(e=>{
  const out=e.source===kgFocus, other=kgData.nodes[out?e.target:e.source];
  return '<button class="outline" data-act="kgJump" data-key="'+other.id+'">'+(out?'→ ':'← ')+esc(e.relation)+' · '+human(other.label)+'</button>';
 });
 $('#kgInfo').innerHTML='<small>'+esc(n.kind)+'</small><h3 class="wrap">'+esc(n.label)+'</h3>'+ (n.status?badge(n.status):'')+
 Object.entries(n.details).map(([k,v])=>'<p class="wrap"><b>'+human(k)+'</b> · '+(k==='source'&&/^https:\/\//.test(v)?'<a rel="noopener noreferrer" target="_blank" href="'+esc(v)+'">'+esc(v)+'</a>':esc(Array.isArray(v)?v.join(' → '):typeof v==='object'?JSON.stringify(v):v))+'</p>').join('')+'<div class="bar">'+links.join('')+'</div>';
}
function kgZoom(factor){
 const map=$('#kgMap'), svg=$('#kgMap svg');
 if(!svg?.viewBox)return;
 const {width,height}=svg.viewBox.baseVal;
 const reset=factor==='reset', fit=factor===0;
 const centre=(size,scroll,length)=>(size<=length?size/2:scroll+length/2)/kgScale;
 const x=centre(width*kgScale,map.scrollLeft,map.clientWidth);
 const y=centre(height*kgScale,map.scrollTop,map.clientHeight);
 if(reset)kgScale=1;
 else if(fit)kgScale=Math.min(1.5,(map.offsetWidth-6)/width,(map.offsetHeight-6)/height);
 else kgScale=Math.min(3,Math.max(Math.min(.25,kgScale),kgScale*factor));
 svg.setAttribute('width',width*kgScale);svg.setAttribute('height',height*kgScale);
 $('#kgPct').textContent=Math.round(100*kgScale)+'%';
 map.scrollLeft=reset||fit?(width*kgScale-map.clientWidth)/2:x*kgScale-map.clientWidth/2;
 map.scrollTop=reset||fit?0:y*kgScale-map.clientHeight/2;
}
function kgPan(){
 const map=$('#kgMap');
 map.onpointerdown=e=>{
  if(e.target.closest('g')||e.button!==0||e.pointerType==='touch')return;
  const x=e.clientX+map.scrollLeft,y=e.clientY+map.scrollTop;
  map.setPointerCapture(e.pointerId);
  map.onpointermove=p=>{map.scrollLeft=x-p.clientX;map.scrollTop=y-p.clientY;};
 };
 map.onlostpointercapture=()=>map.onpointermove=null;
}
function kgAction(a,k){
 if(a==='kgFailures'){kgMode='failure';sample=false;filter=ref='';return show('Graph');}
 if(a==='kgNode'||a==='kgJump'){
  kgFocus=Number(k);
  document.querySelectorAll('#kgMap g').forEach((g,i)=>g.classList.toggle('focus',i===kgFocus));
  document.querySelectorAll('.kgLink').forEach((p,i)=>p.classList.toggle('active',[kgData.edges[i].source,kgData.edges[i].target].includes(kgFocus)));
  kgInspect();
  if(a==='kgJump')$('#kgMap g[data-key="'+kgFocus+'"]').scrollIntoView({block:'nearest',inline:'center'});
  return;
 }
 if(a==='kgReset')return kgZoom('reset');
 if(['kgIn','kgOut','kgFit'].includes(a))return kgZoom(a==='kgFit'?0:a==='kgIn'?1.25:.8);
 kgMode='runs';kgKey='';
 if(a==='kgApply')kgFilter={search:$('#kgSearch').value,kind:$('#kgkind').value,status:$('#kgstatus').value,domain:$('#kgdomain').value};
 else if(a==='kgNext'||a==='kgPrev')kgFilter.offset=(kgFilter.offset||0)+(a==='kgNext'?40:-40);
 else if(a==='kgPick')kgKey=k;
 else {kgFilter={};if(a==='kgOpen')kgKey=k;}
 return show('Graph');
}

async function graphView(gen){
 const s=graph.summary, list=graph.recent.filter(n=>!filter||n.domain===filter);
 if(!list.some(n=>n.id===ref))ref=list[0]?.id;
 main.innerHTML=title('Knowledge graph',scopeChoice())+graphTabs()+metrics({Workflows:s.workflows,Incidents:s.cases,Nodes:s.nodes,Edges:s.edges})+
 '<p>Workspace failure history covers up to 50 recent incidents. Use Explore graph on a run for its execution path. Select a node to inspect its connections.</p><div class="bar section"><select id="domain" aria-label="Filter by domain"><option value="">All domains</option>'+
 s.domains.map(d=>'<option value="'+esc(d.domain)+'" '+(filter===d.domain?'selected':'')+'>'+human(d.domain)+'</option>').join('')+'</select>'+
 (list.length?'<select id="incident" aria-label="Select incident">'+list.map(n=>'<option value="'+esc(n.id)+'" '+(ref===n.id?'selected':'')+'>'+human(n.capability)+' · '+human(n.code)+' · '+esc(n.id.slice(0,6))+'</option>').join('')+'</select>':'')+'</div>'+
 (list.length?'<section class="card"><div id="plot">Loading evidence…</div></section>':empty('Graph','No matching incidents','Successful first attempts do not create failure evidence.'));
 if(!ref)return;
 const result=await api('trace',{sample,incident:ref});
 if(gen!==generation)return;
 trace=result;chosen=trace.focus;draw();
}
const recentButton=(s,index,compact)=>'<button data-act="archive" data-key="'+esc(s.id)+'" class="'+(compact?'':'tile')+'">'+icon(s.sample?'Lab':'History')+'<span>'+esc(s.text.slice(0,compact?48:300))+'</span>'+(compact?'':'<small>'+(s.stored?'SQLite':'Session')+'</small><span class="muted tight">'+new Date(s.created*1000).toLocaleString()+'</span>'+badge(s.status))+'</button>';
async function recent(){
 [historyRows,storageInfo]=await Promise.all([api('history'),api('storage')]);
 $('#db').textContent=storageInfo.available?'SQLite · '+historyRows.filter(r=>r.stored).length+' tasks':'Storage warning';
 $('#db').classList.toggle('fault',!storageInfo.available);
 $('#db').title='Workspace · '+storageInfo.workspace;
 if(historyRows.length)$('#back').hidden=false;
 if(page==='Home')lastRun();
 $('#recent').innerHTML=historyRows.slice(0,5).map((s,i)=>recentButton(s,i,true)).join('')||'<p>No runs yet</p>';
}
async function show(next,restore=false){
 route(next,restore);
 const gen=++generation;
 selected9='';guideVersion++;page=next;document.body.classList.remove('open');document.body.classList.toggle('chatPage',page==='Chat');
 $('#crumb').textContent=names[page]||(page==='Execution'?'Run graph':'Past run');
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('sel',b.dataset.page===page));
 window.scrollTo(0,0);main.classList.remove('enter');void main.offsetWidth;main.classList.add('enter');
 main.innerHTML='<p role="status">Loading…</p>';
 try{
  if(page==='Graph'&&kgMode==='runs')return await knowledgeView(gen);
  if(page==='Chat')return await conversation(gen);
  if(page==='Workflows')return await workflows(gen);
  if(page==='Agent')return await agentView(gen);
  if(page==='Monitor'&&run.thread){thread=run.thread;fresh=false;return show('Chat',true);}
  if(page==='Execution')return execution(selectedRun);
  if(page==='Home')return home();
  if(page==='Monitor'){
   if(!run.id){await recent();if(gen!==generation)return;
    if(historyRows.length){saved=await api('archive',{id:historyRows[0].id});if(gen===generation)return show('Archive',true);return;}
   }
   return renderRun(run);
  }
  if(page==='Archive')return renderRun(saved,true);
  if(page==='History'){
   await recent();if(gen!==generation)return;
   main.innerHTML=title('Run history')+'<p>Workspace · '+esc(storageInfo.workspace)+'</p><p>'+(storageInfo.available?'SQLite saves task prompts and results locally. Conversations are saved in Chat. Lab runs stay in this session.':'Storage unavailable or a save failed. Session-only items may disappear on exit.')+'</p><input id="searchRuns" placeholder="Search requests or status…" aria-label="Search history"><div id="matches"></div>'+
    (historyRows.map((s,i)=>recentButton(s,i,false)).join('')||empty('History','No finished runs','Your completed tasks will appear here.'));
   return;
  }
  const result=await api(page.toLowerCase()==='learning'?'audit':page.toLowerCase(),{sample:page!=='Files'&&sample});
  if(gen!==generation)return;
  if(page==='Graph'){graph=result;return await graphView(gen);}
  if(page==='Learning'){
   const evidence=sample?null:await api('learning11');
   if(gen===generation)learning(result,evidence);
  }
  if(page==='Files')files(result);
 }catch(e){if(gen===generation)main.innerHTML=title(names[page],scopeChoice())+'<p>'+esc(e.message)+'</p>';}
}
function update(s){
 run=s;
 if(page==='Chat'&&s.thread&&s.thread===thread&&s.busy&&$('#typing')){
  const list=$('#messages'),pin=list.scrollTop+list.clientHeight>=list.scrollHeight-50;
  $('#typing').textContent=s.reply;
  if(pin)list.scrollTop=list.scrollHeight;
 }
 $('#active').textContent=pending()?(run.busy?'In progress':'Review pending'):'';
 const stamp=[s.id,s.status,s.busy,s.cancelling,s.progress?.events.length].join(':');
 if(stamp!==lastStamp){
  if(page==='Monitor'){if(s.status==='review_required'&&!s.busy)window.scrollTo(0,0);renderRun(run);}
  lastStamp=stamp;
  if(page==='Chat'&&s.thread===thread&&!s.busy)show('Chat',true);
  if(!pending())recent().catch(()=>{});
 }
}
async function poll(){
 if(loading||posting)return;
 loading=true;
 const gen=lastStamp;
 try{const s=await api('state',{stamp:gen});if(!posting&&gen===lastStamp&&!s.unchanged)update(s);else if(s.unchanged&&$('#active').textContent==='Disconnected')update(run);}
 catch{ $('#active').textContent='Disconnected'; }
 finally{loading=false;}
}
async function send(action,data){
 if(posting)return;
 posting=true;
 try{
  const s=await api(action,data);
  if(action==='new'){draft='';sample=s.sample;filter='';ref='';}
  update(s);await show('Monitor');
 }finally{posting=false;}
}
async function button(b){
 const k=b.dataset.key, a=b.dataset.act;
 if(a==='guide')return openGuide(Number(k),selected9);
 if(a==='hideGuide'){guideVersion++;$('#guide9').hidden=true;return;}
 if(a==='browse9'){$('#chatOptions').open=false;$('#guide9').hidden=false;$('#guide9').innerHTML='<div class="row"><b>Choose a domain</b><button data-act="hideGuide">Close</button></div>'+domainRow();return;}
 if(a==='choose9')return pick9(Number(k));
 if(a?.startsWith('kg'))return kgAction(a,k);
 if(b.dataset.page==='Graph'){kgMode='runs';kgFilter={};kgKey='';}
 if(a?.startsWith('wf'))return wfAction(a,k);
 if(['ask','stopChat','thread','newchat','uRun','uRetry','uExample','uDismiss'].includes(a))return chatAction(a,k);
 if(['preset','discover','register','execute','retryJob','downloadJob'].includes(a))return agentAction(a,k);
 if(b.dataset.page){
  if(b.dataset.page==='Monitor'&&run.thread){thread=run.thread;fresh=false;return show('Chat');}
  if(b.classList.contains('new')){draft='';mode='plan';}
  return show(b.dataset.page);
 }
 if(a==='menu')return document.body.classList.toggle('open');
 if(a==='close')return $('dialog').close();
 if(a==='health'){await health();return toast($('#health').textContent+' · '+model);}
 if(a==='help')return modal('AutoCurix AI guide','<h3>Plan a task</h3><p>Import your file first, then use its exact name. Use one goal per line. Link goals in settings if each requires proof from the previous one. Ctrl + Enter submits a request.</p><h3>Try it offline</h3><p>Preview the recovery lab. Review the four proposed changes yourself. Its temporary files and history disappear when the server closes.</p><h3>Review and stop</h3><p>Check the intent and arguments of every plan. A decline stops that branch. Cancel stops remaining work after any in-flight call. Time spent reviewing counts toward 15 minutes.</p><h3>Local model</h3><p>Run Ollama with '+esc(model)+' installed. Chat shares recent answered turns with that model. Auto routes supported tasks for review. Use Chat only for conversation without tools. Close the server with Ctrl+C when done.</p>');
 if(a==='options')return modal('Run settings','<label class="check">Maximum tool calls <input id="limit" type="number" min="1" max="48" value="'+limit+'"></label><label class="check"><input type="checkbox" id="chain" '+(chain?'checked':'')+'> Each line depends on the previous goal</label><p>Up to 12 goals. Dependencies require proof, and do not transfer values. The lab uses its own dependency tree. Runs stop at step boundaries after 15 minutes, including review time.</p><button class="primary" data-act="apply">Save settings</button>');
 if(a==='apply'){
  const value=Number($('#limit').value);
  if(!Number.isInteger(value)||value<1||value>48){$('#limit').focus();return;}
  limit=value;chain=$('#chain').checked;$('dialog').close();return;
 }
 if(a==='starter'){mode='plan';draft=domains[Number(k)][3];home();$('#prompt').focus();return;}
 if(a==='sample'||a==='submit'){
  if(pending()){toast('Resolve the current run first.');return show('Monitor');}
  if(a==='submit'&&!draft.trim())return $('#prompt').focus();
  return send('new',{mode:a==='sample'?'sample':mode,text:a==='sample'?'':draft.trim(),limit,chain});
 }
 if(a==='edit'){
  if(page==='Archive'){draft=saved.text;mode=saved.mode==='chat'?'chat':'plan';return show('Home');}
  draft=run.text;mode=run.mode==='chat'?'chat':'plan';
  if(pending())await send('cancel',{id:run.id});
  return show('Home');
 }
 if(a==='start'||a==='accept'){
  if(!$('#confirm')?.checked){toast('Confirm your review before approving.');return $('#confirm')?.focus();}
  if(a==='start')return send('start',{id:run.id,token:run.preview.approval_sha256,dependencies:true});
 }
 if(a==='accept'||a==='decline'){
  const r=run.progress.review;
  return send('decide',{id:run.id,token:r.review_sha256,accept:a==='accept',revision:r.body.change.revised_plan_sha256});
 }
 if(a==='cancel')return send('cancel',{id:run.id});
 if(a==='back'){
  if(depth)return history.back();
  if(run.id&&page!=='Monitor')return show('Monitor');
  if(historyRows.length&&page==='Home'){saved=await api('archive',{id:historyRows[0].id});return show('Archive');}
  return show('Home');
 }
 if(a==='archive'){
  const gen=generation,item=await api('archive',{id:k});
  if(gen!==generation)return;
  saved=item;return show('Archive');
 }
 if(a==='related'){selectedRun=page==='Archive'?saved:run;return show('Execution');}
 if(a==='incidents'){kgMode='failure';sample=selectedRun.sample;filter='';ref='';return show('Graph');}
 if(a==='export'){
  const s=page==='Archive'?saved:run,p=s.progress;
  const url=URL.createObjectURL(new Blob([JSON.stringify({sample:s.sample,status:s.status,goals:p.goals,calls:p.calls,events:p.events},null,2)],{type:'application/json'}));
  const el=document.createElement('a');el.download='autocurix-'+s.id+'.json';el.href=url;el.click();setTimeout(()=>URL.revokeObjectURL(url),5000);return;
 }
 if(a==='node'){chosen=k;draw();return;}
 if(a==='upload')return $('#upload').click();
 if(a==='read'){
  const r=await api('read',{name:k});
  return modal(k,'<pre>'+esc(r.text)+'</pre><button class="primary" data-act="use" data-key="'+esc(k)+'">Use in task</button>');
 }
 if(a==='use'&&/\.(pdf|html)$/i.test(k)){$('dialog').close();await show('Agent');$('#goal').value='Research '+k;return;}
 if(a==='use'){
  $('dialog').close();mode='plan';draft=promptFor(k);return show('Home');
 }
}
function promptFor(name){
 const ext=name.split('.').pop().toLowerCase();
 if(ext==='csv')return 'Train a classifier on '+name+' with target ';
 if(ext==='py')return 'Inspect module '+name;
 if(ext==='json')return 'Route ticket OP-530 with category ';
 return 'Search document '+name+' for ';
}
document.addEventListener('click',event=>{
 if(page==='Chat'&&$('#guide9')&&!event.target.closest('#guide9,[data-act=guide],[data-act=upload]'))$('#guide9').hidden=true;
 if(page==='Chat'&&$('#chatOptions')&&!event.target.closest('#chatOptions'))$('#chatOptions').open=false;
 const b=event.target.closest('[data-act],[data-page]');
 if(b)button(b).catch(e=>toast(e.message));
});
document.addEventListener('input',e=>{if(e.target.id==='prompt')draft=e.target.value;
 if(['wfGoal','wfModel','wfQuery','wfTests','wfRepair','wfMode','wfEnhanced','wfSkills13'].includes(e.target.id)){
  flowText=$('#wfGoal').value;flowTests=$('#wfTests').value;flowQuery=$('#wfQuery').value;
  $('#wfReview').innerHTML='';
 }
 if(page==='Chat'&&['ask','uMode','uExamples','uRepair','uSplit'].includes(e.target.id)){
  if(reviewKey){reviewKey='';$('#assistReview').innerHTML='';}
  if(e.target.id==='uMode')chatMode=e.target.value;
 }
 if(e.target.id==='ask'){unsent.set(thread,e.target.value);growChat();}
 if(e.target.id==='chatSearch'){
  const query=e.target.value.trim().toLowerCase();
  document.querySelectorAll('#chatList button').forEach(b=>b.hidden=!b.textContent.toLowerCase().includes(query));
 }
 if(e.target.id==='uExamples')chatTests=e.target.value;
 if(e.target.id==='uRepair')repairChat=e.target.checked;
 if(e.target.id==='uSplit')splitChat=e.target.checked;
 if(['goal','publicQuery','examples','workflow'].includes(e.target.id)&&$('#proposals'))$('#proposals').innerHTML='';
 if(e.target.id==='searchRuns'){
  let found=0;
  document.querySelectorAll('main .tile').forEach(el=>{
   el.hidden=!el.textContent.toLowerCase().includes(e.target.value.toLowerCase().trim());
   if(!el.hidden)found++;
  });
  $('#matches').textContent=found+' matches';
 }});
document.addEventListener('keydown',e=>{
 if(e.target.id==='ask'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('[data-act=ask]')?.click();return;}
 if(e.key==='Escape'&&$('#guide9'))$('#guide9').hidden=true;
 if(e.key==='Escape'&&$('#chatOptions'))$('#chatOptions').open=false;
 if(e.key==='Escape')document.body.classList.remove('open');
 if(e.target.id==='prompt'&&(e.ctrlKey||e.metaKey)&&e.key==='Enter')$('[data-act=submit]').click();
 if(e.target.id==='kgSearch'&&e.key==='Enter')return kgAction('kgApply');
 if(['node','kgNode'].includes(e.target.dataset.act)&&['Enter',' '].includes(e.key)){e.preventDefault();button(e.target);}
});
document.addEventListener('change',async e=>{
 const el=e.target;
 try{
  if(el.id==='mode'){
   mode='plan';
   if(el.value==='flows'){flowText=draft;return show('Workflows');}
   if(el.value==='agent'){await show('Agent');$('#goal').value=draft;return;}
   if(el.value==='chat'){await show('Chat');if(draft&&!$('#ask').value){$('#ask').value=draft;growChat();unsent.set(thread,draft);draft='';}return;}
   return show('Home');
  }
  if(el.classList?.contains('flowSource')){$('#wfCheck').checked=false;
   if(flowPlan.intelligence){$('#wfRisk').checked=false;$('#wfRiskLabel').hidden=!flowPlan.needs_review&&!flowPlan.stages.some(s=>s.options&&Number($('#src'+s.id).value)!==0);}if(el.id.startsWith('src'))suggestBackup(flowPlan.stages[Number(el.id.slice(3))-1]);bindSources();return;}
  if(el.id==='guideFile'){if(!el.value){selected9='';$('#guideTarget')?.remove();return;}return openGuide(domain9,el.value);}
  if(el.id==='resource')return choices();
  if(el.id==='source'){sample=el.value==='sample';filter='';ref='';return show(page);}
  if(el.id==='kgRecord')return kgAction('kgPick',el.value);
  if(['kgdomain','kgstatus','kgkind'].includes(el.id))return kgAction('kgApply');
  if(el.id==='domain'){filter=el.value;return show('Graph');}
  if(el.id==='incident'){ref=el.value;return show('Graph');}
  if(el.id==='upload'&&el.files.length){
   const f=el.files[0];el.value='';
   if(f.size>5000000)throw Error('Choose a file up to 5 MB.');
   const bytes=new Uint8Array(await f.arrayBuffer());let raw='';
   for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384));
   await api('upload',{name:f.name,content:btoa(raw)});
   toast(f.name+' imported');
   if(page==='Chat'){
    $('#assistReview').innerHTML='';reviewKey='';
    const n=/\.csv$/i.test(f.name)?0:/\.py$/i.test(f.name)?1:/bill|invoice|\.json$/i.test(f.name)?3:2;
    return openGuide(n,f.name);
   }
   if(page==='Workflows'){$('#wfReview').innerHTML='';return;}
   if(page==='Agent'){$('#proposals').innerHTML='';return;}
   if(page==='Files')return show('Files');
   mode='plan';draft=draft?draft+' '+f.name:promptFor(f.name);return show('Home');
  }
 }catch(err){toast(err.message);}
});
async function init(){
 health();await poll();if(history.state?.studio)await restorePage(history.state);else await show(pending()?'Monitor':'Home');
 setInterval(()=>{if(!document.hidden&&run.thread&&run.busy)poll();},100);
 setInterval(()=>{if(!document.hidden)poll();},850);
 setInterval(()=>{if(!document.hidden)health();},30000);
}
init();
