const $=id=>document.getElementById(id);const API_REQUEST_TIMEOUT_MS=12000;
async function fetchWithTimeout(url,options={},timeoutMs=API_REQUEST_TIMEOUT_MS){
 const controller=new AbortController();
 const timer=window.setTimeout(()=>controller.abort(),timeoutMs);
 try{return await fetch(url,{...options,signal:controller.signal});}
 catch(error){if(error&&error.name==='AbortError')throw new Error('API request timed out after '+Math.round(timeoutMs/1000)+' seconds');throw error;}
 finally{window.clearTimeout(timer);}
}
const MAX_CANDLE_AGE_SECONDS=Object.freeze({"1m":120,"15m":1080,"1h":3780,"4h":14580});const GATEIO_SYMBOL_SOURCE=Object.freeze({BTCUSDT:"BTC_USDT",ETHUSDT:"ETH_USDT",SOLUSDT:"SOL_USDT"});const ALLOWED_GATEIO_READERS=new Set(["global_market_data_reader_v1","native_ohlcv_gateio_v1"]);let bars=[];let chart=null,candleSeries=null,emaLineSeries=null,vwapLineSeries=null;let emaOverlayData=[],vwapOverlayData=[];
if(window.LightweightCharts){chart=LightweightCharts.createChart($('chart'),{width:$('chart').clientWidth,height:$('chart').clientHeight,layout:{background:{type:'solid',color:'#121c2c'},textColor:'#91a2ba'},grid:{vertLines:{color:'#27364b'},horzLines:{color:'#27364b'}},rightPriceScale:{borderColor:'#27364b'},timeScale:{borderColor:'#27364b',timeVisible:true,secondsVisible:false},localization:{locale:'en-US'},crosshair:{vertLine:{color:'#526783'},horzLine:{color:'#526783'}}});candleSeries=chart.addSeries(LightweightCharts.CandlestickSeries,{upColor:'#36c98f',downColor:'#f16b75',borderVisible:false,wickUpColor:'#36c98f',wickDownColor:'#f16b75'});emaLineSeries=chart.addSeries(LightweightCharts.LineSeries,{color:'#f2bf58',lineWidth:2,title:'EMA 20',priceScaleId:'right',lastValueVisible:true,priceLineVisible:false,crosshairMarkerVisible:false});vwapLineSeries=chart.addSeries(LightweightCharts.LineSeries,{color:'#56c7d7',lineWidth:2,title:'VWAP 20',priceScaleId:'right',lastValueVisible:true,priceLineVisible:false,crosshairMarkerVisible:false});}
function applyChartIndicatorVisibility(){if(emaLineSeries)emaLineSeries.applyOptions({visible:$('showEma')?.checked===true});if(vwapLineSeries)vwapLineSeries.applyOptions({visible:$('showVwap')?.checked===true});}
function clearChartIndicatorSeries(){emaOverlayData=[];vwapOverlayData=[];if(emaLineSeries)emaLineSeries.setData([]);if(vwapLineSeries)vwapLineSeries.setData([]);}
window.addEventListener('resize',()=>{if(chart){const el=$('chart');chart.resize(Math.max(1,el.clientWidth),Math.max(1,el.clientHeight));}});
function draw(){if(!candleSeries){$('message').textContent='FAIL CLOSED · chart library did not load; check network/CDN policy';return}candleSeries.setData(bars.map(b=>({time:Math.floor(b.open_time/1000),open:Number(b.open),high:Number(b.high),low:Number(b.low),close:Number(b.close)})));if(bars.length)chart.timeScale().fitContent()}
function updateIndicators(j){
 const ids=['indicatorEma','indicatorVwap','indicatorAtr','indicatorVolatility','indicatorVolumeRatio','indicatorRegime'];
 const i=j?.indicators;
 const finite=v=>v!==null&&v!==undefined&&v!==''&&Number.isFinite(Number(v));
 const candleTimes=bars.map(b=>Math.floor(Number(b.open_time)/1000));
 const timesValid=candleTimes.length>0&&candleTimes.every((t,index)=>Number.isSafeInteger(t)&&t>0&&(index===0||t>candleTimes[index-1]));
 const parseSeries=(points,period)=>{
  if(!Number.isSafeInteger(period)||period<1||!Array.isArray(points))return null;
  const expected=candleTimes.slice(period-1);
  if(!expected.length||points.length!==expected.length)return null;
  const parsed=[];
  for(let index=0;index<points.length;index++){
   const point=points[index];
   if(!point||!Number.isSafeInteger(point.time)||point.time!==expected[index]||typeof point.value!=='number'||!Number.isFinite(point.value)||point.value<=0)return null;
   parsed.push({time:point.time,value:point.value});
  }
  return parsed;
 };
 const emaData=timesValid?parseSeries(i?.ema_series,Number(i?.ema_period)):null;
 const vwapData=timesValid?parseSeries(i?.vwap_series,Number(i?.vwap_period)):null;
 const closeEnough=(a,b)=>Math.abs(a-b)<=Math.max(1e-10,Math.abs(b)*1e-12);
 const valid=!!i&&i.status==='READY'&&i.series_schema==='hes_native_ohlcv_indicator_series_v1'&&i.source==='gateio_public_spot'&&ALLOWED_GATEIO_READERS.has(i.source_reader)&&i.source_reader===j.source_reader&&i.venue===j.venue&&i.product===j.product&&i.symbol===j.symbol&&i.interval===j.interval&&i.input_batch_sha256===j.input_batch_sha256&&i.feature_batch_sha256===j.input_batch_sha256&&i.quality_passed===true&&i.decision_ready===true&&i.execution_enabled===false&&i.orders_placed===false&&finite(i.ema)&&Number(i.ema)>0&&finite(i.vwap)&&Number(i.vwap)>0&&emaData!==null&&vwapData!==null&&emaLineSeries&&vwapLineSeries&&closeEnough(emaData[emaData.length-1].value,Number(i.ema))&&closeEnough(vwapData[vwapData.length-1].value,Number(i.vwap));
 if(!valid){ids.forEach(id=>$(id).textContent='—');clearChartIndicatorSeries();$('indicatorStatus').textContent='GATED · '+(i?.reason||'INDICATOR_EVIDENCE_UNAVAILABLE')+' · no stale or mismatched values shown';$('chartIndicatorStatus').textContent='GATED · no provenance-bound indicator overlays shown';return;}
 const number=(v,d=2)=>finite(v)?Number(v).toLocaleString(undefined,{maximumFractionDigits:d}):'—';
 $('indicatorEma').textContent=number(i.ema,4);
 $('indicatorVwap').textContent=number(i.vwap,4);
 $('indicatorAtr').textContent=number(i.average_true_range,4);
 $('indicatorVolatility').textContent=finite(i.realized_volatility)?(Number(i.realized_volatility)*100).toFixed(2)+'%':'—';
 $('indicatorVolumeRatio').textContent=finite(i.volume_ratio)?Number(i.volume_ratio).toFixed(2)+'×':'—';
 $('indicatorRegime').textContent=String(i.regime||'UNKNOWN').toUpperCase();
 emaOverlayData=emaData;vwapOverlayData=vwapData;
 emaLineSeries.setData(emaOverlayData);vwapLineSeries.setData(vwapOverlayData);applyChartIndicatorVisibility();
 $('indicatorStatus').textContent='READY · EMA'+i.ema_period+' / VWAP'+i.vwap_period+' · same validated '+i.interval+' batch · SHA-256 '+i.input_batch_sha256.slice(0,16)+'… · descriptive only';
 $('chartIndicatorStatus').textContent='READY · EMA'+i.ema_period+' / VWAP'+i.vwap_period+' · exact selected Gate.io candle batch · descriptive only';
}
async function refresh(){const btn=$('refresh');btn.disabled=true;$('message').textContent='Fetching and validating closed reference candles…';try{const q=new URLSearchParams({symbol:$('symbol').value,interval:$('interval').value}),r=await fetchWithTimeout('/api/candles?'+q,{cache:'no-store'}),j=await r.json();if(!r.ok)throw Error(j.reason_code||j.error||'Market data unavailable');if(j.status!=='ok')throw Error(j.status==='gaps_present'?'Persisted candle gaps detected':'Market data status is not OK');const selectedSymbol=$('symbol').value;if(j.source!=='gateio_public_spot'||!ALLOWED_GATEIO_READERS.has(j.source_reader)||j.venue!=='gateio'||j.product!=='spot'||j.symbol!==selectedSymbol||j.source_symbol!==GATEIO_SYMBOL_SOURCE[selectedSymbol]||j.symbol_mapping_verified!==true||typeof j.input_batch_sha256!=='string'||!/^[a-f0-9]{64}$/.test(j.input_batch_sha256))throw Error('Canonical Gate.io candle provenance is not verified');if(j.execution_enabled!==false||j.orders_placed!==false)throw Error('Read-only dashboard safety contract violated');if(!Array.isArray(j.gaps)||j.gaps.length!==0)throw Error('Persisted candle gaps detected');const maxAgeSeconds=MAX_CANDLE_AGE_SECONDS[$('interval').value];if(j.interval!==$('interval').value)throw Error('Candle interval mismatch');if(!Number.isFinite(j.latest_age_seconds)||!Number.isFinite(maxAgeSeconds)||j.latest_age_seconds<0||j.latest_age_seconds>maxAgeSeconds)throw Error('Stale candle batch: '+(Number.isFinite(j.latest_age_seconds)?j.latest_age_seconds.toFixed(1):'unknown')+'s > '+maxAgeSeconds+'s');if(!Array.isArray(j.candles)||!j.candles.length)throw Error('No closed candles returned');bars=j.candles;updateIndicators(j);const b=bars[bars.length-1];$('price').textContent=Number(b.close).toLocaleString(undefined,{maximumFractionDigits:8});$('stamp').textContent=new Date(b.close_time).toISOString().replace('T',' ').replace('.000Z',' UTC');$('volume').textContent=b.volume;$('count').textContent=String(bars.length);$('source').textContent='Source: '+j.source+' · '+j.product+' · '+j.symbol;$('message').textContent='VALIDATED · '+(j.feature_ready?'FEATURES READY':'FEATURES GATED: '+j.feature_reason)+' · stream '+j.stream_status+(j.stream_reason?' ('+j.stream_reason+')':'')+' · latest age '+j.latest_age_seconds.toFixed(1)+'s · volume unchanged';draw()}catch(e){bars=[];updateIndicators(null);draw();['price','stamp','volume','count'].forEach(k=>$(k).textContent='—');$('message').textContent='FAIL CLOSED · '+e.message}finally{btn.disabled=false}}
async function refreshJournal(){const status=$('journalStatus'),rows=$('journalRows');status.textContent='Verifying immutable decision journal…';rows.replaceChildren();try{const r=await fetchWithTimeout('/api/journal?limit=200',{cache:'no-store'}),j=await r.json();if(!r.ok)throw Error(j.error||'Journal unavailable');if(j.status==='NOT_CONFIGURED'){status.textContent='NOT CONFIGURED · Set HES_FORWARD_LEARNING_DECISION_JOURNAL to an explicit durable path. No entries are invented.';return}if(j.status==='EMPTY'){status.textContent='VERIFIED · Journal is empty.';return}status.textContent='VERIFIED · '+String(j.decision_count??j.events.length)+' decision events / '+String(j.count)+' total journal records · latest decisions plus full matured 24h cohort · execution OFF';const vs=j.verification_summary||{},vc=vs.states||{};$('journalMaturedCount').textContent=String(vs.matured_events??0);$('journalCorrectCount').textContent=String(vc.CORRECT??0);$('journalPotentialCount').textContent=String(vc.POTENTIAL_ONLY??0);$('journalIncorrectCount').textContent=String(vc.INCORRECT??0);const merged=new Map();for(const e of [...(j.events||[]),...(j.matured_verification_events||[])])merged.set(e.event_id,e);const displayEvents=[...merged.values()].sort((a,b)=>String(b.observed_at).localeCompare(String(a.observed_at)));for(const e of displayEvents){const tr=document.createElement('tr');const family=e.strategy_family_id?(e.strategy_family_id+' · '+(e.strategy_family_activation_state||'state unknown')):'—';for(const value of [e.observed_at.replace('T',' ').replace('+00:00',' UTC'),e.symbol+' / '+e.timeframe,(e.decision+(e.decision_origin?' · '+e.decision_origin:'')),family,e.rejected_at+(e.reason_codes.length?': '+e.reason_codes.join(', '):''),e.realized_outcome]){const td=document.createElement('td');td.textContent=value;tr.appendChild(td)}const verification=e.decision_verification||{state:'UNKNOWN',icon:'—',label:'UNKNOWN',reason:'VERIFICATION_UNAVAILABLE'};const verifyCell=document.createElement('td'),verifyMark=document.createElement('span');verifyMark.className='decision-verification decision-verification-'+String(verification.state||'unknown').toLowerCase();verifyMark.textContent=String(verification.icon||'—')+' '+String(verification.label||verification.state||'UNKNOWN');verifyMark.title=String(verification.reason||'')+' · missed profit: '+String(verification.missed_profit||'UNKNOWN')+' · horizon: '+String(verification.horizon||'24h');verifyCell.appendChild(verifyMark);tr.appendChild(verifyCell);const impact=e.decision_verification?.financial_impact||{},impactCell=document.createElement('td'),impactText=document.createElement('span');impactText.className='journal-financial-impact';const pct=Number.isFinite(impact.return_pct)?((impact.return_pct>0?'+':'')+Number(impact.return_pct).toFixed(3)+'%'):'—';const rMultiple=Number.isFinite(impact.r_multiple)?(' · '+(impact.r_multiple>0?'+':'')+Number(impact.r_multiple).toFixed(2)+'R'):'';if(e.decision_verification?.state==='POTENTIAL_ONLY'&&impact.kind==='POTENTIAL_MISSED_PROFIT'){impactText.textContent='حرکت قیمتی بالقوه (غیرقطعی): '+pct+rMultiple+' · شمارش‌نشده';}else if(e.decision_verification?.state==='INCORRECT'&&impact.kind==='POTENTIAL_MISSED_PROFIT'){impactText.textContent='سود بالقوه ازدست‌رفته: '+pct+rMultiple+' · فرضی';}else if(impact.kind==='POTENTIAL_AVOIDED_LOSS'){impactText.textContent='زیان بالقوه اجتناب‌شده: '+pct+rMultiple+' · فرضی';}else if(impact.status==='PENDING'){impactText.textContent='در انتظار تکمیل داده';}else{impactText.textContent='قابل محاسبه/اثبات نیست';}impactText.title='USDT amount unavailable: no verified execution instrument and position sizing. Realized=false; excluded from performance.';impactCell.appendChild(impactText);tr.appendChild(impactCell);const evidence=document.createElement('td');evidence.textContent=e.event_sha256.slice(0,12)+'…';tr.appendChild(evidence);rows.appendChild(tr)}}catch(e){status.textContent='FAIL CLOSED · '+e.message+' · no journal rows shown';rows.replaceChildren()}}
$('refresh').addEventListener('click',refresh);$('symbol').addEventListener('change',()=>{refresh();refreshTechnicalIntelligence();});$('interval').addEventListener('change',refresh);$('journalRefresh').addEventListener('click',refreshJournal);$('showEma').addEventListener('change',applyChartIndicatorVisibility);$('showVwap').addEventListener('change',applyChartIndicatorVisibility);applyChartIndicatorVisibility();refresh();refreshJournal();setInterval(refresh,15000);setInterval(refreshJournal,30000);


let lastTechnicalPayload=null;
const TECH_GROUPS=[
 ["Trend",["ema_20","ema_50","ema_200","ema_fast_slope_pct","adx_14","plus_di_14","minus_di_14","supertrend_direction","aroon_up_25","aroon_down_25"]],
 ["Momentum",["rsi_14","macd_line","macd_signal","macd_histogram","stochastic_k","stochastic_d","williams_r_14","roc_10_pct","cci_20"]],
 ["Volatility",["atr_14","atr_pct","bollinger_mid","bollinger_upper","bollinger_lower","bollinger_width_pct","bollinger_percent_b","keltner_mid","keltner_upper","keltner_lower","donchian_upper_prior","donchian_lower_prior"]],
 ["Volume & Flow",["vwap_20","relative_volume_20","obv","obv_change_20","mfi_14","cmf_20"]],
 ["Regime",["choppiness_14","efficiency_ratio_20"]]
];
function renderTechnicalDetails(){
 const body=$("technicalIndicatorRows");body.replaceChildren();
 const tf=$("technicalTimeframe").value;const payload=lastTechnicalPayload?.timeframes?.[tf];
 if(!payload||payload.status!=="READ_ONLY_RESEARCH"){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=4;td.textContent="BLOCKED · no verified closed-candle indicator batch for "+tf;tr.appendChild(td);body.appendChild(tr);return;}
 const ind=payload.indicators||{};
 const profile=payload.regime_profile||{};$("technicalProfile").textContent="Regime-adaptive research profile · "+(profile.regime||"UNKNOWN")+" · primary: "+(profile.primary_indicators||[]).join(", ")+" · unavailable: "+(profile.unavailable_primary_indicators||[]).join(", ")+" · "+(profile.purpose||"");
 for(const [family,keys] of TECH_GROUPS)for(const key of keys){
  const v=ind[key];if(!v)continue;
  const tr=document.createElement("tr");
  for(const value of [family,key,v.value===null||v.value===undefined?"—":Number(v.value).toLocaleString(undefined,{maximumFractionDigits:6}),v.status+(v.reason?" · "+v.reason:"")]){
   const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td);
  }
  body.appendChild(tr);
 }
}
async function refreshTechnicalIntelligence(){
 const status=$("technicalStatus"),cards=$("technicalRegimeMetrics");
 try{
  const selectedSymbol=$("symbol").value,expectedSourceSymbol=GATEIO_SYMBOL_SOURCE[selectedSymbol];
  const r=await fetchWithTimeout("/api/technical-intelligence?symbol="+encodeURIComponent(selectedSymbol),{cache:"no-store"}),j=await r.json();
  if(!r.ok)throw Error(j.error||"Technical intelligence unavailable");
  if(j.source!=="gateio_public_spot"||!ALLOWED_GATEIO_READERS.has(j.source_reader)||j.symbol!==expectedSourceSymbol||j.canonical_symbol!==selectedSymbol||j.controls?.execution_enabled!==false||j.controls?.orders_placed!==false||j.controls?.decision_authority!==false)throw Error("Read-only provenance or safety contract failed");
  lastTechnicalPayload=j;status.textContent=j.status||"PARTIAL";$("technicalConsensus").textContent=j.regime_consensus||"UNKNOWN";$("technicalSafety").textContent="READ ONLY · NO ORDERS";
  cards.replaceChildren();
  for(const tf of ["4h","1h","15m","1m"]){
   const p=j.timeframes?.[tf]||{},m=p.regime||{},card=document.createElement("div");card.className="metric";
   const label=document.createElement("small"),role=j.timeframe_roles?.[tf];label.textContent=tf.toUpperCase()+(role?" · "+role.replaceAll("_"," "):" · DESCRIPTIVE ONLY");
   const value=document.createElement("strong");value.textContent=m.label||"BLOCKED";
   const detail=document.createElement("p");detail.className="muted";
   detail.textContent=p.status==="READ_ONLY_RESEARCH"?"Evidence share "+(m.evidence_confidence===null?"—":(Number(m.evidence_confidence)*100).toFixed(1)+"%")+" · "+p.candle_count+" closed bars":"No verified data · "+(p.reason||"blocked");
   card.append(label,value,detail);cards.appendChild(card);
  }
  const p15=j.timeframes?.["15m"]||{};$("technicalProvenance").textContent="Selected "+j.symbol+" / "+j.canonical_symbol+" · "+j.source_reader+" · "+j.timeframe_roles_status+" · 15m batch SHA-256 "+String(p15.input_sha256||"").slice(0,16)+"… · "+(j.failure_codes||[]).join(" · ");
  renderTechnicalDetails();
 }catch(e){
  lastTechnicalPayload=null;status.textContent="BLOCKED";$("technicalConsensus").textContent="UNKNOWN";$("technicalSafety").textContent="READ ONLY";
  cards.replaceChildren();$("technicalProvenance").textContent="FAIL CLOSED · "+e.message;
  renderTechnicalDetails();
 }
}
$("technicalRefresh").addEventListener("click",refreshTechnicalIntelligence);
$("technicalTimeframe").addEventListener("change",renderTechnicalDetails);
refreshTechnicalIntelligence();setInterval(refreshTechnicalIntelligence,30000);


async function refreshStrategyV2(){const status=$('v2Status');try{const r=await fetchWithTimeout('/api/strategy-v2',{cache:'no-store'});const j=await r.json();if(!r.ok)throw Error(j.reason||'Canonical V2 report unavailable');$('v2Decision').textContent=j.decision||'NO_TRADE';status.textContent=j.status||'BLOCKED';$('v2Regime').textContent=j.market_regime||'UNKNOWN';$('v2Version').textContent=j.agent_version||'—';$('v2Outcomes').textContent=String(j.wins??0)+' W / '+String(j.losses??0)+' L / '+String(j.timeouts??0)+' T';$('v2Journal').textContent=String(j.journal?.decision_count??0)+' decisions';const reasons=[...(j.latest_gate_evidence?.confirmation?.reason_codes||[]),...(j.latest_gate_evidence?.risk?.reason_codes||[])];$('v2Reasons').textContent=reasons.join(' · ')||'No gate reason codes supplied';$('v2Evidence').textContent='Gate.io public Spot BTC_USDT · market evidence age '+Number(j.market_evidence_age_seconds||0).toFixed(0)+'s · report age '+Number(j.report_age_seconds||0).toFixed(0)+'s · SHA-256 '+String(j.report_sha256||'').slice(0,16)+'… · execution OFF';}catch(e){$('v2Decision').textContent='NO_TRADE';status.textContent='BLOCKED';$('v2Regime').textContent='UNKNOWN';$('v2Version').textContent='—';$('v2Outcomes').textContent='—';$('v2Journal').textContent='—';$('v2Reasons').textContent='FAIL CLOSED · '+e.message;$('v2Evidence').textContent='Canonical V2 evidence is unavailable or invalid. No stale values or alternate strategy are substituted; execution remains disabled.'}}
$('refresh').addEventListener('click',refreshStrategyV2);refreshStrategyV2();setInterval(refreshStrategyV2,15000);

function opportunityCell(row,value){const td=document.createElement('td');td.textContent=String(value??'—');row.appendChild(td);return td;}
function opportunityRow(target,values){const tr=document.createElement('tr');for(const value of values)opportunityCell(tr,value);target.appendChild(tr);}
function opportunityNumber(value){return Number.isSafeInteger(value)&&value>=0?String(value):'—';}
async function refreshOpportunityPerformance(){
 const status=$('opportunityPerformanceStatus'),gateRows=$('opportunityGateRows'),familyRows=$('opportunityFamilyRows'),reasonRows=$('opportunityReasonRows');
 try{
  const response=await fetchWithTimeout('/api/opportunity-performance',{cache:'no-store'},20000),j=await response.json();
  if(!response.ok||j.status!=='VERIFIED')throw Error(j.reason||'Opportunity evidence unavailable');
  if(j.schema!=='hes.opportunity_performance_dashboard.v1'||j.source!=='gateio_public_spot'||j.symbol!=='BTC_USDT'||j.execution_enabled!==false||j.orders_placed!==false||j.policy_mutation_enabled!==false||j.outcomes_inferred!==false||j.read_only!==true)throw Error('Opportunity evidence identity or safety contract failed');
  const f=j.funnel||{},runtime=j.latest_runtime||{},denom=opportunityNumber(j.funnel_denominator);
  $('oppRegimeFamily').textContent=String(runtime.market_regime||'UNKNOWN')+' · '+String(runtime.family_id||'NO FAMILY')+' · '+String(runtime.family_activation_state||'UNKNOWN');
  $('oppCandidates').textContent=opportunityNumber(f.strategy_candidate_records);
  $('oppActiveCandidates').textContent=opportunityNumber(f.active_candidates_latest_run);
  $('oppConfirmed').textContent=opportunityNumber(f.confirmation_passed)+' / '+denom;
  $('oppRiskApproved').textContent=opportunityNumber(f.risk_approved)+' / '+denom;
  $('oppPaperEligible').textContent=opportunityNumber(f.preapproval_paper_eligible)+' / '+denom;
  $('oppOutcomes').textContent=opportunityNumber(f.outcome_records)+' · '+opportunityNumber(f.preapproval_paper_outcomes)+' preapproval';
  $('oppPerformanceEligible').textContent=opportunityNumber(f.performance_eligible_outcomes);
  const directions=j.direction_split||{};$('oppDirection').textContent=opportunityNumber(directions.LONG||0)+' / '+opportunityNumber(directions.SHORT||0);
  const routeReasons=(runtime.route_reason_codes||[]).join(' · ');
  $('oppRuntimeBlocker').textContent='Live route: '+String(runtime.family_route_state||'UNKNOWN')+' · candidate generation '+(runtime.candidate_generation_authorized?'AUTHORIZED':'NOT AUTHORIZED')+' · paper candidate generation '+(runtime.paper_candidate_generation_authorized?'AUTHORIZED':'NOT AUTHORIZED')+' · confirmation '+String(runtime.confirmation_state||'UNKNOWN')+' · risk '+String(runtime.risk_state||'UNKNOWN')+' · '+routeReasons;
  gateRows.replaceChildren();
  const checks=j.gates?.candidate_checks||{};
  for(const [name,count] of Object.entries(checks))opportunityRow(gateRows,[name,count.passed,count.rejected,count.unknown]);
  const stageRows=[
   ['Confirmation stage',f.confirmation_passed,f.confirmation_rejected,Math.max(0,(f.strategy_candidate_records||0)-(f.confirmation_passed||0)-(f.confirmation_rejected||0))],
   ['Risk stage',f.risk_approved,f.risk_rejected,Math.max(0,(f.strategy_candidate_records||0)-(f.risk_approved||0)-(f.risk_rejected||0))],
   ['Paper preapproval',f.preapproval_paper_eligible,f.preapproval_paper_blocked,0],
   ['Final policy gate',f.final_policy_approved,f.final_policy_no_trade,0]
  ];
  for(const values of stageRows)opportunityRow(gateRows,values);
  familyRows.replaceChildren();
  for(const family of (j.families||[])){
   const raw=family.raw_outcome_counts||{};
   opportunityRow(familyRows,[family.family_id+' · '+String(family.family_version||'—'),family.activation_state,family.candidate_count,family.outcome_count,String(raw.wins??0)+' / '+String(raw.losses??0),family.performance_eligible_resolved]);
  }
  const range=j.range_research||{},rangeRows=$('rangeFirstFailRows');
  rangeRows.replaceChildren();
  if(['VERIFIED_RESEARCH_ONLY','STALE_SETUP_SOURCE_MISMATCH'].includes(range.status)){
   $('rangeEvaluated').textContent=opportunityNumber(range.evaluated_setup_windows);
   $('rangeCandidates').textContent=opportunityNumber(range.research_candidate_setups);
   $('rangeActivation').textContent=String(range.activation_state||'UNKNOWN')+' · PAPER OFF';
   const mismatches=(range.source_hash_mismatch_timeframes||[]).join(', ');
   const statusLabel=range.status==='STALE_SETUP_SOURCE_MISMATCH'?'STALE SETUP SOURCE SNAPSHOT':(range.precision_data_verified===false?'SETUP SOURCE VERIFIED · 1M PRECISION DATA CHANGED':'SOURCE VERIFIED');
   $('rangeResearchStatus').textContent=statusLabel+' · report '+String(range.generated_at||'—')+' · age '+String(range.report_age_seconds??'—')+'s'+(mismatches?' · source hash mismatch: '+mismatches:'');
   for(const item of (range.first_failure_reason_counts||[]).slice(0,8))opportunityRow(rangeRows,[item.reason_code,item.count,(item.share_pct??'—')+'%']);
   const sourceNote=range.status==='STALE_SETUP_SOURCE_MISMATCH'?'Historical report only; setup source changed: '+String((range.setup_source_mismatch_timeframes||[]).join(', '))+'. ':((range.precision_data_verified===false?'15m/1h/4h setup sources verified; 1m precision source changed, so cost-window completeness is not current. ':'All source hashes verified. '));
   $('rangeResearchNote').textContent='First-failure attribution only; counts are not independent gate failures. '+sourceNote+'No Paper authority, decision authority or execution.';
  }else{
   $('rangeEvaluated').textContent='—';$('rangeCandidates').textContent='—';$('rangeActivation').textContent='BLOCKED';
   $('rangeResearchStatus').textContent='BLOCKED · '+String(range.reason||'Range research report unavailable');
   $('rangeResearchNote').textContent='No stale or unverified Range replay metrics are presented.';
   opportunityRow(rangeRows,['No verified replay','','']);
  }
  const indicator=j.indicator_research||{},indicatorRows=$('indicatorStatusRows'),indicatorReasons=$('indicatorReasonRows');
  indicatorRows.replaceChildren();indicatorReasons.replaceChildren();
  if(indicator.status==='VERIFIED_RESEARCH_ONLY'){
   $('indicatorDecisionRecords').textContent=opportunityNumber(indicator.decision_records);
   $('indicatorResearchOpens').textContent=opportunityNumber(indicator.research_only_open_records);
   $('indicatorOutcomes').textContent=opportunityNumber(indicator.outcome_records);
   $('indicatorActive').textContent=opportunityNumber(indicator.active_research_positions);
   const rawOutcomes=indicator.outcome_counts||{};
   $('indicatorRawResults').textContent=String(rawOutcomes.TAKE_PROFIT??0)+' TP / '+String(rawOutcomes.STOP_LOSS??0)+' SL · '+String(indicator.raw_research_win_rate_pct??'—')+'% raw';
   $('indicatorEligible').textContent=opportunityNumber(indicator.performance_eligible_outcomes);
   $('indicatorAuthorizedPaper').textContent=opportunityNumber(indicator.authorized_paper_trade_count);
   const statuses=indicator.status_counts||{};
   for(const [name,count] of Object.entries(statuses))opportunityRow(indicatorRows,[name,count]);
   for(const item of (indicator.reason_counts||[]).slice(0,8)){
    const li=document.createElement('li');li.textContent=String(item.reason_code)+' · '+String(item.count);indicatorReasons.appendChild(li);
   }
   $('indicatorResearchStatus').textContent='VERIFIED RESEARCH ONLY · '+String(indicator.daemon_status||'UNKNOWN')+' · updated '+String(indicator.generated_at||'—')+' · age '+String(indicator.report_age_seconds??'—')+'s';
   $('indicatorResearchNote').textContent='Opened direction: '+String(indicator.research_only_open_direction_counts?.LONG||0)+' LONG / '+String(indicator.research_only_open_direction_counts?.SHORT||0)+' SHORT. All records have candidate generation and decision authority OFF; execution OFF; '+String(indicator.cost_assumption_round_trip_bps??'—')+' bps assumed costs; SHORT economics not validated from Spot; research labels are not training labels or performance-eligible outcomes.';
   const authority=j.paper_authority||{};
   const strategyPaperStatus=authority.strategy_v2_approved_paper_trade_count==null?'NOT REPORTED':String(authority.strategy_v2_approved_paper_trade_count);
   $('oppPaperAuthority').textContent='Approved Paper trades: Strategy V2 count '+strategyPaperStatus+' · Indicator lane authorized Paper trades '+String(authority.indicator_authorized_paper_trade_count??'—')+' (research-only; no decision authority).';
  }else{
   ['indicatorDecisionRecords','indicatorResearchOpens','indicatorOutcomes','indicatorActive','indicatorRawResults','indicatorEligible','indicatorAuthorizedPaper'].forEach(id=>$(id).textContent='—');
   $('indicatorResearchStatus').textContent='BLOCKED · '+String(indicator.reason||'Indicator research evidence unavailable');
   $('indicatorResearchNote').textContent='No stale or unverified Indicator research metrics are presented.';
   $('oppPaperAuthority').textContent='Approved Paper trade count is not available from verified authority evidence.';
   opportunityRow(indicatorRows,['No verified Indicator report','']);
   const li=document.createElement('li');li.textContent='No verified Indicator reason tags.';indicatorReasons.appendChild(li);
  }
  reasonRows.replaceChildren();
  for(const item of (j.top_rejection_reasons||[]).slice(0,12)){
   const li=document.createElement('li');li.textContent=String(item.stage)+' · '+String(item.reason_code)+' · '+String(item.count);reasonRows.appendChild(li);
  }
  if(!reasonRows.children.length){const li=document.createElement('li');li.textContent='No rejection reason counts were supplied.';reasonRows.appendChild(li);}
  const o=j.outcomes||{};
  const assumption=String(o.cost_basis||'COST_BASIS_UNKNOWN');
  $('oppOutcomeDetails').textContent='Preapproval paper: '+String(o.preapproval_paper_wins??0)+' W / '+String(o.preapproval_paper_losses??0)+' L · '+String(o.preapproval_paper_win_rate_pct??'—')+'% · net R '+String(o.preapproval_paper_net_R_sum_assumption_based??'—')+' (assumption-based). Research-only: '+String(o.research_only_wins??0)+' W / '+String(o.research_only_losses??0)+' L · '+String(o.research_only_win_rate_pct??'—')+'% · net R '+String(o.research_only_net_R_sum_assumption_based??'—')+' (assumption-based). Performance-eligible resolved: '+String(o.performance_eligible_resolved??0)+' · win rate '+String(o.performance_eligible_win_rate_pct??'NOT ESTABLISHED')+' · '+assumption;
  const mother=j.mother_journal||{},motherGates=Object.entries(mother.gate_counts||{}).map(([k,v])=>k+' '+v).join(' · ');
  const motherReasons=(mother.top_reason_codes||[]).slice(0,3).map(x=>x.reason_code+' '+x.count).join(' · ');
  $('oppMotherSummary').textContent='Mother journal: '+String(mother.decision_records??0)+' NO_TRADE decisions · gate attribution: '+(motherGates||'—')+' · frequent reason codes (non-exclusive): '+(motherReasons||'—');
  const quality=j.data_quality||{};
  $('oppDataQuality').textContent='Data integrity: '+String(quality.candidate_records??0)+' candidates · '+String(quality.outcome_records??0)+' outcomes · '+String(quality.unmatched_outcome_records??0)+' unmatched outcomes · '+String(quality.unattributed_candidate_records??0)+' unattributed candidates · '+String(quality.unattributed_outcome_records??0)+' unattributed outcomes · '+String(quality.journal_records??0)+' journal records.';
  status.textContent='VERIFIED · '+String(j.symbol)+' · '+String(j.report_updated_at||'')+' · report age '+String(j.report_age_seconds??'—')+'s · run '+String(j.run_id||'—')+' · SHA-256 '+String(j.report_sha256||'').slice(0,16)+'…';
 }catch(error){
  status.textContent='BLOCKED · '+error.message;
  ['oppRegimeFamily','oppCandidates','oppActiveCandidates','oppConfirmed','oppRiskApproved','oppPaperEligible','oppOutcomes','oppPerformanceEligible','oppDirection','oppRuntimeBlocker','oppOutcomeDetails','oppMotherSummary','oppDataQuality','rangeEvaluated','rangeCandidates','rangeActivation','rangeResearchStatus','rangeResearchNote','indicatorDecisionRecords','indicatorResearchOpens','indicatorOutcomes','indicatorActive','indicatorRawResults','indicatorEligible','indicatorAuthorizedPaper','indicatorResearchStatus','indicatorResearchNote','oppPaperAuthority'].forEach(id=>$(id).textContent='—');
  gateRows.replaceChildren();familyRows.replaceChildren();reasonRows.replaceChildren();$('rangeFirstFailRows').replaceChildren();$('indicatorStatusRows').replaceChildren();$('indicatorReasonRows').replaceChildren();
  const li=document.createElement('li');li.textContent='No unverified or stale rejection reasons are shown.';reasonRows.appendChild(li);
 }
}
$('refresh').addEventListener('click',refreshOpportunityPerformance);refreshOpportunityPerformance();setInterval(refreshOpportunityPerformance,60000);

async function refreshMother(){const status=$('motherStatus'),witness=$('motherWitness'),trace=$('motherTrace'),reasons=$('motherReasons'),stages=$('motherStages'),familyLane=$('motherFamilyLane');try{const r=await fetchWithTimeout('/api/mother',{cache:'no-store'}),j=await r.json();if(!r.ok)throw Error((j.reason_codes||[]).join(' · ')||j.status||'Mother live runtime unavailable');status.textContent=j.status||'UNKNOWN';witness.textContent=j.witness?.verified?'VERIFIED':'NOT VERIFIED';trace.textContent=String(j.trace_id||'—').slice(0,16)+'… / '+String(j.audit_sha256||'').slice(0,12)+'…';reasons.textContent=(j.reason_codes||[]).join(' · ')||'All observation stages completed; execution remains unauthorized.';const lane=j.strategy_family_paper_lane||{},familyCandidates=Array.isArray(lane.candidates)?lane.candidates:[];familyLane.textContent=familyCandidates.length?String(lane.paper_lane_activation_state||'PAPER_SHADOW_ACTIVE')+' · '+familyCandidates.slice(0,3).map(c=>String(c.variant_id||c.family_id||'family')+' '+String(c.direction||'NONE')+' '+String(c.market_regime||'UNKNOWN')+' · '+String(c.status||lane.status||'UNKNOWN')+' · '+String(c.rr??'—')+'R · confirmation '+String(c.confirmation?.state||'UNKNOWN')+' · risk '+String(c.risk?.state||'UNKNOWN')+' · news '+(c.news_veto_flags||[]).join(',' )+' · live '+String(c.live_activation_state||'LOCKED')).join(' | ')+' · range '+String(lane.research_families?.range_mean_reversion?.status||'RESEARCH_ONLY_NOT_PROMOTED')+' · execution OFF':String(lane.status||'BLOCKED')+' · range '+String(lane.research_families?.range_mean_reversion?.status||'RESEARCH_ONLY_NOT_PROMOTED')+' · '+(lane.reason_codes||['NO_FAMILY_CANDIDATE']).join(' · ')+' · live activation locked · execution OFF';stages.replaceChildren();const executed=new Map((j.stages||[]).map(s=>[s.agent,s]));for(const item of (j.registered_specialists||[])){const name=typeof item==='string'?item:item.name;const s=executed.get(name);const li=document.createElement('li');li.textContent=name+' · '+(s?(s.state+(s.reason_codes?.length?' · '+s.reason_codes.join(', '):'')):'WIRED · WAITING FOR UPSTREAM GATE');stages.appendChild(li)}if(!stages.children.length){const li=document.createElement('li');li.textContent='No verified runtime specialists.';stages.appendChild(li)}$('motherEvidence').textContent='Live snapshot '+String(j.snapshot_sha256||'').slice(0,16)+' · '+String(j.executed_count??(j.stages||[]).length)+' / '+String(j.registered_count??7)+' specialists executed · Gate.io Public Spot BTC_USDT · witness '+(j.witness?.verified?'verified':'not verified')+' · candle-time continuity only · trade.sequence unused · consensus '+String(j.consensus?.decision||'NO_TRADE')+'/'+String(j.consensus?.conflict_class||'UNVERIFIED')+' · consensus SHA '+String(j.consensus?.audit_sha256||'').slice(0,12)+'… · execution OFF · outcomes not inferred';const pg=j.paper_execution_gate||{};$('motherPaperGate').textContent='Paper simulation gate: '+String(pg.status||'BLOCKED')+' · '+(pg.reason_codes||[]).join(' · ');}catch(e){status.textContent='BLOCKED';witness.textContent='NOT VERIFIED';trace.textContent='—';reasons.textContent='FAIL CLOSED · '+e.message;stages.replaceChildren();const li=document.createElement('li');li.textContent='No verified runtime stages; no stale values substituted.';stages.appendChild(li);$('motherEvidence').textContent='The live Mother runtime could not verify the current Gate.io data and specialist chain. Execution remains disabled.';$('motherPaperGate').textContent='Paper simulation gate: BLOCKED · live evidence unavailable.';$('motherFamilyLane').textContent='BLOCKED · live family evidence unavailable · execution OFF'}}
refreshMother();setInterval(refreshMother,15000);


(()=>{
 const loginForm=$('motherChatLoginForm'),chatForm=$('motherChatForm');
 if(!loginForm||!chatForm)return;
 const loginBox=$('motherChatLogin'),workspace=$('motherChatWorkspace');
 const messages=$('motherChatMessages'),loginStatus=$('motherChatLoginStatus');
 const languageSelect=$('motherChatLanguage'),memoryStatus=$('motherChatMemoryStatus');
 const clearButton=$('motherChatClearMemory');
 let conversationMemoryEnabled=false;
 function selectedLanguage(){return languageSelect?.value||'auto';}
 function displayLanguage(){const selected=selectedLanguage();return selected==='auto'?(document.documentElement.lang||'en'):selected;}
 function inferUserLanguage(text){
  const value=String(text||'').toLowerCase();
  if(/[\u0600-\u06ff]/.test(value))return 'fa';
  if(/\b(warum|weshalb|markt|kerzen|kurs|entscheidung|nachrichten|fehler|gesundheit|ergebnisse|änderung|dienste)\b/.test(value))return 'de';
  if(/\b(pourquoi|marché|bougie|prix|décision|actualités|erreur|statut|santé|résultats|proposition|changement)\b/.test(value))return 'fr';
  return document.documentElement.lang||'en';
 }
 function bubble(role,text,status,language){
  const inferred=role==='user'?inferUserLanguage(text):(language&&language!=='auto'?language:(/[\u0600-\u06ff]/.test(String(text||''))?'fa':(document.documentElement.lang||'en')));
  const article=document.createElement('article');article.className='mother-chat-message '+role;
  article.lang=inferred;article.dir=inferred==='fa'?'rtl':'ltr';
  const heading=document.createElement('strong');
  heading.textContent=role==='user'?'You':status==='HISTORY'?'HES Trade AI / Mother · history':status==='CHAT_ONLY'?'HES Trade AI':'HES Trade AI / Mother · '+(status||'EVIDENCE');
  const body=document.createElement('p');body.textContent=String(text||'');
  article.append(heading,body);messages.appendChild(article);messages.scrollTop=messages.scrollHeight;
 }
 function greeting(status='READY'){
  const lang=displayLanguage();
  const text={
   fa:'HES Trade AI آماده است. پرسش‌های HES از شواهد واقعی Mother پاسخ می‌گیرند؛ گفت‌وگوی عادی از مدل محلی استفاده می‌کند. حافظهٔ گفت‌وگو روی همین VPS است.',
   en:'HES Trade AI is ready. HES questions are answered from Mother evidence; ordinary conversation uses the local model. Conversation memory stays on this VPS.',
   de:'HES Trade AI ist bereit. HES-Fragen werden anhand der Mother-Nachweise beantwortet; normale Gespräche nutzen das lokale Modell. Der Gesprächsspeicher bleibt auf diesem VPS.',
   fr:'HES Trade AI est prêt. Les questions HES sont répondues à partir des preuves Mother ; la conversation ordinaire utilise le modèle local. La mémoire reste sur ce VPS.'
  };
  bubble('mother',text[lang]||text.en,status,lang);
 }
 function evidenceDetails(result){
  const lang=result.language||displayLanguage();
  const labels={
   fa:{'Evidence':'شواهد','Uncertainty':'عدم قطعیت','Evidence ref':'مرجع شواهد','Evidence and limitations':'شواهد و محدودیت‌ها','Mother status':'وضعیت Mother','Mother decision':'تصمیم Mother','Strategy V2 status':'وضعیت Strategy V2','Independent witness':'شاهد مستقل','Mother reason codes':'کدهای دلیل Mother','News monitor':'پایش اخبار','Market source':'منبع بازار','Market regime':'رژیم بازار','Strategy decision':'تصمیم استراتژی','Latest closed 15m candle close':'قیمت بسته‌شدن آخرین کندل ۱۵ دقیقه‌ای','Latest candle age seconds':'سن آخرین کندل به ثانیه','Journal status':'وضعیت ژورنال','Decision records':'تعداد تصمیم‌های ثبت‌شده','News transport status':'وضعیت انتقال اخبار','News source coverage':'پوشش منابع اخبار','Sources with health records':'تعداد منابع دارای گزارش سلامت','News item':'مورد خبری','Local project record':'سند محلی پروژه'},
   en:{'Evidence':'Evidence','Uncertainty':'Uncertainty','Evidence ref':'Evidence ref','Evidence and limitations':'Evidence and limitations','Local project record':'Local project record'},
   de:{'Evidence':'Nachweis','Uncertainty':'Unsicherheit','Evidence ref':'Nachweisreferenz','Evidence and limitations':'Nachweise und Einschränkungen','Mother status':'Mother-Status','Mother decision':'Mother-Entscheidung','Strategy V2 status':'Strategy-V2-Status','Independent witness':'Unabhängiger Zeuge','Mother reason codes':'Mother-Grundcodes','News monitor':'Nachrichtenmonitor','Market source':'Marktquelle','Market regime':'Marktregime','Strategy decision':'Strategieentscheidung','Latest closed 15m candle close':'Letzter Schlusskurs der 15m-Kerze','Latest candle age seconds':'Alter der letzten Kerze in Sekunden','Journal status':'Journal-Status','Decision records':'Entscheidungseinträge','News transport status':'Nachrichtenübertragung','News source coverage':'Abdeckung der Nachrichtenquellen','Sources with health records':'Quellen mit Statusdaten','News item':'Nachricht','Local project record':'Lokaler Projekteintrag'},
   fr:{'Evidence':'Preuve','Uncertainty':'Incertitude','Evidence ref':'Référence de preuve','Evidence and limitations':'Preuves et limites','Mother status':'Statut Mother','Mother decision':'Décision Mother','Strategy V2 status':'Statut Strategy V2','Independent witness':'Témoin indépendant','Mother reason codes':'Codes de motif Mother','News monitor':'Surveillance des actualités','Market source':'Source du marché','Market regime':'Régime du marché','Strategy decision':'Décision de stratégie','Latest closed 15m candle close':'Dernière clôture de bougie 15 min','Latest candle age seconds':'Âge de la dernière bougie en secondes','Journal status':'Statut du journal','Decision records':'Décisions enregistrées','News transport status':'Transport des actualités','News source coverage':'Couverture des sources','Sources with health records':'Sources avec état de santé','News item':'Actualité','Local project record':'Document local du projet'}
  }[lang]||{};
  const rows=[...(result.claims||[]).map(x=>(labels[x.label]||x.label||labels.Evidence||'Evidence')+': '+String(x.value)),...(result.uncertainties||[]).map(x=>(labels.Uncertainty||'Uncertainty')+': '+x),...(result.evidence_refs||[]).map(x=>(labels['Evidence ref']||'Evidence ref')+': '+x)];
  if(!rows.length)return;
  const details=document.createElement('details');details.lang=lang;details.dir=lang==='fa'?'rtl':'ltr';
  const summary=document.createElement('summary');summary.textContent=labels['Evidence and limitations']||'Evidence and limitations';details.appendChild(summary);
  const list=document.createElement('ul');for(const row of rows){const li=document.createElement('li');li.textContent=row;list.appendChild(li)}details.appendChild(list);messages.appendChild(details);messages.scrollTop=messages.scrollHeight;
 }
 function showLogin(message){workspace.hidden=true;loginBox.hidden=false;if(message)loginStatus.textContent=message;}
 async function loadHistory(){
  messages.replaceChildren();
  try{
   const response=await fetchWithTimeout('/api/mother-chat/history',{cache:'no-store',credentials:'same-origin'},15000);
   const result=await response.json();
   if(response.status===401){showLogin('Session expired. Unlock HES Trade AI again.');return;}
   if(!response.ok)throw Error(result.error||'HOSHYAR_HISTORY_UNAVAILABLE');
   const enabled=result.local_llm_enabled===true;
   conversationMemoryEnabled=result.conversation_memory_enabled===true;
   clearButton.disabled=!conversationMemoryEnabled;
   const lang=displayLanguage();
   const state={
    enabled:{fa:'مدل محلی پیکربندی شده؛ پاسخ‌های HES همچنان از شواهد Mother می‌آیند.',en:'Local model configured; HES answers remain grounded in Mother evidence.',de:'Lokales Modell konfiguriert; HES-Antworten bleiben auf Mother-Nachweisen basiert.',fr:'Modèle local configuré ; les réponses HES restent fondées sur les preuves Mother.'},
    disabled:{fa:'مدل محلی خاموش است؛ رابط قطعی Mother فعال می‌ماند.',en:'Local model is disabled; deterministic Mother chat remains active.',de:'Lokales Modell ist deaktiviert; der deterministische Mother-Chat bleibt aktiv.',fr:'Le modèle local est désactivé ; le chat déterministe Mother reste actif.'}
   };
   memoryStatus.textContent=(enabled?state.enabled:state.disabled)[lang]||state.disabled.en;
   const history=Array.isArray(result.messages)?result.messages:[];
   if(history.length){for(const item of history){if(item&&['user','assistant'].includes(item.role)&&typeof item.content==='string')bubble(item.role,item.content,'HISTORY',lang);}}
   else greeting('READY');
  }catch(error){
   conversationMemoryEnabled=false;clearButton.disabled=true;
   const lang=displayLanguage();
   memoryStatus.textContent=({fa:'حافظهٔ محلی در دسترس نیست؛ پاسخ قطعی ادامه دارد.',en:'Local memory is unavailable; deterministic responses remain available.',de:'Lokaler Speicher nicht verfügbar; deterministische Antworten bleiben verfügbar.',fr:'Mémoire locale indisponible ; les réponses déterministes restent disponibles.'})[lang]||'Local memory is unavailable; deterministic responses remain available.';
   greeting('READY');
  }
 }
 function showWorkspace(){loginBox.hidden=true;workspace.hidden=false;loadHistory();$('motherChatInput').focus();}
 loginForm.addEventListener('submit',async event=>{
  event.preventDefault();const token=$('motherChatToken').value;const button=$('motherChatUnlock');button.disabled=true;loginStatus.textContent='Checking local access…';
  try{const response=await fetchWithTimeout('/api/mother-chat/session',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})},60000);const result=await response.json();$('motherChatToken').value='';if(!response.ok)throw Error(result.error||'CHAT_AUTHENTICATION_FAILED');showWorkspace();}
  catch(error){$('motherChatToken').value='';loginStatus.textContent='Access not granted · '+error.message;}
  finally{button.disabled=false;}
 });
 chatForm.addEventListener('submit',async event=>{
  event.preventDefault();const input=$('motherChatInput'),message=input.value.trim();if(!message)return;
  const button=$('motherChatSend'),language=selectedLanguage();button.disabled=true;input.value='';bubble('user',message,'',language);
  try{
   const response=await fetchWithTimeout('/api/mother-chat',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({message,language})},60000);
   const result=await response.json();
   if(response.status===401){showLogin('Session expired. Unlock HES Trade AI again.');bubble('mother','Session expired; no request was processed.','BLOCKED',language);return;}
   if(!response.ok)throw Error(result.error||'CHAT_REQUEST_FAILED');
   bubble('mother',result.answer||'No answer was returned.',result.status||'UNKNOWN',result.language||language);evidenceDetails(result);
  }catch(error){bubble('mother','Request blocked · '+error.message,'BLOCKED',language);}
  finally{button.disabled=false;}
 });
 clearButton.addEventListener('click',async()=>{
  if(!conversationMemoryEnabled)return;
  clearButton.disabled=true;
  try{
   const response=await fetchWithTimeout('/api/mother-chat/clear',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{}'},15000);
   const result=await response.json();if(!response.ok)throw Error(result.error||'HOSHYAR_MEMORY_CLEAR_FAILED');
   messages.replaceChildren();greeting('MEMORY_CLEARED');
   const lang=displayLanguage();memoryStatus.textContent=({fa:'حافظهٔ گفت‌وگوی محلی پاک شد.',en:'Local conversation memory cleared.',de:'Lokaler Gesprächsspeicher wurde gelöscht.',fr:'La mémoire locale de conversation a été effacée.'})[lang]||'Local conversation memory cleared.';
  }catch(error){const lang=displayLanguage();memoryStatus.textContent='Memory clear failed · '+error.message;}
  finally{clearButton.disabled=!conversationMemoryEnabled;}
 });
 $('motherChatLogout').addEventListener('click',async()=>{try{await fetchWithTimeout('/api/mother-chat/logout',{method:'POST',credentials:'same-origin'},5000);}catch(_){}showLogin('HES Trade AI locked.');messages.replaceChildren();});
})();

function renderNewsItems(items){
 const list=$('newsItems');if(!list)return;list.replaceChildren();
 const locale=window.HESDashboardLocale?.get?.()||document.documentElement.lang||'en';
 const unavailable={fa:'تفسیر در دسترس نیست؛ شواهد کافی یا معتبر وجود ندارد.',en:'Interpretation unavailable; evidence is insufficient or invalid.',de:'Einordnung nicht verfügbar; Belege sind unzureichend oder ungültig.',fr:'Interprétation indisponible ; les éléments sont insuffisants ou invalides.'};
 const noItems={fa:'در تصویر فعلی، تیتر تأییدشده و مرتبطی وجود ندارد.',en:'No sufficiently relevant, verified headlines in the current snapshot.',de:'Im aktuellen Snapshot gibt es keine ausreichend relevanten, verifizierten Schlagzeilen.',fr:'Aucun titre vérifié suffisamment pertinent dans l’instantané actuel.'};
 const fields=['what_happened','why_it_matters','affected_market','relevance_scope','potential_effect','transmission_channel','time_horizon','what_to_monitor','educational_concept','uncertainty'];
 const labelKeys=['title','what','why','market','scope','effect','channel','horizon','monitor','education','uncertainty','disclaimer'];
 for(const item of (Array.isArray(items)?items:[]).slice(0,5)){
  const li=document.createElement('li');
  const headline=document.createElement('p');
  headline.textContent=(item.title||'Untitled')+' · '+(item.source||'Unknown source')+' · '+(item.published_at||'Publication time unverified')+' · impact '+String(item.impact??'—');
  li.appendChild(headline);
  const interpretation=item.interpretation;
  const candidate=interpretation&&interpretation.schema_version==='hes.news_item_interpretation.v1'&&interpretation.localized&&interpretation.localized[locale];
  const localized=candidate&&typeof candidate==='object'&&candidate.labels&&typeof candidate.labels==='object'&&labelKeys.every(key=>typeof candidate.labels[key]==='string'&&candidate.labels[key].trim())&&fields.every(key=>typeof candidate[key]==='string'&&candidate[key].trim())&&typeof candidate.disclaimer==='string'&&candidate.disclaimer.trim()?candidate:null;
  const details=document.createElement('details');details.className='news-interpretation';details.setAttribute('data-no-translate','true');
  const summary=document.createElement('summary');summary.textContent=localized?.labels?.title||({fa:'تفسیر هوش مصنوعی و آموزش اقتصادی',en:'AI interpretation & economic learning',de:'KI-Einordnung & Wirtschaftswissen',fr:'Interprétation IA et pédagogie économique'}[locale]||'AI interpretation & economic learning');details.appendChild(summary);
  if(!localized){const p=document.createElement('p');p.textContent=unavailable[locale]||unavailable.en;details.appendChild(p);}
  else{
   for(const key of fields){const value=localized[key];if(typeof value!=='string'||!value.trim())continue;
    const row=document.createElement('div');row.className='news-interpretation-row';
    const label=document.createElement('strong');label.textContent=localized.labels[key==='what_happened'?'what':key==='why_it_matters'?'why':key==='affected_market'?'market':key==='relevance_scope'?'scope':key==='potential_effect'?'effect':key==='transmission_channel'?'channel':key==='time_horizon'?'horizon':key==='what_to_monitor'?'monitor':key==='educational_concept'?'education':key==='uncertainty'?'uncertainty':'market']||key;
    const text=document.createElement('p');text.textContent=value;row.append(label,text);details.appendChild(row);
   }
   const disclaimer=document.createElement('p');disclaimer.className='muted';disclaimer.textContent=localized.disclaimer||'';details.appendChild(disclaimer);
  }
  li.appendChild(details);list.appendChild(li);
 }
 if(!list.children.length){const li=document.createElement('li');li.textContent=noItems[locale]||noItems.en;list.appendChild(li);}
}
async function refreshNewsMonitor(){try{const r=await fetchWithTimeout('/api/news',{cache:'no-store'}),j=await r.json();if(!r.ok)throw Error(j.error||'News monitor unavailable');const m=j.monitor||{},b=j.brief||{},p=b.provenance||{},h=m.source_health||p.source_health||[];const count=s=>h.filter(x=>x.status===s).length,scope=s=>h.filter(x=>x.source_scope===s).length,freshness=s=>h.filter(x=>x.freshness_status===s).length;$('newsStatus').textContent=m.status||'UNKNOWN';$('newsCoverage').textContent=m.source_profile_status||'UNKNOWN';$('newsSources').textContent=count('ok')+' / '+count('ok_empty')+' / '+count('failed');$('newsScopes').textContent=scope('international')+' / '+scope('domestic')+' / '+scope('venue');$('newsFreshness').textContent=freshness('fresh')+' / '+freshness('aging')+' / '+freshness('stale')+' / '+freshness('future')+' / '+freshness('empty')+' / '+freshness('failed')+' / '+freshness('unknown');$('newsLastPoll').textContent=m.last_poll_at||'—';$('newsSummary').textContent=(b.headline||'No headline')+' · '+(b.mother_agent_summary||'');$('newsFlags').textContent=(b.veto_flags||[]).join(' · ')||'No explicit news flags; context only. '+(m.last_error||'');const sourceList=$('newsSourceDetails');sourceList.replaceChildren();for(const source of h){const li=document.createElement('li');const age=source.newest_age_minutes==null?'age unknown':Math.round(source.newest_age_minutes/60)+'h old';li.textContent=(source.source_id||'unknown-source')+' · '+(source.source_scope||'scope unknown')+' · transport '+(source.status||'unknown')+' · freshness '+(source.freshness_status||'not available')+' · '+(source.newest_published_at||'no publication timestamp')+' · '+age;sourceList.appendChild(li)}if(!sourceList.children.length){const li=document.createElement('li');li.textContent='No per-source health loaded.';sourceList.appendChild(li)}window.__hesNewsFindings=Array.isArray(b.findings)?b.findings:[];renderNewsItems(window.__hesNewsFindings);}catch(e){$('newsStatus').textContent='BLOCKED';$('newsCoverage').textContent='UNKNOWN';$('newsSources').textContent='—';$('newsScopes').textContent='—';$('newsFreshness').textContent='—';$('newsLastPoll').textContent='—';$('newsSummary').textContent='FAIL CLOSED · '+e.message;$('newsFlags').textContent='No fresh verified news snapshot; no directional inference or execution.';const sourceList=$('newsSourceDetails');sourceList.replaceChildren();const sourceError=document.createElement('li');sourceError.textContent='Per-source freshness unavailable.';sourceList.appendChild(sourceError);const list=$('newsItems');list.replaceChildren();const li=document.createElement('li');li.textContent='News evidence unavailable or stale.';list.appendChild(li)}}
refreshNewsMonitor();setInterval(refreshNewsMonitor,30000);

function precisionEntryFailureMessage(payload){
 const codes=Array.isArray(payload?.reason_codes)?payload.reason_codes.filter(code=>typeof code==='string'&&code.trim()):[];
 const locale=document.documentElement.lang||'en';
 const messages={
  en:'Multi-timeframe evidence unavailable. Precision Entry remains blocked.',
  fa:'شواهد چندبازه‌ای در دسترس نیست؛ ورود دقیق مسدود می‌ماند.',
  de:'Multi-Timeframe-Nachweise nicht verfügbar. Der Präzisionseinstieg bleibt blockiert.',
  fr:'Preuves multi-unités indisponibles. L’entrée précise reste bloquée.'
 };
 const fallback=payload?.reason&&payload.reason!=='ValueError'?String(payload.reason):'';
 return (messages[locale]||messages.en)+(codes.length?' · '+codes.join(' · '):fallback?' · '+fallback:'');
}

async function refreshPrecisionEntry(){
 const ids={"4h":"pe4h","1h":"pe1h","15m":"pe15m","1m":"pe1m"};
 try{
  const r=await fetchWithTimeout('/api/precision-entry',{cache:'no-store'}),v=await r.json();
  if(!r.ok)throw Error(precisionEntryFailureMessage(v));
  for(const [tf,id] of Object.entries(ids))$(id).textContent=(v.timeframes?.[tf]?.status||'BLOCKED')+' · '+String(v.timeframes?.[tf]?.closed_candles??0)+' bars';
  $('pe15m').textContent=(v.setup_decision||'NO_TRADE')+' / '+(v.confirmation_state||'UNKNOWN');
  $('pe1m').textContent=(v.timeframes?.['1m']?.status||'BLOCKED')+' · '+String(v.timeframes?.['1m']?.closed_candles??0)+' bars';
  $('peState').textContent=v.entry_state||'BLOCKED';
  $('peRisk').textContent=v.risk_gate_state||'UNVERIFIED';
  $('peReasons').textContent=(v.reason_codes||[]).join(' · ')+' · '+v.authority+' · execution OFF';
 }catch(e){
  for(const id of Object.values(ids))$(id).textContent='BLOCKED';
  $('pe15m').textContent='NO_TRADE';$('pe1m').textContent='BLOCKED';
  $('peState').textContent='BLOCKED';$('peRisk').textContent='UNVERIFIED';
  $('peReasons').textContent='FAIL CLOSED · '+e.message+' · execution OFF';
 }
}
refreshPrecisionEntry();setInterval(refreshPrecisionEntry,15000);



/* Four-language UI layer. API payloads, machine enums, symbols and evidence remain untouched. */
(()=>{
 const LOCALES=['en','fa','de','fr'];
 const KEY='hes-dashboard-locale-v1';
 const COPY=[
 ['Skip to dashboard content','رفتن به محتوای داشبورد','Zum Dashboard-Inhalt springen','Aller au contenu du tableau de bord'],
 ['Global feed · persisted closed candles','فید جهانی · کندل‌های بسته‌شدهٔ ذخیره‌شده','Globaler Feed · gespeicherte geschlossene Kerzen','Flux mondial · bougies clôturées enregistrées'],
 ['Dashboard sections','بخش‌های داشبورد','Dashboard-Bereiche','Sections du tableau de bord'],
 ['Documentation','مستندات','Dokumentation','Documentation'],
 ['Entry','ورود','Einstieg','Entrée'],['Command Center','مرکز فرمان','Leitstelle','Centre de commande'],['Pair','جفت‌ارز','Handelspaar','Paire'],['TF','بازه','Zeitraum','Unité'],['Refresh','تازه‌سازی','Aktualisieren','Actualiser'],['Last close','آخرین قیمت بسته‌شدن','Letzter Schlusskurs','Dernière clôture'],['UTC','زمان UTC','UTC-Zeit','Heure UTC'],['Volume','حجم','Volumen','Volume'],['Candles','کندل‌ها','Kerzen','Bougies'],['Overlays','نمایش‌ها','Overlays','Superpositions'],['Indicators','اندیکاتورها','Indikatoren','Indicateurs'],['Descriptive only','صرفاً توصیفی','Nur beschreibend','Descriptif uniquement'],['NO TRADE','بدون معامله','Kein Handel','Pas de transaction'], ['Market','بازار','Markt','Marché'],['Precision','ورود دقیق','Präzision','Précision'],['Strategy','استراتژی','Strategie','Stratégie'],['Mother','مادر','Orchestrator','Orchestrateur'],['HES Command Center','مرکز فرمان HES','HES Command Center','Centre de commande HES'],['HES Trade AI · Private local AI','HES Trade AI · هوش مصنوعی خصوصی و محلی','HES Trade AI · Private lokale KI','HES Trade AI · IA privée locale'],['Optional local open-weight model for intent routing and ordinary conversation. Mother evidence readers remain authoritative; project memory searches only approved local Markdown checkpoints and architecture notes. Session memory stays on this VPS and can be cleared. No paid API, external LLM, account access, execution tools, policy changes or journal writes.','مدل محلی و متن‌بازِ اختیاری فقط برای تشخیص نیت و گفت‌وگوی عادی است. خوانشگرهای شواهد Mother مرجع اصلی‌اند؛ حافظهٔ پروژه فقط در چک‌پوینت‌ها و یادداشت‌های معماری Markdown مجاز جست‌وجو می‌کند. حافظهٔ نشست روی همین VPS است و قابل پاک‌کردن است. بدون API پولی، مدل خارجی، دسترسی حساب، ابزار اجرا، تغییر سیاست یا نوشتن ژورنال.','Optionales lokales Open-Weight-Modell für Intent-Routing und normale Gespräche. Mother-Nachweisleser bleiben maßgeblich; das Projektspeicher durchsucht nur freigegebene lokale Markdown-Checkpoints und Architekturhinweise. Der Sitzungsspeicher bleibt auf diesem VPS und kann gelöscht werden. Keine kostenpflichtige API, kein externes LLM, kein Kontozugriff, keine Ausführungstools, Richtlinienänderungen oder Journal-Schreibvorgänge.','Modèle local à poids ouverts facultatif pour le routage des intentions et la conversation ordinaire. Les lecteurs de preuves Mother restent la référence ; la mémoire du projet ne recherche que les checkpoints Markdown et notes d’architecture locaux autorisés. La mémoire de session reste sur ce VPS et peut être effacée. Aucune API payante, aucun LLM externe, aucun accès au compte, aucun outil d’exécution, aucune modification de politique ni écriture du journal.'],['Local access token','رمز دسترسی محلی','Lokales Zugriffstoken','Jeton d’accès local'],['Unlock HES Command Center','باز کردن مرکز فرمان HES','HES Command Center entsperren','Déverrouiller le centre de commande HES'],['Access is disabled until the operator configures the local token file.','دسترسی تا زمان تنظیم فایل رمز محلی توسط مدیر غیرفعال است.','Der Zugriff bleibt deaktiviert, bis der Betreiber die lokale Token-Datei konfiguriert.','L’accès reste désactivé jusqu’à la configuration du fichier de jeton local par l’opérateur.'],['Ask about status, a decision, the market, journal, news, diagnostics or earlier project checkpoints.','دربارهٔ وضعیت، تصمیم، بازار، ژورنال، اخبار، عیب‌یابی یا چک‌پوینت‌های قبلی پروژه بپرس.','Frage nach Status, Entscheidung, Markt, Journal, Nachrichten, Diagnose oder früheren Projekt-Checkpoints.','Interrogez le statut, une décision, le marché, le journal, les actualités, les diagnostics ou les anciens checkpoints du projet.'],['Response language','زبان پاسخ','Antwortsprache','Langue de réponse'],['Auto · match message','خودکار · مطابق زبان پیام','Automatisch · Sprache der Nachricht','Auto · langue du message'],['Message HES Trade AI','پیام به HES Trade AI','Nachricht an HES Trade AI','Message à HES Trade AI'],['Send','ارسال','Senden','Envoyer'],['Lock','قفل','Sperren','Verrouiller'],['Clear local memory','پاک‌کردن حافظهٔ محلی','Lokalen Speicher löschen','Effacer la mémoire locale'],['Local model is disabled; deterministic Mother chat remains active.','مدل محلی خاموش است؛ گفت‌وگوی قطعی Mother فعال می‌ماند.','Lokales Modell ist deaktiviert; der deterministische Mother-Chat bleibt aktiv.','Le modèle local est désactivé ; le chat déterministe Mother reste actif.'],['Safety boundary','مرز ایمنی','Sicherheitsgrenze','Limite de sécurité'],['HES Trade AI uses the local model only for language and intent routing; Mother evidence remains authoritative. Gate.io Public Spot BTC_USDT remains the sole analysis source. Execution, account access and all write actions remain disabled.','HES Trade AI از مدل محلی فقط برای زبان و تشخیص نیت استفاده می‌کند؛ شواهد Mother مرجع اصلی است. Gate.io Public Spot BTC_USDT تنها منبع تحلیل باقی می‌ماند. اجرا، دسترسی حساب و همهٔ عملیات نوشتن غیرفعال‌اند.','HES Trade AI nutzt das lokale Modell nur für Sprache und Intent-Routing; Mother-Nachweise bleiben maßgeblich. Gate.io Public Spot BTC_USDT bleibt die einzige Analysequelle. Ausführung, Kontozugriff und alle Schreibaktionen bleiben deaktiviert.','HES Trade AI utilise le modèle local uniquement pour le langage et le routage des intentions ; les preuves Mother restent la référence. Gate.io Public Spot BTC_USDT reste l’unique source d’analyse. L’exécution, l’accès au compte et toutes les écritures restent désactivés.'],['مثلاً: چرا تصمیم مادر عدم ترید است؟','مثلاً: چرا تصمیم مادر عدم ترید است؟','Zum Beispiel: Warum lautet die Mother-Entscheidung NO_TRADE?','Exemple : pourquoi la décision Mother est-elle NO_TRADE ?'],['News','اخبار','Nachrichten','Actualités'],['Safety','ایمنی','Sicherheit','Sécurité'],['Journal','ژورنال','Journal','Journal'],
 ['Market overview · Gate.io','نمای کلی بازار · Gate.io','Marktübersicht · Gate.io','Aperçu du marché · Gate.io'],['Symbol','نماد','Symbol','Symbole'],['Timeframe','بازهٔ زمانی','Zeitrahmen','Unité de temps'],['Refresh data','به‌روزرسانی داده‌ها','Daten aktualisieren','Actualiser les données'],['Canonical persisted global feed','فید جهانی مرجع و ذخیره‌شده','Kanonischer gespeicherter globaler Feed','Flux mondial canonique enregistré'],['Last closed close','قیمت بسته‌شدن آخرین کندل','Schlusskurs der letzten Kerze','Clôture de la dernière bougie'],['Last closed candle (UTC)','زمان آخرین کندل بسته‌شده (UTC)','Zeit der letzten geschlossenen Kerze (UTC)','Heure de la dernière bougie clôturée (UTC)'],['Source volume (unchanged)','حجم منبع (بدون تغییر)','Quellvolumen (unverändert)','Volume source (inchangé)'],['Closed candles','کندل‌های بسته‌شده','Geschlossene Kerzen','Bougies clôturées'],
 ['Chart overlays','اندیکاتورهای روی نمودار','Chart-Overlays','Superpositions du graphique'],
 ['Waiting for provenance-bound indicator series…','در انتظار سری اندیکاتورهای متصل به منشأ داده…','Warte auf herkunftsgebundene Indikatorreihen…','En attente des séries d’indicateurs liées à la provenance…'],
 ['Native indicators · same Gate.io batch','اندیکاتورهای بومی · همان بستهٔ Gate.io','Native Indikatoren · derselbe Gate.io-Datensatz','Indicateurs natifs · même lot Gate.io'],
 ['Descriptive indicators','اندیکاتورهای توصیفی','Beschreibende Indikatoren','Indicateurs descriptifs'],
 ['EMA (20)','EMA (20)','EMA (20)','EMA (20)'],['VWAP (20)','VWAP (20)','VWAP (20)','VWAP (20)'],
 ['ATR','ATR','ATR','ATR'],['Realized volatility','نوسان تحقق‌یافته','Realisierte Volatilität','Volatilité réalisée'],
 ['Volume ratio','نسبت حجم','Volumenverhältnis','Ratio de volume'],['Market regime','رژیم بازار','Marktregime','Régime de marché'],
 ['Waiting for the same validated Gate.io candle batch…','در انتظار همان بستهٔ کندل اعتبارسنجی‌شدهٔ Gate.io…','Warte auf denselben validierten Gate.io-Kerzendatensatz…','En attente du même lot de bougies Gate.io validé…'],
 ['Descriptive only · no independent signal or trade authorization.','صرفاً توصیفی · بدون سیگنال مستقل یا مجوز معامله.','Nur beschreibend · keine unabhängige Signal- oder Handelsfreigabe.','Descriptif uniquement · aucun signal indépendant ni autorisation de trade.'],
 ['Loading validated closed candles…','در حال بارگذاری کندل‌های بسته‌شدهٔ اعتبارسنجی‌شده…','Validierte geschlossene Kerzen werden geladen…','Chargement des bougies clôturées validées…'],
 ['Multi-Timeframe Alignment · Precision Entry','هم‌ترازی چندبازه‌ای · ورود دقیق','Multi-Timeframe-Abgleich · Präzisionseinstieg','Alignement multi-unités · Entrée précise'],['4H data','دادهٔ 4H','4H-Daten','Données 4H'],['1H data','دادهٔ 1H','1H-Daten','Données 1H'],['15M setup gate','گیت موقعیت 15M','15M-Setup-Gate','Validation du setup 15M'],['1M feed','فید 1M','1M-Feed','Flux 1M'],['Precision Entry','ورود دقیق','Präzisionseinstieg','Entrée précise'],['Risk Gate','گیت ریسک','Risiko-Gate','Filtre de risque'],['Waiting for validated multi-timeframe evidence…','در انتظار شواهد اعتبارسنجی‌شدهٔ چندبازه‌ای…','Warte auf validierte Multi-Timeframe-Nachweise…','En attente de preuves multi-unités validées…'],['Advisory only · execution disabled','صرفاً جهت اطلاع · اجرا غیرفعال است','Nur Hinweis · Ausführung deaktiviert','À titre indicatif · exécution désactivée'],
 ['The 15M setup remains authoritative. The 1M layer cannot create a trade, change direction, bypass Risk Gate, or submit orders. Missing/stale candles, missing provenance-bound entry context, or unapproved setup means BLOCKED / NO_TRADE.','ستاپ 15M مرجع اصلی باقی می‌ماند. لایهٔ 1M نمی‌تواند معامله‌ای ایجاد کند، جهت را تغییر دهد، گیت ریسک را دور بزند یا سفارشی ثبت کند. نبودن یا قدیمی‌بودن کندل‌ها، نبود زمینهٔ ورود متصل به منشأ داده یا تأیید‌نشدن ستاپ به معنی BLOCKED / NO_TRADE است.','Das 15M-Setup bleibt maßgeblich. Die 1M-Ebene kann keinen Trade erzeugen, die Richtung ändern, das Risiko-Gate umgehen oder Orders senden. Fehlende oder veraltete Kerzen, fehlender herkunftsgebundener Einstiegskontext oder ein nicht freigegebenes Setup bedeuten BLOCKED / NO_TRADE.','Le setup 15M reste prioritaire. La couche 1M ne peut ni créer une transaction, ni changer de direction, ni contourner le filtre de risque, ni envoyer d’ordres. Des bougies absentes ou périmées, un contexte d’entrée sans provenance ou un setup non approuvé signifient BLOCKED / NO_TRADE.'],
 ['Canonical Strategy V2 · Paper evaluator','استراتژی مرجع V2 · ارزیاب آزمایشی','Kanonische Strategie V2 · Paper-Evaluator','Stratégie canonique V2 · Évaluateur simulé'],['Canonical decision','تصمیم مرجع','Kanonische Entscheidung','Décision canonique'],['Evidence status','وضعیت شواهد','Nachweisstatus','État des preuves'],['Checking report…','در حال بررسی گزارش…','Bericht wird geprüft…','Vérification du rapport…'],['Market regime','رژیم بازار','Marktregime','Régime de marché'],['Policy version','نسخهٔ سیاست','Richtlinienversion','Version de la politique'],['Paper outcomes','نتایج معاملات آزمایشی','Paper-Ergebnisse','Résultats simulés'],['Decision journal','ژورنال تصمیم‌ها','Entscheidungsjournal','Journal des décisions'],['Waiting for the canonical V2 evaluator report…','در انتظار گزارش ارزیاب مرجع V2…','Warte auf den kanonischen V2-Evaluatorbericht…','En attente du rapport de l’évaluateur canonique V2…'],['Gate.io data only · execution disabled','فقط دادهٔ Gate.io · اجرا غیرفعال است','Nur Gate.io-Daten · Ausführung deaktiviert','Données Gate.io uniquement · exécution désactivée'],['This panel is a read-only projection of the existing Strategy Policy V2 evaluator and canonical journal. It does not calculate a second strategy or submit orders.','این پنل نمای فقط‌خواندنی از ارزیاب موجود Strategy Policy V2 و ژورنال مرجع است. استراتژی دومی محاسبه نمی‌کند و سفارشی ثبت نمی‌کند.','Dieses Panel ist eine schreibgeschützte Ansicht des vorhandenen Strategy-Policy-V2-Evaluators und des kanonischen Journals. Es berechnet keine zweite Strategie und sendet keine Orders.','Ce panneau est une vue en lecture seule de l’évaluateur Strategy Policy V2 existant et du journal canonique. Il ne calcule pas une seconde stratégie et n’envoie aucun ordre.'],
 ['Mother Orchestrator · canonical V2 evidence chain','هماهنگ‌کنندهٔ مادر · زنجیرهٔ شواهد مرجع V2','Mother-Orchestrator · kanonische V2-Nachweiskette','Orchestrateur Mother · chaîne de preuves canonique V2'],['Strategy-family paper lane','مسیر سایهٔ خانوادهٔ استراتژی','Strategie-Familien-Papierpfad','Voie de simulation des familles de stratégies'],['Waiting for strategy-family shadow evidence…','در انتظار شواهد سایهٔ خانواده‌های استراتژی…','Warte auf Shadow-Nachweise der Strategiefamilien…','En attente des preuves simulées des familles de stratégies…'],['Orchestration','هماهنگ‌سازی','Orchestrierung','Orchestration'],['Independent witness','شاهد مستقل','Unabhängiger Zeuge','Témoin indépendant'],['Trace / audit','ردیابی / ممیزی','Trace / Audit','Trace / audit'],['Waiting for live Gate.io data and runtime specialist evaluation…','در انتظار دادهٔ زندهٔ Gate.io و ارزیابی متخصصان اجرایی…','Warte auf Live-Gate.io-Daten und Laufzeitbewertung der Spezialisten…','En attente des données Gate.io en direct et de l’évaluation des spécialistes…'],['No verified orchestration stages.','هیچ مرحلهٔ هماهنگ‌سازی تأییدشده‌ای وجود ندارد.','Keine verifizierten Orchestrierungsphasen.','Aucune étape d’orchestration vérifiée.'],['Observation only · execution disabled','صرفاً مشاهده · اجرا غیرفعال است','Nur Beobachtung · Ausführung deaktiviert','Observation uniquement · exécution désactivée'],['Mother runs the seven HES specialist evaluators plus a same-snapshot consensus resolver against the current validated Gate.io snapshot. It uses the shared persisted data path and cannot authorize orders.','Mother هفت ارزیاب تخصصی HES و یک حل‌کنندهٔ اجماع با تصویر یکسان را روی آخرین دادهٔ اعتبارسنجی‌شدهٔ Gate.io اجرا می‌کند. از مسیر مشترک دادهٔ ذخیره‌شده استفاده می‌کند و مجوز ثبت سفارش ندارد.','Mother führt die sieben HES-Fachspezialisten plus einen Konsensresolver auf demselben validierten Gate.io-Snapshot aus. Sie verwendet denselben gespeicherten Datenpfad und kann keine Orders autorisieren.','Mother exécute les sept spécialistes HES et un arbitre de consensus sur le même instantané Gate.io validé. Elle utilise le chemin de données persistant partagé et ne peut pas autoriser d’ordres.'],
 ['News Radar · read-only evidence','رادار اخبار · شواهد فقط‌خواندنی','News-Radar · Nachweise nur lesbar','Radar d’actualités · preuves en lecture seule'],['Monitor','پایشگر','Überwachung','Surveillance'],['Qualified coverage','پوشش تأییدشده','Qualifizierte Abdeckung','Couverture qualifiée'],['Sources OK / empty / failed','منابع سالم / خالی / ناموفق','Quellen OK / leer / fehlgeschlagen','Sources OK / vides / en échec'],['International / domestic / venue','بین‌المللی / داخلی / صرافی','International / Inland / Handelsplatz','International / national / plateforme'],['Fresh / aging / stale / future / empty / failed / unknown','تازه / در حال کهنگی / قدیمی / آینده / خالی / ناموفق / نامشخص','Aktuell / alternd / veraltet / zukünftig / leer / fehlgeschlagen / unbekannt','Récent / vieillissant / périmé / futur / vide / échec / inconnu'],['Last poll (UTC)','آخرین بررسی (UTC)','Letzte Abfrage (UTC)','Dernière vérification (UTC)'],['Waiting for verified news evidence…','در انتظار شواهد تأییدشدهٔ اخبار…','Warte auf verifizierte Nachrichtenbelege…','En attente de preuves d’actualités vérifiées…'],['News does not originate trade direction or authorize execution.','اخبار جهت معامله را تعیین نمی‌کند و مجوز اجرا صادر نمی‌کند.','Nachrichten bestimmen keine Handelsrichtung und autorisieren keine Ausführung.','Les actualités ne déterminent pas le sens du trade et n’autorisent pas l’exécution.'],['No verified headlines loaded.','هیچ تیتر تأییدشده‌ای بارگذاری نشده است.','Keine verifizierten Schlagzeilen geladen.','Aucun titre vérifié chargé.'],['Per-source health and freshness','سلامت و تازگی هر منبع','Status und Aktualität je Quelle','État et fraîcheur par source'],['No per-source health loaded.','وضعیت سلامت منابع بارگذاری نشده است.','Keine Quellenstatusdaten geladen.','Aucun état de source chargé.'],['Context only · no trade authorization','صرفاً زمینهٔ تحلیلی · بدون مجوز معامله','Nur Kontext · keine Handelsfreigabe','Contexte uniquement · aucune autorisation de trade'],['Gate.io remains the sole live market-data source. Gate.io announcements are venue-operational news only; candles, indicators and chart data never come from news feeds. News coverage is explicitly partial where shown.','Gate.io تنها منبع زندهٔ دادهٔ بازار باقی می‌ماند. اطلاعیه‌های Gate.io فقط اخبار عملیاتی صرافی هستند؛ کندل‌ها، اندیکاتورها و دادهٔ نمودار هرگز از فید اخبار دریافت نمی‌شوند. هرجا پوشش اخبار ناقص باشد، صریحاً نمایش داده می‌شود.','Gate.io bleibt die einzige Live-Marktdatenquelle. Gate.io-Mitteilungen sind ausschließlich betriebliche Handelsplatzmeldungen; Kerzen, Indikatoren und Chartdaten stammen niemals aus News-Feeds. Eine unvollständige Nachrichtenabdeckung wird ausdrücklich angezeigt.','Gate.io reste l’unique source de données de marché en direct. Les annonces Gate.io sont uniquement des informations opérationnelles de la plateforme ; les bougies, indicateurs et données du graphique ne proviennent jamais des flux d’actualités. Toute couverture partielle est explicitement indiquée.'],
 ['Decision and safety gates','گیت‌های تصمیم و ایمنی','Entscheidungs- und Sicherheitsprüfungen','Filtres de décision et de sécurité'],['Execution: disabled','اجرا: غیرفعال','Ausführung: deaktiviert','Exécution : désactivée'],['This dashboard has no order-submit route. A global chart price is not an executable venue quote. Symbol mapping, venue filters, spread/slippage, risk approval, idempotency and fill reconciliation must pass before a venue adapter can be enabled.','این داشبورد هیچ مسیری برای ثبت سفارش ندارد. قیمت نمودار جهانی، قیمت قابل‌اجرا در صرافی نیست. پیش از فعال‌سازی آداپتور صرافی، نگاشت نماد، فیلترهای صرافی، اسپرد/لغزش، تأیید ریسک، جلوگیری از اجرای تکراری و تطبیق معاملات انجام‌شده باید تأیید شوند.','Dieses Dashboard besitzt keine Order-Schnittstelle. Ein globaler Chartpreis ist kein ausführbarer Handelsplatzkurs. Symbolzuordnung, Handelsplatzfilter, Spread/Slippage, Risikofreigabe, Idempotenz und Fill-Abgleich müssen bestanden sein, bevor ein Handelsplatzadapter aktiviert werden kann.','Ce tableau de bord ne dispose d’aucune route d’envoi d’ordres. Le prix d’un graphique global n’est pas un cours exécutable sur une plateforme. Le mappage du symbole, les filtres de plateforme, le spread/glissement, l’approbation du risque, l’idempotence et le rapprochement des exécutions doivent être validés avant l’activation d’un adaptateur.'],['Decision mode','حالت تصمیم','Entscheidungsmodus','Mode de décision'],['Account access','دسترسی حساب','Kontozugriff','Accès au compte'],['None','هیچ‌کدام','Keiner','Aucun'],['Order actions','عملیات سفارش','Orderaktionen','Actions sur les ordres'],['Disabled','غیرفعال','Deaktiviert','Désactivé'],['Trade Journal · Decision & Learning Evidence','ژورنال معاملات · شواهد تصمیم و یادگیری','Trade-Journal · Entscheidungs- und Lernnachweise','Journal de trading · preuves de décision et d’apprentissage'],['Immutable forward decisions only. Executed trades and realized outcomes are not inferred from a signal.','فقط تصمیم‌های آینده‌نگرِ تغییرناپذیر. معاملات اجراشده و نتایج تحقق‌یافته از روی سیگنال حدس زده نمی‌شوند.','Nur unveränderliche Forward-Entscheidungen. Ausgeführte Trades und realisierte Ergebnisse werden nicht aus einem Signal abgeleitet.','Uniquement des décisions prospectives immuables. Les trades exécutés et les résultats réalisés ne sont pas déduits d’un signal.'],['Refresh journal','به‌روزرسانی ژورنال','Journal aktualisieren','Actualiser le journal'],['Loading journal…','در حال بارگذاری ژورنال…','Journal wird geladen…','Chargement du journal…'],['Latest immutable forward decision events and their evidence references','آخرین رویدادهای تصمیم آینده‌نگرِ تغییرناپذیر و ارجاعات شواهد آن‌ها','Neueste unveränderliche Forward-Entscheidungsereignisse und ihre Nachweisreferenzen','Derniers événements de décision prospective immuables et leurs références de preuve'],['Time (UTC)','زمان (UTC)','Zeit (UTC)','Heure (UTC)'],['Decision','تصمیم','Entscheidung','Décision'],['Gate / reason','گیت / دلیل','Gate / Grund','Filtre / motif'],['Outcome','نتیجه','Ergebnis','Résultat'],['Evidence','شواهد','Nachweis','Preuve'],['No journal entries loaded.','هیچ ورودی‌ای در ژورنال بارگذاری نشده است.','Keine Journaleinträge geladen.','Aucune entrée de journal chargée.'],['Charts powered by','نمودارها با فناوری','Diagramme unterstützt von','Graphiques fournis par'],
 ['Fetching and validating closed reference candles…','دریافت و اعتبارسنجی کندل‌های مرجع بسته‌شده…','Geschlossene Referenzkerzen werden abgerufen und validiert…','Récupération et validation des bougies de référence clôturées…'],['Market data unavailable','دادهٔ بازار در دسترس نیست','Marktdaten nicht verfügbar','Données de marché indisponibles'],['No closed candles returned','هیچ کندل بسته‌شده‌ای دریافت نشد','Keine geschlossenen Kerzen zurückgegeben','Aucune bougie clôturée reçue'],['Verifying immutable decision journal…','در حال بررسی ژورنال تصمیم تغییرناپذیر…','Unveränderliches Entscheidungsjournal wird geprüft…','Vérification du journal de décision immuable…'],['Journal unavailable','ژورنال در دسترس نیست','Journal nicht verfügbar','Journal indisponible'],['VERIFIED · Journal is empty.','VERIFIED · ژورنال خالی است.','VERIFIED · Journal ist leer.','VERIFIED · Le journal est vide.'],['No gate reason codes supplied','کد دلیلی برای گیت ارائه نشده است','Keine Gate-Begründungscodes angegeben','Aucun code de motif de filtre fourni'],['No verified stages.','هیچ مرحلهٔ تأییدشده‌ای وجود ندارد.','Keine verifizierten Phasen.','Aucune étape vérifiée.'],['No sufficiently relevant, verified headlines in the current snapshot.','در تصویر فعلی، تیتر تأییدشده و به‌اندازهٔ کافی مرتبطی وجود ندارد.','Im aktuellen Snapshot gibt es keine ausreichend relevanten, verifizierten Schlagzeilen.','Aucun titre vérifié suffisamment pertinent dans l’instantané actuel.'],['News evidence unavailable or stale.','شواهد اخبار در دسترس نیست یا قدیمی است.','Nachrichtenbelege sind nicht verfügbar oder veraltet.','Les preuves d’actualités sont indisponibles ou périmées.'],['Per-source freshness unavailable.','اطلاعات تازگی هر منبع در دسترس نیست.','Quellenaktualität nicht verfügbar.','Fraîcheur par source indisponible.'],['No fresh verified news snapshot; no directional inference or execution.','تصویر تازه و تأییدشده‌ای از اخبار وجود ندارد؛ هیچ استنباط جهت‌دار یا اجرایی انجام نمی‌شود.','Kein aktueller verifizierter Nachrichten-Snapshot; keine Richtungsableitung oder Ausführung.','Aucun instantané d’actualités récent et vérifié ; aucune déduction directionnelle ni exécution.'],['Canonical V2 evidence is unavailable or invalid. No stale values or alternate strategy are substituted; execution remains disabled.','شواهد مرجع V2 در دسترس نیست یا معتبر نیست. دادهٔ قدیمی یا استراتژی جایگزین استفاده نمی‌شود؛ اجرا غیرفعال می‌ماند.','Kanonische V2-Nachweise sind nicht verfügbar oder ungültig. Es werden keine veralteten Werte oder Ersatzstrategien verwendet; die Ausführung bleibt deaktiviert.','Les preuves canoniques V2 sont indisponibles ou invalides. Aucune valeur périmée ni stratégie de remplacement n’est utilisée ; l’exécution reste désactivée.'],['The live Mother runtime could not verify the current Gate.io data and specialist chain. Execution remains disabled.','ممیزی Mother نتوانست گزارش Strategy V2 و رویداد ژورنال متناظر را تأیید کند. اجرا غیرفعال می‌ماند.','Das Mother-Audit konnte keinen passenden Strategy-V2-Bericht/Journaleintrag verifizieren. Die Ausführung bleibt deaktiviert.','L’audit Mother n’a pas pu vérifier un rapport Strategy V2 et un événement de journal correspondants. L’exécution reste désactivée.'],['No verified orchestration stages; no stale values substituted.','هیچ مرحلهٔ هماهنگ‌سازی تأییدشده‌ای وجود ندارد؛ دادهٔ قدیمی جایگزین نمی‌شود.','Keine verifizierten Orchestrierungsphasen; keine veralteten Werte eingesetzt.','Aucune étape d’orchestration vérifiée ; aucune valeur périmée substituée.'],['No per-source health loaded.','وضعیت سلامت منابع بارگذاری نشده است.','Keine Quellenstatusdaten geladen.','Aucun état de source chargé.'],
  ['Language','زبان','Sprache','Langue'],['Dashboard language','زبان داشبورد','Dashboard-Sprache','Langue du tableau de bord'],['Candlestick chart','نمودار کندلی','Kerzenchart','Graphique en chandeliers'],
 ['The chart reads the same validated persisted Gate.io candles through the canonical global-market reader used by the analysis input path; the dashboard does not make a second REST candle request. This is a single public venue source, not a cross-venue consolidated index. It is read-only; feature output is descriptive and does not authorize strategy or execution. Only fully closed, fresh, validated bars are displayed. Base and quote volume fields follow Gate.io\'s documented candlestick schema and are shown unchanged; trade count and taker-buy flow are unavailable. If the source is unavailable or stale, the chart fails closed.','نمودار همان کندل‌های بسته‌شده و اعتبارسنجی‌شدهٔ Gate.io را از طریق خوانشگر مرجع دادهٔ جهانی که در مسیر ورودی تحلیل استفاده می‌شود می‌خواند؛ داشبورد درخواست REST جداگانه‌ای برای کندل‌ها ارسال نمی‌کند. این فقط یک منبع عمومی از یک صرافی است، نه شاخص تجمیعی چندصرافی. داشبورد فقط‌خواندنی است؛ خروجی ویژگی‌ها صرفاً توصیفی است و مجوزی برای استراتژی یا اجرا صادر نمی‌کند. فقط کندل‌های کاملاً بسته‌شده، تازه و اعتبارسنجی‌شده نمایش داده می‌شوند. حجم پایه و مظنه مطابق ساختار مستند کندل Gate.io بدون تغییر نمایش داده می‌شود؛ تعداد معاملات و جریان خرید تیکر در دسترس نیست. اگر منبع در دسترس نباشد یا داده قدیمی باشد، نمودار با حالت ایمن متوقف می‌شود.','Das Diagramm liest dieselben validierten, gespeicherten Gate.io-Kerzen über den kanonischen globalen Marktdaten-Reader, der auch im Analyse-Eingabepfad verwendet wird; das Dashboard stellt keine zweite REST-Kerzenanfrage. Dies ist eine einzelne öffentliche Handelsplatzquelle und kein handelsplatzübergreifender konsolidierter Index. Die Ansicht ist schreibgeschützt; Feature-Ausgaben sind beschreibend und autorisieren weder Strategie noch Ausführung. Angezeigt werden nur vollständig geschlossene, aktuelle und validierte Kerzen. Basis- und Kursvolumen werden gemäß dem dokumentierten Gate.io-Kerzenschema unverändert angezeigt; Trade-Anzahl und Taker-Buy-Flow sind nicht verfügbar. Ist die Quelle nicht verfügbar oder veraltet, wird das Diagramm sicher gesperrt.','Le graphique lit les mêmes bougies Gate.io clôturées, enregistrées et validées via le lecteur canonique des données de marché globales utilisé par le chemin d’entrée de l’analyse ; le tableau de bord n’effectue pas de seconde requête REST pour les bougies. Il s’agit d’une seule source publique de plateforme, et non d’un indice consolidé multi-plateformes. L’interface est en lecture seule ; les résultats des indicateurs sont descriptifs et n’autorisent ni stratégie ni exécution. Seules les bougies entièrement clôturées, récentes et validées sont affichées. Les volumes de base et de cotation suivent sans modification le schéma documenté des chandeliers Gate.io ; le nombre de transactions et le flux d’achats taker ne sont pas disponibles. Si la source est indisponible ou périmée, le graphique se bloque par sécurité.'],
 ['Source: ','منبع: ','Quelle: ','Source : '],['latest age ','سن آخرین داده ','Alter der letzten Kerze ','ancienneté '],['volume unchanged','حجم بدون تغییر','Volumen unverändert','volume inchangé'],['decision events','رویداد تصمیم','Entscheidungsereignisse','événements de décision'],['total journal records','کل رکوردهای ژورنال','Journaldatensätze insgesamt','enregistrements du journal au total'],[' (showing newest 50)',' (نمایش ۵۰ مورد جدیدتر)',' (neueste 50 werden angezeigt)',' (50 plus récents affichés)'],['outcomes not inferred','نتایج حدس زده نمی‌شوند','Ergebnisse werden nicht abgeleitet','les résultats ne sont pas déduits'],['No explicit news flags; context only.','هیچ هشدار صریح خبری وجود ندارد؛ صرفاً زمینهٔ تحلیلی.','Keine expliziten Nachrichtenhinweise; nur Kontext.','Aucun signalement explicite dans les actualités ; contexte uniquement.'],['No headline','بدون تیتر','Keine Schlagzeile','Aucun titre'],['Unknown source','منبع نامشخص','Unbekannte Quelle','Source inconnue'],['Untitled','بدون عنوان','Ohne Titel','Sans titre'],['Publication time unverified','زمان انتشار تأیید نشده','Veröffentlichungszeit nicht verifiziert','Heure de publication non vérifiée'],['no publication timestamp','بدون زمان انتشار','Kein Veröffentlichungszeitpunkt','Aucun horodatage de publication'],['age unknown','سن نامشخص','Alter unbekannt','ancienneté inconnue'],['scope unknown','دامنه نامشخص','Bereich unbekannt','périmètre inconnu'],['transport ','انتقال ','Transport ','transport '],['freshness ','تازگی ','Aktualität ','fraîcheur '],['not available','در دسترس نیست','nicht verfügbar','indisponible'],['impact ','اثر ','Auswirkung ','impact '],['h old','ساعت قبل','Std. alt','h'],['Live snapshot ','تصویر زنده ','Live-Snapshot ','Instantané en direct '],['witness verified','شاهد تأیید شد','Zeuge verifiziert','témoin vérifié'],['witness not verified','شاهد تأیید نشد','Zeuge nicht verifiziert','témoin non vérifié'],['No stale values substituted.','مقادیر قدیمی جایگزین نشده‌اند.','Keine veralteten Werte eingesetzt.','Aucune valeur périmée substituée.'],['No stale values or alternate strategy are substituted; execution remains disabled.','هیچ مقدار قدیمی یا استراتژی جایگزینی استفاده نمی‌شود؛ اجرا غیرفعال باقی می‌ماند.','Es werden keine veralteten Werte oder Ersatzstrategien verwendet; die Ausführung bleibt deaktiviert.','Aucune valeur périmée ni stratégie de remplacement n’est utilisée ; l’exécution reste désactivée.'],['chart library did not load; check network/CDN policy','کتابخانهٔ نمودار بارگذاری نشد؛ اتصال شبکه یا سیاست CDN را بررسی کنید','Diagrammbibliothek konnte nicht geladen werden; Netzwerk- oder CDN-Richtlinie prüfen','La bibliothèque graphique n’a pas chargé ; vérifiez le réseau ou la politique CDN'],['No journal rows shown','هیچ ردیف ژورنالی نمایش داده نشد','Keine Journalzeilen angezeigt','Aucune ligne du journal affichée'],
  ['Checking…','در حال بررسی…','Wird geprüft…','Vérification…'],['Set ','تنظیم کنید ','Setzen Sie ','Définissez '],['No entries are invented.','هیچ ورودی‌ای ساخته یا جعل نمی‌شود.','Es werden keine Einträge erfunden.','Aucune entrée n’est inventée.'],['All observation stages completed; execution remains unauthorized.','تمام مراحل مشاهده تکمیل شده‌اند؛ اجرا همچنان مجاز نیست.','Alle Beobachtungsphasen sind abgeschlossen; die Ausführung bleibt nicht autorisiert.','Toutes les étapes d’observation sont terminées ; l’exécution reste non autorisée.'],['Mother evidence unavailable','شواهد Mother در دسترس نیست','Mother-Nachweise nicht verfügbar','Preuves Mother indisponibles'],['News monitor unavailable','پایشگر اخبار در دسترس نیست','News-Überwachung nicht verfügbar','Surveillance des actualités indisponible'],['Multi-timeframe evidence unavailable','شواهد چندبازه‌ای در دسترس نیست','Multi-Timeframe-Nachweise nicht verfügbar','Preuves multi-unités indisponibles'],['bars','کندل','Kerzen','bougies'],['decisions','تصمیم','Entscheidungen','décisions'],['Journal unavailable','ژورنال در دسترس نیست','Journal nicht verfügbar','Journal indisponible']
  ['Indicators / اسیلاتورها','اندیکاتورها و اسیلاتورها','Indikatoren / Oszillatoren','Indicateurs / oscillateurs'],
  ['Technical Intelligence · هوش اندیکاتوری تطبیقی','هوش فنی · هوش اندیکاتوری تطبیقی','Technische Intelligenz · adaptive Indikatoren','Intelligence technique · indicateurs adaptatifs'],
  ['Read-only research · Gate.io Public Spot · 15m setup authority · 1m precision only · 1h/4h context. Regime evidence share is not a predictive probability.','پژوهش فقط‌خواندنی · بازار نقدی Gate.io · مرجع ستاپ 15 دقیقه · دقت ورود 1 دقیقه · زمینه 1 و 4 ساعت. سهم شواهد رژیم، احتمال پیش‌بینی نیست.','Nur-Lese-Forschung · Gate.io Public Spot · 15m-Setup maßgeblich · 1m nur Präzision · 1h/4h Kontext. Der Regime-Evidenzanteil ist keine Prognosewahrscheinlichkeit.','Recherche en lecture seule · Gate.io Spot · setup 15 min de référence · précision 1 min uniquement · contexte 1h/4h. La part de preuve du régime n’est pas une probabilité prédictive.'],
  ['Engine status','وضعیت موتور','Engine-Status','État du moteur'],
  ['Regime alignment','هم‌راستایی رژیم','Regime-Abgleich','Alignement du régime'],
  ['Source','منبع','Quelle','Source'],
  ['4H context','زمینه 4 ساعته','4H-Kontext','Contexte 4H'],
  ['1H context','زمینه 1 ساعته','1H-Kontext','Contexte 1H'],
  ['15M setup','ستاپ 15 دقیقه','15M-Setup','Setup 15 min'],
  ['1M precision','دقت 1 دقیقه','1M-Präzision','Précision 1 min'],
  ['Indicator detail timeframe','بازه زمانی جزئیات اندیکاتورها','Zeitrahmen für Indikatordetails','Unité de temps des détails des indicateurs'],
  ['15m · setup authority','15 دقیقه · مرجع ستاپ','15m · Setup maßgeblich','15 min · setup de référence'],
  ['4h · context','4 ساعت · زمینه','4h · Kontext','4h · contexte'],
  ['1h · context','1 ساعت · زمینه','1h · Kontext','1h · contexte'],
  ['1m · precision only','1 دقیقه · صرفاً دقت ورود','1m · nur Präzision','1 min · précision uniquement'],
  ['Refresh indicators','به‌روزرسانی اندیکاتورها','Indikatoren aktualisieren','Actualiser les indicateurs'],
  ['Waiting for provenance-bound indicator evidence…','در انتظار شواهد اندیکاتوری دارای منشأ معتبر…','Warte auf herkunftsgebundene Indikatornachweise…','En attente de preuves d’indicateurs liées à leur provenance…'],
  ['Waiting for regime-adaptive indicator profile…','در انتظار نمایه اندیکاتوری تطبیقی رژیم…','Warte auf regimeadaptives Indikatorprofil…','En attente du profil d’indicateurs adaptatif au régime…'],
  ['Family','خانواده','Familie','Famille'],
  ['Indicator','اندیکاتور','Indikator','Indicateur'],
  ['Value','مقدار','Wert','Valeur'],
  ['Status / reason','وضعیت / دلیل','Status / Grund','Statut / motif'],
  ['No indicator evidence loaded.','شواهد اندیکاتوری بارگذاری نشده است.','Keine Indikatornachweise geladen.','Aucune preuve d’indicateur chargée.'],
  ['Research-only · no signal or policy authority','صرفاً پژوهشی · بدون اختیار سیگنال یا سیاست','Nur Forschung · keine Signal- oder Richtlinienautorität','Recherche uniquement · aucune autorité de signal ou de politique'],
  ['Indicators are grouped to avoid double-counting correlated evidence. Missing volume semantics disables volume-derived indicators only. This panel cannot generate signals, alter strategy thresholds, bypass Risk Gate, write journals, or place orders.','اندیکاتورها برای جلوگیری از شمارش چندباره شواهد هم‌بسته گروه‌بندی شده‌اند. نبود تعریف معتبر حجم فقط اندیکاتورهای مبتنی بر حجم را غیرفعال می‌کند. این پنل نمی‌تواند سیگنال بسازد، آستانه‌های استراتژی را تغییر دهد، گیت ریسک را دور بزند، ژورنال بنویسد یا سفارش ثبت کند.','Indikatoren sind gruppiert, damit korrelierte Nachweise nicht mehrfach gezählt werden. Fehlende Volumensemantik deaktiviert nur volumenbasierte Indikatoren. Dieses Panel kann keine Signale erzeugen, Strategiegrenzen ändern, das Risk Gate umgehen, Journale schreiben oder Orders platzieren.','Les indicateurs sont regroupés pour éviter de compter plusieurs fois des preuves corrélées. Une sémantique de volume manquante désactive uniquement les indicateurs fondés sur le volume. Ce panneau ne peut générer de signaux, modifier les seuils de stratégie, contourner le Risk Gate, écrire dans les journaux ni passer d’ordres.'],
  ['Trend','روند','Trend','Tendance'],
  ['Momentum','شتاب','Momentum','Momentum'],
  ['Volatility','نوسان‌پذیری','Volatilität','Volatilité'],
  ['Volume & Flow','حجم و جریان','Volumen & Fluss','Volume et flux'],
  ['Regime','رژیم','Regime','Régime'],
  ['Regime-adaptive research profile','نمایه پژوهشی تطبیقی رژیم','Regimeadaptives Forschungsprofil','Profil de recherche adaptatif au régime'],
  ['primary:','اصلی:','primär:','principal :'],
  ['unavailable:','در دسترس نیست:','nicht verfügbar:','indisponible :'],
  ['trend continuation and pullback context','زمینه ادامه روند و پولبک','Trendfortsetzung und Pullback-Kontext','contexte de poursuite de tendance et de repli'],
  ['downtrend continuation and rally-fade context','زمینه ادامه روند نزولی و فروش در بازگشت','Fortsetzung des Abwärtstrends und Rally-Fade-Kontext','contexte de poursuite baissière et d’essoufflement du rebond'],
  ['range boundaries and mean-reversion context','مرزهای رنج و زمینه بازگشت به میانگین','Rangegrenzen und Mean-Reversion-Kontext','bornes de range et contexte de retour à la moyenne'],
  ['conflict and regime-transition diagnostics','تشخیص تعارض و گذار رژیم','Konflikt- und Regimewechsel-Diagnostik','diagnostic des conflits et transitions de régime'],
  ['insufficient validated history; no active research profile','تاریخچه معتبر کافی نیست؛ نمایه پژوهشی فعال وجود ندارد','Unzureichende validierte Historie; kein aktives Forschungsprofil','historique validé insuffisant ; aucun profil de recherche actif'],
  ['Evidence share','سهم شواهد','Evidenzanteil','Part de preuve'],
  ['closed bars','کندل بسته','geschlossene Kerzen','bougies clôturées'],
  ['No verified data','داده معتبر موجود نیست','Keine verifizierten Daten','Aucune donnée vérifiée'],
  ['BLOCKED · no verified closed-candle indicator batch for','مسدود · بسته کندل بسته‌شده معتبر برای این بازه وجود ندارد:','BLOCKIERT · kein verifizierter Kerzendatensatz für','BLOQUÉ · aucun lot de bougies clôturées vérifié pour'],
  ['READ ONLY · NO ORDERS','فقط‌خواندنی · بدون سفارش','NUR LESEN · KEINE ORDERS','LECTURE SEULE · AUCUN ORDRE'],
  ['15m canonical setup evidence','شواهد مرجع ستاپ 15 دقیقه','Kanonische 15m-Setup-Nachweise','Preuves canoniques du setup 15 min'],
  ['4H/1H context and 1M precision are descriptive only','زمینه 4 و 1 ساعت و دقت 1 دقیقه صرفاً توصیفی هستند','4H/1H-Kontext und 1M-Präzision sind nur beschreibend','Le contexte 4H/1H et la précision 1M sont uniquement descriptifs']
  ,['Read-only research · Gate.io Public Spot. The initial 15m/1m/1h/4h timeframe-role profile is validated for BTC only; ETH/SOL remain descriptive until their own timeframe profiles pass validation. Regime evidence share is not a predictive probability.','پژوهش فقط‌خواندنی · بازار نقدی Gate.io. نمایه اولیه نقش تایم‌فریم‌های ۱۵ دقیقه، ۱ دقیقه، ۱ ساعت و ۴ ساعت فقط برای BTC اعتبارسنجی شده است؛ ETH و SOL تا زمان اعتبارسنجی مستقل، صرفاً توصیفی هستند. سهم شواهد رژیم احتمال پیش‌بینی نیست.','Nur lesende Forschung · Gate.io Spot. Das anfängliche Rollenprofil für 15m/1m/1h/4h ist nur für BTC validiert; ETH/SOL bleiben beschreibend, bis ihre eigenen Zeitrahmenprofile validiert sind. Der Regime-Evidenzanteil ist keine Prognosewahrscheinlichkeit.','Recherche en lecture seule · Gate.io Spot. Le profil initial des rôles 15m/1m/1h/4h n’est validé que pour BTC ; ETH/SOL restent descriptifs jusqu’à la validation de leurs propres profils temporels. La part de preuve du régime n’est pas une probabilité prédictive.'],
  ['Market chart and indicators follow this symbol; Strategy/Mother decision panels remain BTC-canonical.','نمودار بازار و اندیکاتورها از نماد انتخاب‌شده پیروی می‌کنند؛ پنل‌های تصمیم استراتژی و مادر همچنان بر مبنای BTC هستند.','Marktchart und Indikatoren folgen diesem Symbol; die Entscheidungsbereiche für Strategie/Mother bleiben auf BTC festgelegt.','Le graphique de marché et les indicateurs suivent ce symbole ; les panneaux de décision Strategy/Mother restent centrés sur BTC.'],
  ['DESCRIPTIVE ONLY','صرفاً توصیفی','NUR BESCHREIBEND','DESCRIPTIF UNIQUEMENT'],
  ['SETUP AUTHORITY','مرجع ستاپ','SETUP-AUTORITÄT','AUTORITÉ DE CONFIGURATION'],
  ['PRECISION REFINEMENT','بهبود دقت','PRÄZISIONSVERFEINERUNG','AFFINAGE DE PRÉCISION'],
  ['HIGHER TIMEFRAME CONTEXT','زمینه تایم‌فریم بالاتر','KONTEXT HÖHERER ZEITRAHMEN','CONTEXTE DE TEMPS SUPÉRIEUR'],
  ['Opportunity','فرصت','Chance','Opportunité'],
  ['Opportunity → Performance · evidence funnel','فرصت تا عملکرد · قیف شواهد','Chance → Leistung · Evidenztrichter','Opportunité → performance · entonnoir de preuves'],
  ['Live regime / family','رژیم زنده / خانواده','Aktuelles Regime / Familie','Régime en direct / famille'],
  ['Strategy candidates','کاندیداهای استراتژی','Strategie-Kandidaten','Candidats de stratégie'],
  ['Confirmation passed','عبور از تأیید','Bestätigte Kandidaten','Confirmations réussies'],
  ['Risk approved','تأییدشده توسط ریسک','Vom Risiko freigegeben','Approuvés par le risque'],
  ['Paper preapproval','پیش‌تأیید Paper','Paper-Vorabfreigabe','Préapprobation Paper'],
  ['Outcome records','نتایج ثبت‌شده','Ergebnisdatensätze','Résultats enregistrés'],
  ['Performance eligible','واجد شرایط عملکرد','Performancefähig','Éligibles à la performance'],
  ['Direction split · LONG / SHORT','تفکیک جهت · LONG / SHORT','Richtungsverteilung · LONG / SHORT','Répartition des directions · LONG / SHORT'],
  ['Gate pass / rejection attribution','نسبت عبور / رد در گیت‌ها','Gate-Pass / Ablehnungszuordnung','Attribution des validations / rejets des gates'],
  ['Gate / check','گیت / بررسی','Gate / Prüfung','Gate / vérification'],
  ['Passed','عبورکرده','Bestanden','Validés'],
  ['Rejected','ردشده','Abgelehnt','Rejetés'],
  ['Unknown','نامشخص','Unbekannt','Inconnu'],
  ['Confirmation stage','مرحلهٔ تأیید','Bestätigungsstufe','Étape de confirmation'],
  ['Risk stage','مرحلهٔ ریسک','Risikostufe','Étape de risque'],
  ['Strategy-family scorecard','کارنامهٔ خانواده‌های استراتژی','Strategiefamilien-Kennzahlen','Tableau des familles de stratégies'],
  ['Family / version','خانواده / نسخه','Familie / Version','Famille / version'],
  ['Activation','وضعیت فعال‌سازی','Aktivierung','Activation'],
  ['Candidates','کاندیداها','Kandidaten','Candidats'],
  ['Outcomes','نتایج','Ergebnisse','Résultats'],
  ['Raw W / L','برد / باخت خام','Rohe Gewinne / Verluste','Gains / pertes bruts'],
  ['Eligible','واجد شرایط','Qualifiziert','Éligible'],
  ['Most frequent rejection reasons','پرتکرارترین دلایل رد','Häufigste Ablehnungsgründe','Motifs de rejet les plus fréquents'],
  ['Read-only evidence · no threshold relaxation','شواهد فقط‌خواندنی · بدون کاهش آستانه‌ها','Nur-Lese-Nachweise · keine Lockerung der Schwellenwerte','Preuves en lecture seule · aucun assouplissement des seuils'],
  ['Counts are attributed to their own cohorts; gate reasons can overlap and must not be summed as unique opportunities. Research-only and preapproval outcomes are not performance-eligible. Cost and net-R figures remain assumption-based until independently verified. The 100-outcome milestone is a later evidence requirement, not an operating objective. Risk Gate and live execution remain unchanged.','شمارش‌ها به گروه دادهٔ مربوط به خود منتسب‌اند؛ دلایل گیت ممکن است هم‌پوشانی داشته باشند و نباید به‌عنوان فرصت‌های یکتا جمع شوند. نتایج پژوهشی و پیش‌تأییدشده واجد شرایط سنجش عملکرد نیستند. هزینه و خالص R تا زمان راستی‌آزمایی مستقل مبتنی بر فرض باقی می‌مانند. هدف ۱۰۰ نتیجهٔ حل‌شده، شرط آماریِ بعدی است نه هدف عملیاتی. گیت ریسک و اجرای زنده بدون تغییر می‌مانند.','Zählungen gehören zu ihren jeweiligen Kohorten; Gate-Gründe können sich überschneiden und dürfen nicht als eindeutige Chancen addiert werden. Forschungs- und Vorabfreigabe-Ergebnisse sind nicht performancefähig. Kosten und Netto-R bleiben bis zur unabhängigen Verifizierung annahmenbasiert. 100 aufgelöste Ergebnisse sind eine spätere statistische Evidenzanforderung, kein Betriebsziel. Risiko-Gate und Live-Ausführung bleiben unverändert.','Les comptes appartiennent à leurs cohortes respectives ; les motifs de gate peuvent se chevaucher et ne doivent pas être additionnés comme des opportunités uniques. Les résultats de recherche et de préapprobation ne sont pas éligibles à la performance. Les coûts et le R net restent fondés sur des hypothèses jusqu’à vérification indépendante. Le seuil de 100 résultats résolus est une exigence statistique ultérieure, pas un objectif opérationnel. Le filtre de risque et l’exécution réelle restent inchangés.'],
  ['Live route: ','مسیر زنده: ','Aktuelle Route: ','Route en direct : '],
  ['candidate generation ','تولید کاندیدا ','Kandidatenerzeugung ','Génération de candidats '],
  ['paper candidate generation ','تولید کاندیدای Paper ','Paper-Kandidatenerzeugung ','Génération de candidats Paper '],
  ['AUTHORIZED','مجاز','AUTORISIERT','AUTORISÉ'],
  ['NOT AUTHORIZED','غیرمجاز','NICHT AUTORISIERT','NON AUTORISÉ'],
  ['confirmation ','تأیید ','Bestätigung ','confirmation '],
  ['risk ','ریسک ','Risiko ','risque '],
  ['VERIFIED','تأییدشده','VERIFIZIERT','VÉRIFIÉ'],
  ['BLOCKED','مسدود','BLOCKIERT','BLOQUÉ'],
  ['report age ','سن گزارش ','Berichtsalter ','âge du rapport '],
  ['s · run ','ثانیه · اجرا ','s · Lauf ','s · exécution '],
  ['Mother journal: ','ژورنال Mother: ','Mother-Journal: ','Journal Mother : '],
  [' NO_TRADE decisions · gate attribution: ',' تصمیم NO_TRADE · انتساب گیت: ',' NO_TRADE-Entscheidungen · Gate-Zuordnung: ',' décisions NO_TRADE · attribution des gates : '],
  [' · frequent reason codes (non-exclusive): ',' · کدهای پرتکرار دلیل (غیرانحصاری): ',' · häufige Ursachencodes (nicht exklusiv): ',' · codes de motifs fréquents (non exclusifs) : '],
  ['Preapproval paper: ','Paper پیش‌تأیید: ','Paper-Vorabfreigabe: ','Paper préapprouvé : '],
  [' W / ',' برد / ',' G / ',' V / '],
  [' L · ',' باخت · ',' V · ',' P · '],
  ['% · net R ','% · خالص R ','% · Netto-R ','% · R net '],
  [' (assumption-based). Research-only: ',' (مبتنی بر فرض). فقط پژوهشی: ',' (annahmenbasiert). Nur Forschung: ',' (fondé sur des hypothèses). Recherche uniquement : '],
  ['Performance-eligible resolved: ','نتایج واجد شرایط عملکرد: ','Performancefähige aufgelöste Ergebnisse: ','Résultats résolus éligibles à la performance : '],
  [' · win rate ',' · نرخ برد ',' · Gewinnrate ',' · taux de réussite '],
  ['NOT ESTABLISHED','هنوز اثبات نشده','NICHT NACHGEWIESEN','NON ÉTABLI'],
  ['No rejection reason counts were supplied.','شمارش دلیل رد ارائه نشده است.','Keine Zählung der Ablehnungsgründe vorhanden.','Aucun décompte des motifs de rejet fourni.'],
  ['No unverified or stale rejection reasons are shown.','دلایل ردِ تأییدنشده یا قدیمی نمایش داده نمی‌شوند.','Nicht verifizierte oder veraltete Ablehnungsgründe werden nicht angezeigt.','Les motifs de rejet non vérifiés ou périmés ne sont pas affichés.'],
  ['Active candidates (latest run)','کاندیداهای فعال (آخرین اجرا)','Aktive Kandidaten (letzter Lauf)','Candidats actifs (dernier cycle)'],
  ['Final policy gate','گیت سیاست نهایی','Finales Richtlinien-Gate','Gate de politique finale'],
  ['Range V2 · research-only discovery','کشف فرصت پژوهشی Range V2','Range V2 · reine Forschungs-Erkennung','Détection de recherche Range V2'],
  ['Range setups evaluated (last report)','ستاپ‌های بررسی‌شدهٔ Range (آخرین گزارش)','Ausgewertete Range-Setups (letzter Bericht)','Setups Range évalués (dernier rapport)'],
  ['Range research candidates','کاندیداهای پژوهشی Range','Range-Forschungskandidaten','Candidats de recherche Range'],
  ['Activation / Paper authority','فعال‌سازی / مجوز Paper','Aktivierung / Paper-Berechtigung','Activation / autorisation Paper'],
  ['First failure reason','نخستین دلیل رد','Erster Ablehnungsgrund','Premier motif de rejet'],
  ['Share','سهم','Anteil','Part'],
  ['Waiting for the latest source-verified Range research replay…','در انتظار آخرین بازپخش پژوهشی Range با منشأ تأییدشده…','Warte auf den neuesten quellenverifizierten Range-Forschungsdurchlauf…','En attente du dernier rejeu de recherche Range vérifié par la source…'],
  ['Range replay is research-only. Each setup is counted at its first failing condition; these are not independent per-gate failure counts.','بازپخش Range فقط پژوهشی است. هر ستاپ فقط در نخستین شرط ناموفق شمرده می‌شود؛ این اعداد شمارش مستقل رد در هر گیت نیستند.','Der Range-Replay ist nur Forschung. Jedes Setup wird nur bei seiner ersten fehlgeschlagenen Bedingung gezählt; dies sind keine unabhängigen Fehlerzahlen je Gate.','Le rejeu Range est réservé à la recherche. Chaque setup est compté à sa première condition échouée ; ces nombres ne représentent pas des échecs indépendants par gate.'],
  ['STALE SOURCE SNAPSHOT','تصویر منبع قدیمی','VERALTETER QUELL-SNAPSHOT','INSTANTANÉ SOURCE PÉRIMÉ'],
  ['SOURCE VERIFIED','منبع تأیید شد','QUELLE VERIFIZIERT','SOURCE VÉRIFIÉE'],
  ['source hash mismatch: ','عدم تطابق هش منبع: ','Quell-Hash-Abweichung: ','incohérence du hash source : '],
  ['First-failure attribution only; counts are not independent gate failures. ','فقط انتساب نخستین دلیل رد؛ شمارش‌ها شکست مستقل گیت‌ها نیستند. ','Nur Zuordnung des ersten Fehlers; keine unabhängigen Gate-Fehlerzahlen. ','Attribution au premier échec uniquement ; les comptes ne sont pas des échecs indépendants par gate. '],
  ['Historical report only; changed source timeframe(s): ','فقط گزارش تاریخی؛ بازه‌های زمانی با منبع تغییرکرده: ','Nur historischer Bericht; geänderte Quell-Zeiträume: ','Rapport historique uniquement ; unités temporelles source modifiées : '],
  ['All source hashes verified. ','هش همهٔ منابع تأیید شد. ','Alle Quell-Hashes verifiziert. ','Tous les hashes sources sont vérifiés. '],
  ['No Paper authority, decision authority or execution.','بدون مجوز Paper، اختیار تصمیم‌گیری یا اجرا.','Keine Paper-Berechtigung, Entscheidungsbefugnis oder Ausführung.','Aucune autorisation Paper, autorité de décision ou exécution.'],
  ['No stale or unverified Range replay metrics are presented.','هیچ آمار قدیمی یا تأییدنشدهٔ بازپخش Range نمایش داده نمی‌شود.','Es werden keine veralteten oder unverifizierten Range-Replay-Metriken angezeigt.','Aucune métrique de rejeu Range périmée ou non vérifiée n’est affichée.'],
  ['No verified replay','بازپخش تأییدشده‌ای وجود ندارد','Kein verifizierter Replay','Aucun rejeu vérifié'],
  ['PAPER OFF','Paper خاموش','PAPER AUS','PAPER DÉSACTIVÉ'],
  [' · report ',' · گزارش ',' · Bericht ',' · rapport '],
  [' · age ',' · سن ',' · Alter ',' · âge '],
  ['STALE SETUP SOURCE SNAPSHOT','تصویر منبع ستاپ قدیمی','VERALTETER SETUP-QUELL-SNAPSHOT','INSTANTANÉ SOURCE DE SETUP PÉRIMÉ'],
  ['SETUP SOURCE VERIFIED · 1M PRECISION DATA CHANGED','منبع ستاپ تأیید شد · دادهٔ دقت ۱ دقیقه تغییر کرده','SETUP-QUELLE VERIFIZIERT · 1M-PRÄZISIONSDATEN GEÄNDERT','SOURCE DU SETUP VÉRIFIÉE · DONNÉES DE PRÉCISION 1M MODIFIÉES'],
  ['15m/1h/4h setup sources verified; 1m precision source changed, so cost-window completeness is not current. ','منابع ستاپ ۱۵ دقیقه، ۱ ساعت و ۴ ساعت تأیید شده‌اند؛ منبع دقت ۱ دقیقه تغییر کرده، بنابراین کامل‌بودن پنجرهٔ هزینه به‌روز نیست. ','15m/1h/4h-Setupquellen verifiziert; 1m-Präzisionsquelle geändert, daher ist die Vollständigkeit des Kostenfensters nicht aktuell. ','Sources de setup 15m/1h/4h vérifiées ; la source de précision 1m a changé, la complétude de la fenêtre de coût n’est donc pas actuelle. '],
  ['Historical report only; setup source changed: ','فقط گزارش تاریخی؛ منبع ستاپ تغییر کرده: ','Nur historischer Bericht; Setup-Quelle geändert: ','Rapport historique uniquement ; source du setup modifiée : '],
  ['Data integrity: ','یکپارچگی داده: ','Datenintegrität: ','Intégrité des données : '],
  [' candidates · ',' کاندیدا · ',' Kandidaten · ',' candidats · '],
  [' outcomes · ',' نتیجه · ',' Ergebnisse · ',' résultats · '],
  [' unmatched outcomes · ',' نتیجهٔ بدون تطبیق · ',' nicht zugeordnete Ergebnisse · ',' résultats non appariés · '],
  [' unattributed candidates · ',' کاندیدای بدون انتساب · ',' nicht zugeordnete Kandidaten · ',' candidats non attribués · '],
  [' unattributed outcomes · ',' نتیجهٔ بدون انتساب · ',' nicht zugeordnete Ergebnisse · ',' résultats non attribués · '],
  [' journal records.',' رکورد ژورنال.',' Journaldatensätze.',' enregistrements du journal.'],
  ['Data integrity and attribution checks are waiting for verified evidence.','بررسی یکپارچگی داده و انتساب در انتظار شواهد تأییدشده است.','Datenintegritäts- und Zuordnungsprüfungen warten auf verifizierte Nachweise.','Les contrôles d’intégrité et d’attribution attendent des preuves vérifiées.'],
  ['Indicator · research-only forward lane','مسیر پیشروی پژوهشی Indicator','Indicator · reiner Forschungs-Forward-Lane','Voie forward de recherche Indicator'],
  ['Decision records','رکوردهای تصمیم','Entscheidungsdatensätze','Enregistrements de décision'],
  ['Research-only opens','ورودهای شبیه‌سازی‌شدهٔ پژوهشی','Reine Forschungs-Einstiege','Entrées de recherche uniquement'],
  ['Resolved outcomes','نتایج نهایی‌شده','Abgeschlossene Ergebnisse','Résultats résolus'],
  ['Active research positions','موقعیت‌های پژوهشی باز','Aktive Forschungspositionen','Positions de recherche actives'],
  ['Raw TP / SL · research only','هدف / حدضرر خام · فقط پژوهشی','Rohe TP / SL · nur Forschung','TP / SL bruts · recherche uniquement'],
  ['Authorized Paper trades','معاملات Paper مجاز','Autorisierte Paper-Trades','Trades Paper autorisés'],
  ['Decision status','وضعیت تصمیم','Entscheidungsstatus','Statut de décision'],
  ['Records','رکوردها','Datensätze','Enregistrements'],
  ['Most frequent reason tags (non-exclusive)','پرتکرارترین برچسب‌های دلیل (غیرانحصاری)','Häufigste Ursachentags (nicht exklusiv)','Tags de motifs les plus fréquents (non exclusifs)'],
  ['Indicator outcomes remain research-only and are not performance-eligible or approved Paper trades.','نتایج Indicator فقط پژوهشی هستند و نه واجد شرایط عملکردند و نه معاملات Paper تأییدشده.','Indicator-Ergebnisse bleiben reine Forschung und sind weder performancefähig noch genehmigte Paper-Trades.','Les résultats Indicator restent réservés à la recherche et ne sont ni éligibles à la performance ni des trades Paper approuvés.'],
  ['Approved Paper trade count is waiting for canonical authority evidence.','شمار معاملات Paper تأییدشده در انتظار شواهد مرجع مجوز است.','Die Anzahl genehmigter Paper-Trades wartet auf kanonische Berechtigungsnachweise.','Le nombre de trades Paper approuvés attend une preuve d’autorité canonique.'],
  ['VERIFIED RESEARCH ONLY','تأییدشده · فقط پژوهشی','VERIFIZIERT · NUR FORSCHUNG','VÉRIFIÉ · RECHERCHE UNIQUEMENT'],
  ['updated ','به‌روزرسانی ','aktualisiert ','mis à jour '],
  ['Opened direction: ','جهت ورودها: ','Eröffnete Richtung: ','Direction des entrées : '],
  [' LONG / ',' لانگ / ',' LONG / ',' LONG / '],
  [' SHORT. All records have candidate generation and decision authority OFF; execution OFF; ',' شورت. تولید کاندیدا و اختیار تصمیم‌گیری در تمام رکوردها خاموش است؛ اجرا خاموش؛ ',' SHORT. Kandidatenerzeugung und Entscheidungsbefugnis sind für alle Datensätze AUS; Ausführung AUS; ',' SHORT. La génération de candidats et l’autorité de décision sont désactivées pour tous les enregistrements ; exécution désactivée ; '],
  [' bps assumed costs; SHORT economics not validated from Spot; research labels are not training labels or performance-eligible outcomes.',' واحد پایه هزینهٔ فرضی؛ اقتصاد معاملات SHORT با داده Spot اعتبارسنجی نشده؛ برچسب پژوهشی، برچسب آموزش یا نتیجهٔ واجد شرایط عملکرد نیست.',' Basispunkte angenommene Kosten; SHORT-Ökonomie ist mit Spot-Daten nicht validiert; Forschungslabels sind keine Trainingslabels oder performancefähigen Ergebnisse.',' points de base de coûts supposés ; l’économie SHORT n’est pas validée à partir des données Spot ; les labels de recherche ne sont ni des labels d’entraînement ni des résultats éligibles à la performance.'],
  ['Approved Paper trades: Strategy V2 count ','معاملات Paper تأییدشده: شمار Strategy V2 ','Genehmigte Paper-Trades: Strategy-V2-Anzahl ','Trades Paper approuvés : nombre Strategy V2 '],
  [' · Indicator lane authorized Paper trades ',' · معاملات Paper مجاز در مسیر Indicator ',' · autorisierte Paper-Trades im Indicator-Lane ',' · trades Paper autorisés dans la voie Indicator '],
  [' (research-only; no decision authority).',' (فقط پژوهشی؛ بدون اختیار تصمیم‌گیری).',' (nur Forschung; keine Entscheidungsbefugnis).',' (recherche uniquement ; aucune autorité de décision).'],
  ['No verified Indicator reason tags.','برچسب دلیل تأییدشده‌ای برای Indicator وجود ندارد.','Keine verifizierten Indicator-Ursachentags.','Aucun tag de motif Indicator vérifié.'],
  ['No verified Indicator report','گزارش تأییدشده‌ای برای Indicator وجود ندارد','Kein verifizierter Indicator-Bericht','Aucun rapport Indicator vérifié'],
  ['NOT REPORTED','گزارش نشده','NICHT GEMELDET','NON COMMUNIQUÉ'],
  ['Approved Paper trade count is not available from verified authority evidence.','شمار معاملات Paper تأییدشده از شواهد معتبر مجوز در دسترس نیست.','Die Anzahl genehmigter Paper-Trades ist aus verifizierten Berechtigungsnachweisen nicht verfügbar.','Le nombre de trades Paper approuvés n’est pas disponible à partir de preuves d’autorité vérifiées.']
 ];
 const maps={};
 const CLEAN_COPY=COPY.filter(row=>Array.isArray(row)&&row.length===4);
 CLEAN_COPY.push(['Language','زبان','Sprache','Langue'],['Checking…','در حال بررسی…','Wird geprüft…','Vérification…']);
 for(const locale of LOCALES){maps[locale]=new Map();}
 for(const row of CLEAN_COPY){for(let i=0;i<LOCALES.length;i++){const value=i===0?row[0]:row[i];if(value)maps[LOCALES[i]].set(row[0],value);}}
 const replacements={};
 for(const locale of LOCALES){replacements[locale]=[...maps[locale].entries()].sort((a,b)=>b[0].length-a[0].length);}
 const ORIGINAL_TEXT=new WeakMap(),LAST_TEXT=new WeakMap();
 const ORIGINAL_ATTRIBUTES=new WeakMap(),LAST_ATTRIBUTES=new WeakMap();
 function translateText(text,locale){if(locale==='en')return text;const exact=maps[locale].get(text);if(exact)return exact;let value=text;for(const [english,translated] of replacements[locale]){if(value.includes(english))value=value.split(english).join(translated);}return value;}
 function translateNode(node,locale){if(node.nodeType!==Node.TEXT_NODE||node.parentElement?.closest('script,style,code,pre,[data-no-translate]'))return;const current=node.nodeValue,last=LAST_TEXT.get(node);let original=ORIGINAL_TEXT.get(node);if(original===undefined||(last!==undefined&&current!==last)){original=current;ORIGINAL_TEXT.set(node,original);}const translated=translateText(original,locale);LAST_TEXT.set(node,translated);if(translated!==current)node.nodeValue=translated;}
 function translateAttribute(el,attr,locale){const current=el.getAttribute(attr);let originals=ORIGINAL_ATTRIBUTES.get(el);if(!originals){originals=new Map();ORIGINAL_ATTRIBUTES.set(el,originals);}let rendered=LAST_ATTRIBUTES.get(el);if(!rendered){rendered=new Map();LAST_ATTRIBUTES.set(el,rendered);}const last=rendered.get(attr);let original=originals.get(attr);if(original===undefined||(last!==undefined&&current!==last)){original=current;originals.set(attr,original);}const translated=translateText(original,locale);rendered.set(attr,translated);if(translated!==current)el.setAttribute(attr,translated);}
 function translateTree(root,locale){const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let node;while((node=walker.nextNode()))translateNode(node,locale);if(root.nodeType===Node.ELEMENT_NODE){for(const el of [root,...root.querySelectorAll('*')]){for(const attr of ['aria-label','title','placeholder']){if(!el.closest('[data-no-translate]')&&el.hasAttribute(attr))translateAttribute(el,attr,locale);}}}}
 function readPreference(){try{const value=localStorage.getItem(KEY);return LOCALES.includes(value)?value:'en';}catch(_){return 'en';}}
 function setLocale(locale,{persist=true}={}){if(!LOCALES.includes(locale))locale='en';document.documentElement.lang=locale;document.documentElement.dir=locale==='fa'?'rtl':'ltr';translateTree(document.body,locale);if(typeof renderNewsItems==='function'&&Array.isArray(window.__hesNewsFindings))renderNewsItems(window.__hesNewsFindings);const select=$('languageSelect');if(select)select.value=locale;if(persist){try{localStorage.setItem(KEY,locale);}catch(_){/* storage may be disabled; current-session selection still works */}}if(chart){const localeTag={en:'en-US',fa:'fa-IR',de:'de-DE',fr:'fr-FR'}[locale];chart.applyOptions({localization:{locale:localeTag}});}}
 const initial=readPreference();setLocale(initial,{persist:false});
 const selector=$('languageSelect');if(selector){selector.value=initial;selector.addEventListener('change',()=>setLocale(selector.value));}
 const observer=new MutationObserver(records=>{const locale=document.documentElement.lang||'en';for(const record of records){if(record.type==='characterData')translateNode(record.target,locale);for(const added of record.addedNodes){if(added.nodeType===Node.TEXT_NODE)translateNode(added,locale);else if(added.nodeType===Node.ELEMENT_NODE)translateTree(added,locale);}}});
 observer.observe(document.body,{subtree:true,childList:true,characterData:true});
 window.HESDashboardLocale={set:setLocale,get:()=>document.documentElement.lang||'en',supported:[...LOCALES]};
})();
