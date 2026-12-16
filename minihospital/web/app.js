const $ = id => document.getElementById(id);
let scenarios = [], session = null, current = null, mode = 'regla', busy = false;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ICONS = {cardiaca:'CAR', pulmonar:'PUL', trauma:'TRA', sepsis:'SEP', leve:'LEV', corazon:'CAR', pulmon:'PUL'};
const icon = p => ICONS[p.condition_key] || ICONS[p.icon] || '●';
const STATUS_LABEL = {critical:'CRÍTICO', stable:'ESTABLE', deteriorating:'EN OBSERVACIÓN'};
async function api(path, payload) { const r = await fetch(path, payload ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)} : {}); const d = await r.json(); if (!r.ok) throw Error(d.error || 'Error de conexión'); return d; }
function scenarioInfo(){const s=scenarios.find(x=>x.name===$('scenario').value); if(!s)return; $('scenario-info').innerHTML=`<strong>${s.beds} camas</strong> &nbsp;·&nbsp; <strong>${s.doctors} médicos</strong><br>${s.arrivals} llegadas por turno · ${s.turns} turnos${s.events.length?`<br>Eventos: ${esc(s.events.join(', '))}`:''}`;}
function bump(el){el.classList.remove('bump');void el.offsetWidth;el.classList.add('bump')}
function setStat(el,html){const prev=el.textContent;el.innerHTML=html;if(el.textContent!==prev)bump(el)}
function stats(score, state){setStat($('saved'),score.saved);setStat($('deceased'),score.deceased);setStat($('wait'),`${score.avg_wait_to_treatment} <em>t</em>`);setStat($('occupancy'),`${Math.round(state.occupancy*100)}<em>%</em>`);}
let prevState=null, replaying=false;
function logEntry(txt,cls){const log=$('log');const row=document.createElement('div');row.className='log-row '+(cls||'');row.innerHTML=txt;log.prepend(row);while(log.children.length>80)log.removeChild(log.lastChild);}
function narrate(s,events){
  // Compara el estado anterior con el actual y narra los cambios del turno.
  if(events&&events.length)logEntry(`<b>Turno ${s.turn}</b> · <span class="log-ev">${esc(events.join(' · '))}</span>`,'ev');
  const now=Object.fromEntries(s.patients.map(p=>[p.id,p]));
  if(!prevState){prevState=now;return;}
  for(const id in now){
    const p=now[id],a=prevState[id];
    if(!a){logEntry(`Llega <b>${esc(id)}</b> · ${esc(p.condition_name)} (ESI ${p.esi})`,'arrive');continue;}
    if(a.status!=='treatment'&&p.status==='treatment')logEntry(`<b>${esc(id)}</b> ingresa en cama`,'admit');
    if(a.status!=='discharged'&&p.status==='discharged')logEntry(`<b>${esc(id)}</b> recibe el alta`,'save');
    if(a.status!=='deceased'&&p.status==='deceased')logEntry(`<b>${esc(id)}</b> fallece`,'death');
    if(!a.in_crisis&&p.in_crisis)logEntry(`<b>${esc(id)}</b> entra en crisis`,'crisis');
    if(!a.diagnosed&&p.diagnosed)logEntry(`<b>${esc(id)}</b> diagnosticado`,'dx');
    if(!a.test_pending&&p.test_pending)logEntry(`Prueba solicitada para <b>${esc(id)}</b>`,'test');
  }
  prevState=now;
}
// ---- Escena animada (anime.js) ----
const COND_CLASS={cardiaca:'c-cardiaca',pulmonar:'c-pulmonar',trauma:'c-trauma',sepsis:'c-sepsis',leve:'c-leve',corazon:'c-cardiaca',pulmon:'c-pulmonar'};
const COND_SHORT={cardiaca:'CAR',pulmonar:'PUL',trauma:'TRA',sepsis:'SEP',leve:'LEV'};
let figs={};  // id -> elemento DOM de la figura
function personSVG(){return '<svg viewBox="0 0 24 34" width="22" height="31"><circle cx="12" cy="7" r="6"/><path d="M12 13c-5 0-8 4-8 10v8h16v-8c0-6-3-10-8-10z"/></svg>';}
function makeFig(p){
  const el=document.createElement('div');
  el.className='fig '+(COND_CLASS[p.condition_key]||'c-leve')+' st-'+p.clinical_status;
  el.dataset.id=p.id;
  el.innerHTML=personSVG()+`<span class="fig-tag">${COND_SHORT[p.condition_key]||'·'}</span><span class="fig-id">${esc(p.id)}</span>`;
  return el;
}
function syncFig(el,p){
  el.className='fig '+(COND_CLASS[p.condition_key]||'c-leve')+' st-'+p.clinical_status+(p.in_crisis?' in-crisis':'')+(p.diagnosed?' dx':'')+(p.test_pending?' testing':'');
}
function renderScene(s){
  const patients=Object.fromEntries(s.patients.map(p=>[p.id,p]));
  // Camas: casillas fijas
  const bedsEl=$('beds');
  if(bedsEl.children.length!==s.total_beds){
    bedsEl.innerHTML=Array.from({length:s.total_beds},(_,i)=>`<div class="box" data-bed="${i}"><span class="box-label">BOX ${i+1}</span><div class="box-slot" data-bed="${i}"></div></div>`).join('');
  }
  $('bed-count').textContent=`${s.in_treatment_ids.length} / ${s.total_beds}`;
  $('waiting-count').textContent=s.waiting_ids.length;
  // Conjunto actual de ids visibles (en espera o en cama)
  const visibles=new Set([...s.waiting_ids,...s.in_treatment_ids]);
  // Crear figuras nuevas (llegada)
  for(const id of visibles){
    if(!figs[id]){
      const el=makeFig(patients[id]);
      figs[id]=el;
      $('waiting-floor').appendChild(el);
      if(window.anime)anime({targets:el,opacity:[0,1],translateY:[-24,0],scale:[.6,1],duration:420,easing:'easeOutBack'});
    } else syncFig(figs[id],patients[id]);
  }
  // Mover a cama las que estan en tratamiento
  s.in_treatment_ids.forEach((id,i)=>{
    const el=figs[id];if(!el)return;
    const slot=$('beds').querySelector(`.box-slot[data-bed="${i}"]`);
    if(slot && el.parentElement!==slot){moveFig(el,slot);}
    const box=$('beds').querySelector(`.box[data-bed="${i}"]`);
    if(box)box.classList.add('occupied');
  });
  // Marcar camas libres
  $('beds').querySelectorAll('.box').forEach((b,i)=>{if(i>=s.in_treatment_ids.length)b.classList.remove('occupied');});
  // Las que siguen en espera, asegurarse que estan en la sala
  s.waiting_ids.forEach(id=>{const el=figs[id];if(el && el.parentElement!==$('waiting-floor'))moveFig(el,$('waiting-floor'));});
  // Salidas: figuras que ya no estan visibles (alta o fallecimiento)
  for(const id in figs){
    if(!visibles.has(id)){
      const p=patients[id];const el=figs[id];delete figs[id];
      exitFig(el,p?p.status:'discharged');
    }
  }
}
function moveFig(el,dest){
  if(!window.anime){dest.appendChild(el);return;}
  const a=el.getBoundingClientRect();
  dest.appendChild(el);
  const b=el.getBoundingClientRect();
  const dx=a.left-b.left, dy=a.top-b.top;
  anime({targets:el,translateX:[dx,0],translateY:[dy,0],duration:600,easing:'easeInOutQuad'});
}
function exitFig(el,status){
  if(!window.anime){el.remove();return;}
  if(status==='deceased'){
    el.classList.add('deceased');
    anime({targets:el,opacity:[1,.25],filter:['grayscale(0)','grayscale(1)'],translateY:[0,10],rotate:[0,8],duration:700,easing:'easeInQuad',complete:()=>el.remove()});
  } else {
    el.classList.add('saved');
    anime({targets:el,opacity:[1,0],translateX:[0,70],scale:[1,.7],duration:650,easing:'easeInQuad',complete:()=>el.remove()});
  }
}
function renderResources(res){
  if(!res)return;
  const dot=(n,tot,label,down)=>{
    let cells='';for(let i=0;i<tot;i++)cells+=`<i class="rc ${i<n?'busy':''}"></i>`;
    return `<div class="resgroup ${down?'down':''}"><span class="resname">${label}</span><div class="rcells">${cells||'<i class="rc"></i>'}</div>${down?'<span class="resdown">fuera de servicio</span>':''}</div>`;
  };
  $('resources-stage').innerHTML=
    dot(res.doctors_busy,res.doctors_total,'Médicos')+
    dot(res.beds_busy,res.beds_total,'Camas')+
    dot(res.machines_busy,res.machines_total,'Diagnóstico',res.machines_down);
}
function render(v){current=v;const s=v.state, human=mode==='humano'; $('turn').innerHTML=`${String(s.turn).padStart(2,'0')} <small>/ ${s.total_turns}</small>`; $('progress-fill').style.width=`${(s.turn-1)/s.total_turns*100}%`; stats(v.score,s);
  renderScene(s);
  renderResources(s.resources);
  let patients=Object.fromEntries(s.patients.map(p=>[p.id,p]));
  let waiting=s.waiting_ids.map(id=>patients[id]);
  $('capacity').textContent=`${v.free} camas libres · ${v.test_slots} pruebas disponibles`;
  $('events').hidden=!v.events.length;$('events').textContent=`${v.events.join(' · ')}`;
  $('queue').innerHTML=waiting.length?waiting.map(p=>patientCard(p,(v.briefings&&v.briefings[p.id])||briefingFromPatient(p),human)).join(''):'<div class="empty-queue">No hay pacientes esperando en este turno.</div>';
  $('hint').textContent=replaying?'Reproduciendo partida guardada…':(human?'Selecciona ingresos y pruebas para este turno.':'El agente decidirá a quién atender.');
  $('status').textContent=replaying?'REPETICIÓN':'GUARDIA ACTIVA';$('next').disabled=replaying;}
// En el replay no hay briefings; reconstruimos lo mínimo desde el paciente.
function briefingFromPatient(p){return {condition_name:p.condition_name,symptom:p.symptom,esi:p.esi,signs:p.signs||[],turns_to_death_estimate:p.turns_to_death};}
function resetScene(){figs={};$('waiting-floor').innerHTML='';$('beds').innerHTML='';$('resources-stage').innerHTML='';}
function patientCard(p,b,human){
  const estado=STATUS_LABEL[p.clinical_status]||p.clinical_status;
  const signos=(b.signs&&b.signs.length)?`<div class="signs">${b.signs.map(s=>`<span class="sign">${esc(s)}</span>`).join('')}</div>`:'';
  const acciones=(human&&!replaying)?`<div class="patient-actions"><label><input type="checkbox" data-kind="admit" value="${esc(p.id)}"> Ingresar</label><label><input type="checkbox" data-kind="tests" value="${esc(p.id)}" ${p.test_pending||p.diagnosed?'disabled':''}> Prueba</label></div>`:'';
  const vida=(b.turns_to_death_estimate!=null)?`<span class="chip">${b.turns_to_death_estimate} t de vida</span>`:'';
  const dx=p.diagnosed?'<span class="chip chip-ok">diagnosticado</span>':(p.test_pending?'<span class="chip">prueba en curso</span>':'');
  return `<div class="patient status-${p.clinical_status}">
    <div class="patient-top">
      <span class="avatar">${icon(p)}</span>
      <div class="patient-id"><b>${esc(p.id)} · ${esc(b.condition_name)}</b><small>${esc(b.symptom)}</small></div>
      <span class="tag ${p.clinical_status==='critical'?'critical':''}">ESI ${b.esi}<i>${estado}</i></span>
    </div>
    <div class="patient-meta"><span class="chip">${p.turns_waiting} t esperando</span>${vida}${dx}</div>
    ${signos}
    ${acciones}
  </div>`;
}
$('scenario').addEventListener('change',scenarioInfo);
$('agent').addEventListener('change',()=>{const auto=$('agent').value!=='humano';$('auto-wrap').hidden=!auto;$('speed').hidden=!auto;});
$('start').addEventListener('click',async()=>{if(busy)return;try{busy=true;$('start').disabled=true;mode=$('agent').value;stopAuto();replaying=false;const d=await api('/api/start',{scenario:$('scenario').value,agent:mode,seed:$('seed').value,label:$('label').value});session=d.session;prevState=null;resetScene();$('log').innerHTML='';$('log').hidden=false;$('log-head').hidden=false;logEntry('<b>Comienza la guardia</b> · escenario '+esc($('scenario').value),'ev');render(d.view);narrate(d.view.state,d.view.events);const auto=mode!=='humano';$('auto-wrap').hidden=!auto;$('speed').hidden=!auto;}catch(e){alert(e.message)}finally{busy=false;$('start').disabled=false}});

let autoTimer=null;
function stopAuto(){if(autoTimer){clearTimeout(autoTimer);autoTimer=null;}if($('auto'))$('auto').checked=false;}
function scheduleAuto(){if(autoTimer)clearTimeout(autoTimer);if(!session||!$('auto').checked)return;autoTimer=setTimeout(()=>{doStep().then(()=>{if(session&&$('auto').checked)scheduleAuto();})},parseInt($('speed').value,10));}
$('auto')&&$('auto').addEventListener('change',()=>{if($('auto').checked)scheduleAuto();else stopAuto();});

async function doStep(){
  if(busy||!session)return;
  let chosen=kind=>[...document.querySelectorAll(`input[data-kind="${kind}"]:checked`)].map(x=>x.value);
  let admit=chosen('admit'),tests=chosen('tests');
  if(admit.length>current.free||tests.length>current.test_slots){alert(`Puedes ingresar hasta ${current.free} pacientes y solicitar hasta ${current.test_slots} pruebas.`);return}
  try{busy=true;$('next').disabled=true;const d=await api('/api/step',{session,admit,tests});
    if(!d.done){render(d.view);narrate(d.view.state,d.view.events);}
    else{narrate(d.snapshot.state,d.snapshot.events);stopAuto();session=null;stats(d.score,d.snapshot.state);$('turn').innerHTML=`${d.snapshot.turn} <small>/ ${d.snapshot.state.total_turns}</small>`;$('progress-fill').style.width='100%';$('status').textContent='FINALIZADA';$('hint').textContent=`Guardia terminada · Puntaje ${d.score.composite_score}/100 · Saturación media ${Math.round(d.score.avg_occupancy*100)}%`;logEntry(`<b>Fin de la guardia</b> · puntaje ${d.score.composite_score}/100 · salvados ${d.score.saved}, fallecidos ${d.score.deceased}`,'ev');renderFinal(d.snapshot.state);loadHistory();}
  }catch(e){alert(e.message);$('next').disabled=false}finally{busy=false}
}
$('next').addEventListener('click',()=>{stopAuto();doStep();});
function renderFinal(s){renderScene(s);renderResources(s.resources);$('queue').innerHTML=`<div class="empty-queue">Fin de la guardia · ${s.waiting_ids.length} pacientes en espera y ${s.in_treatment_ids.length} en tratamiento al cierre.</div>`;$('capacity').textContent='Guardia finalizada';$('events').hidden=true;}
let historyCache=[];
function fmtPct(x){return Math.round((x||0)*100)+'%'}
async function loadHistory(){try{historyCache=await api('/api/history');renderHistory();}catch(e){$('history').innerHTML=`<div class="empty-queue">${esc(e.message)}</div>`}}
function renderHistory(){
  let rows=historyCache.slice().reverse();
  const filtro=$('history-filter').value;
  if(filtro)rows=rows.filter(e=>e.scenario===filtro);
  // rellenar opciones de filtro
  const escenarios=[...new Set(historyCache.map(e=>e.scenario))].sort();
  const actual=$('history-filter').value;
  $('history-filter').innerHTML='<option value="">Todos los escenarios</option>'+escenarios.map(s=>`<option value="${esc(s)}" ${s===actual?'selected':''}>${esc(s)}</option>`).join('');
  $('history-count').textContent=rows.length;
  if(!rows.length){$('history').innerHTML='<div class="empty-queue">Aún no hay partidas que mostrar.</div>';return}
  $('history').innerHTML=`<table><thead><tr><th>Jugador</th><th>Escenario</th><th>Semilla</th><th>Salvados</th><th>Fallec.</th><th>Puntaje</th><th>Fecha</th><th></th></tr></thead><tbody>${rows.map(e=>{const s=e.score;return `<tr class="hist-row" data-id="${e.id}"><td><b>${esc(e.label)}</b><small class="agent-sub">${esc(e.agent)}</small></td><td>${esc(e.scenario)}</td><td>${e.seed}</td><td>${s.saved}</td><td>${s.deceased}</td><td><b class="score-cell">${s.composite_score}</b></td><td class="hist-date">${esc(e.played_at)}</td><td><button class="ghost replay-btn" data-id="${e.id}">▶ Repetir</button></td></tr>`}).join('')}</tbody></table><div id="hist-detail" class="hist-detail" hidden></div>`;
  document.querySelectorAll('.hist-row').forEach(tr=>tr.addEventListener('click',e=>{if(e.target.classList.contains('replay-btn'))return;showDetail(tr.dataset.id)}));
  document.querySelectorAll('.replay-btn').forEach(b=>b.addEventListener('click',e=>{e.stopPropagation();playReplay(b.dataset.id)}));
}
async function playReplay(id){
  let data;
  try{data=await api('/api/replay?id='+encodeURIComponent(id));}catch(e){alert('Esta partida no tiene repetición guardada.');return}
  const turns=data.turns||[];
  if(!turns.length){alert('Esta partida no tiene repetición guardada.');return}
  const e=historyCache.find(x=>String(x.id)===String(id));
  // cambiar a la pestaña Hospital
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.querySelectorAll('.tab-panel').forEach(p=>p.classList.remove('active'));
  document.querySelector('.tab[data-tab="hospital"]').classList.add('active');
  $('tab-hospital').classList.add('active');
  stopAuto();session=null;replaying=true;mode='replay';prevState=null;resetScene();
  $('log').innerHTML='';$('log').hidden=false;$('log-head').hidden=false;$('auto-wrap').hidden=true;$('speed').hidden=true;
  logEntry(`<b>Repetición</b> · ${esc(e?e.label:id)} · ${esc(e?e.scenario:'')}`,'ev');
  const speed=900;let i=0;
  function play(){
    if(i>=turns.length){replaying=false;$('status').textContent='FIN REPETICIÓN';$('hint').textContent='Repetición terminada.';logEntry('<b>Fin de la repetición</b>','ev');return;}
    const snap=turns[i++];const st=snap.state;
    // adaptar snapshot (tiene state y events) al formato que espera render
    render({state:st,free:st.free_beds,test_slots:0,events:snap.events||[],briefings:snap.briefings||{}});
    narrate(st,snap.events);
    $('status').textContent='REPETICIÓN '+st.turn+'/'+st.total_turns;
    setTimeout(play,speed);
  }
  play();
}
function showDetail(id){
  const e=historyCache.find(x=>String(x.id)===String(id));if(!e)return;const s=e.score;
  const kv=(k,v)=>`<div class="kv"><span>${k}</span><b>${v}</b></div>`;
  $('hist-detail').hidden=false;
  $('hist-detail').innerHTML=`<div class="detail-head">Partida de <b>${esc(e.label)}</b> · ${esc(e.scenario)} · semilla ${e.seed}</div><div class="detail-grid">${kv('Puntaje',s.composite_score+'/100')}${kv('Salvados',s.saved)}${kv('Fallecidos',s.deceased)}${kv('Supervivencia',fmtPct(s.survival_rate))}${kv('Espera media',s.avg_wait_to_treatment+' t')}${kv('Estancia media',(s.avg_length_of_stay??'-')+' t')}${kv('Throughput',(s.throughput??'-')+' /t')}${kv('Sat. pico',fmtPct(s.peak_occupancy))}${kv('Sat. media',fmtPct(s.avg_occupancy))}${kv('Uso diag.',fmtPct(s.diagnostic_utilization))}</div>`;
  $('hist-detail').scrollIntoView({behavior:'smooth',block:'nearest'});
}
async function loadBenchmark(){try{const b=await api('/api/benchmark');renderBenchmark(b);}catch(e){$('bench-table').innerHTML=`<div class="empty-queue">${esc(e.message)}</div>`}}
function renderBenchmark(b){
  const t=b.totals;
  $('bench-kpis').innerHTML=`<div class="kpi"><small>PARTIDAS</small><b>${t.games}</b></div><div class="kpi"><small>JUGADORES</small><b>${t.players}</b></div><div class="kpi"><small>MEJOR JUGADOR</small><b>${esc(t.best_player||'—')}</b></div><div class="kpi accent"><small>MEJOR PUNTAJE MEDIO</small><b>${t.best_score||0}</b></div>`;
  if(!b.players.length){$('bench-chart').innerHTML='';$('bench-table').innerHTML='<div class="empty-queue">Aún no hay datos. Juega varias guardias con distintas etiquetas para comparar.</div>';$('bench-scenario').innerHTML='';return}
  // grafica de barras (score medio por jugador)
  const max=Math.max(...b.players.map(p=>p.score.avg),1);
  $('bench-chart').innerHTML=b.players.map(p=>`<div class="barrow"><span class="barlabel" title="${esc(p.label)}">${esc(p.label)}</span><span class="bartrack"><span class="barfill" style="width:${Math.round(p.score.avg/max*100)}%"></span></span><span class="barval">${p.score.avg}</span></div>`).join('');
  // tabla agregada
  $('bench-table').innerHTML=`<table><thead><tr><th>Jugador</th><th>Partidas</th><th>Puntaje medio</th><th>Mejor</th><th>Salvados</th><th>Superv.</th><th>Espera</th><th>Sat.</th></tr></thead><tbody>${b.players.map((p,i)=>`<tr><td><b>${i===0?'1º ':''}${esc(p.label)}</b><small class="agent-sub">${esc(p.agents.join(', '))}</small></td><td>${p.games}</td><td><b class="score-cell">${p.score.avg}</b></td><td>${p.score.max}</td><td>${p.saved.avg}</td><td>${p.survival.avg}%</td><td>${p.wait.avg} t</td><td>${p.occupancy.avg}%</td></tr>`).join('')}</tbody></table>`;
  // desglose por escenario
  const labels=b.players.map(p=>p.label);
  const escs=Object.keys(b.by_scenario).sort();
  $('bench-scenario').innerHTML=escs.length?`<table><thead><tr><th>Escenario</th>${labels.map(l=>`<th>${esc(l)}</th>`).join('')}</tr></thead><tbody>${escs.map(sc=>`<tr><td><b>${esc(sc)}</b></td>${labels.map(l=>{const v=b.by_scenario[sc][l];return `<td>${v!=null?v:'·'}</td>`}).join('')}</tr>`).join('')}</tbody></table>`:'';
}
// --- Pestañas ---
document.querySelectorAll('.tab').forEach(tab=>tab.addEventListener('click',()=>{
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.querySelectorAll('.tab-panel').forEach(p=>p.classList.remove('active'));
  tab.classList.add('active');
  const panel=$('tab-'+tab.dataset.tab);panel.classList.add('active');
  if(tab.dataset.tab==='history')loadHistory();
  if(tab.dataset.tab==='benchmark')loadBenchmark();
}));
$('history-refresh').addEventListener('click',loadHistory);
$('history-filter').addEventListener('change',renderHistory);
$('history-clear').addEventListener('click',async()=>{if(!confirm('¿Vaciar el historial de jugadas?'))return;await api('/api/history/clear',{});loadHistory();loadBenchmark()});
$('bench-refresh').addEventListener('click',loadBenchmark);
api('/api/scenarios').then(data=>{scenarios=data;$('scenario').innerHTML=data.map(s=>`<option value="${esc(s.name)}">${esc(s.name.charAt(0).toUpperCase()+s.name.slice(1))}</option>`).join('');scenarioInfo()}).catch(e=>{$('hint').textContent=e.message});
