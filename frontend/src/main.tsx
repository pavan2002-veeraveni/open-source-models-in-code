import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const API = import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? 'http://localhost:8000/api/v1' : '/api/v1');
type Task = {id:string; name:string; description:string};
type Result = {run_id:string; status:string; result?:any; error?:string; duration_ms?:number};

function App() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [health, setHealth] = useState<any>(null);
  const [selected, setSelected] = useState('local-serving');
  const [goal, setGoal] = useState('Explain how local inference works in one sentence.');
  const [result, setResult] = useState<Result|null>(null);
  const [traces, setTraces] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [healthError, setHealthError] = useState(false);
  async function refresh() {
    try {
      const [t, h] = await Promise.all([fetch(`${API}/tasks`), fetch(`${API}/health`)]);
      if (!t.ok || !h.ok) throw new Error(`HTTP ${!t.ok ? t.status : h.status}`);
      const [tasksData, healthData] = await Promise.all([t.json(), h.json()]);
      setTasks(Array.isArray(tasksData) ? tasksData : []);
      setHealth(healthData);
      setHealthError(false);
      setError('');
    } catch {
      setHealthError(true);
      setError(`Backend is not reachable at ${API}. Start FastAPI or check the container.`);
    }
  }
  useEffect(() => { refresh(); }, []);
  async function run() {
    setBusy(true); setResult(null); setTraces([]); setError('');
    try {
      const endpoint = selected === 'benchmark' ? `${API}/benchmarks/run` : `${API}/tasks/${selected === 'tool-shim' ? 'tools' : selected === 'fallback-router' ? 'router' : selected}/run`;
      const response = await fetch(endpoint, {method:'POST', headers:{'Content-Type':'application/json'}, ...(selected === 'benchmark' ? {} : {body:JSON.stringify({goal})})});
      const data = await response.json();
      if (!response.ok) {
        setError(typeof data?.detail === 'string' ? data.detail : `Request rejected (HTTP ${response.status})`);
        return;
      }
      setResult(data);
      if (data.run_id) {
        const tr = await fetch(`${API}/runs/${data.run_id}/traces`);
        if (tr.ok) {
          const traceData = await tr.json();
          setTraces(Array.isArray(traceData) ? traceData : []);
        }
      }
    } catch (e:any) { setError(e.message || 'Request failed'); } finally { setBusy(false); }
  }
  async function copyTraces() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(traces, null, 2));
    } catch {
      setError('Clipboard copy is unavailable in this browser context.');
    }
  }
  const active = tasks.find(t=>t.id===selected);
  return <div className="shell">
    <aside className="sidebar"><div className="brand"><div className="brandmark">◎</div><div><b>MODEL LAB</b><small>Topic 16 assessment</small></div></div>
      <div className="navlabel">WORKSPACE</div>{tasks.map((t,i)=><button className={`navitem ${selected===t.id?'selected':''}`} key={t.id} onClick={()=>{setSelected(t.id);setResult(null);setTraces([])}}><span className="navicon">{['◉','{}','⌘','▥','↗'][i]}</span>{t.name}<span className="navarrow">›</span></button>)}
      <div className="sidefoot"><span className="pulse"/> Local first inference lab</div>
    </aside>
    <main className="main"><header><div><div className="eyebrow">ASSESSMENT WORKSPACE / TOPIC 16</div><h1>Open source models</h1></div><button className="refresh" onClick={refresh}>↻ <span>Refresh status</span></button></header>
      <section className="statusrow"><div className={`statuscard ${healthError?'offline':health?.providers?.local?.reason?'warning':''}`}><span className="statusdot"/><div><small>LOCAL ENDPOINT</small><b>{health?.providers?.local?.configured ? health.providers.local.model : health?.providers?.local?.reason ? 'Cloud endpoint unset' : healthError ? 'Unavailable' : 'Checking…'}</b><em>{health?.providers?.local?.reason || health?.providers?.local?.endpoint || 'http://localhost:11434/v1'}</em></div><span className="pill">OLLAMA / VLLM</span></div><div className={`statuscard hosted ${health?.providers?.hosted?.configured?'ready':''}`}><span className="statusdot"/><div><small>HOSTED PROVIDER</small><b>{health?.providers?.hosted?.configured ? health.providers.hosted.model : 'Not configured'}</b><em>{health?.providers?.hosted?.configured ? 'Ready for fallback and comparison' : 'Optional · environment key missing'}</em></div><span className="pill muted">OPTIONAL</span></div></section>
      <section className="taskhead"><div><div className="eyebrow">TASK RUNNER</div><h2>{active?.name || 'Assessment task'}</h2><p>{active?.description || 'Choose a task from the navigation.'}</p></div><span className="tasknum">TASK {String(Math.max(1,tasks.findIndex(t=>t.id===selected)+1)).padStart(2,'0')} <i>/ 05</i></span></section>
      <section className="runner"><div className="sectiontop"><div><h3>Run configuration</h3><p>Requests are validated and traced by the backend.</p></div><span className="secure">⌑ &nbsp;KEYS STAY SERVER SIDE</span></div>
        {selected!=='benchmark' ? <label className="fieldlabel">GOAL / PROMPT<textarea value={goal} onChange={e=>setGoal(e.target.value)} maxLength={12000} rows={4}/><span className="counter">{goal.length.toLocaleString()} / 12,000 characters</span></label> : <div className="benchmark-note"><b>20 fixed assessment prompts</b><span>Measures latency, token throughput, response presence, and available token counts. Cost is reported unavailable without configured pricing data.</span></div>}
        <div className="runbar"><span className="hint"><span className="kbd">↵</span> Inputs are capped at 12,000 characters</span><button className="runbutton" onClick={run} disabled={busy}>{busy?'Running…':'▶  Run task'}</button></div>
      </section>
      {error&&<div className="alert">{error}</div>}
      {result&&<section className="output"><div className="sectiontop"><div><div className="eyebrow">EXECUTION RESULT</div><h3>{result.status==='succeeded'?'Run completed':'Run failed'}</h3></div><span className={`resultpill ${result.status}`}>{result.status}</span></div><div className="resultmeta"><span>RUN ID <code>{result.run_id}</code></span>{result.duration_ms!==undefined&&<span>DURATION <b>{result.duration_ms} ms</b></span>}</div>{result.error&&<pre className="errorbox">{result.error}</pre>}{result.result?.summary&&<div className="tablewrap"><table><thead><tr><th>Provider</th><th>Attempted</th><th>OK</th><th>Failed</th><th>Error rate</th><th>Mean latency (ms)</th><th>Mean tok/s</th><th>In / Out tokens</th><th>Pass rate</th><th>Cost</th></tr></thead><tbody>{Object.entries(result.result.summary).map(([name,s]:[string,any])=><tr key={name}><td>{name}</td><td>{s.attempted??'—'}</td><td>{s.count??'—'}</td><td>{s.failed_count??'—'}</td><td>{s.error_rate!==null&&s.error_rate!==undefined?`${(s.error_rate*100).toFixed(1)}%`:'—'}</td><td>{s.mean_latency_ms??'—'}</td><td>{s.mean_tokens_per_second??'—'}</td><td>{s.total_input_tokens!==null||s.total_output_tokens!==null?`${s.total_input_tokens??'—'} / ${s.total_output_tokens??'—'}`:'Unavailable'}</td><td>{s.quality_pass_rate!==null&&s.quality_pass_rate!==undefined?`${(s.quality_pass_rate*100).toFixed(1)}%`:'—'}</td><td>{s.total_cost_usd!==null&&s.total_cost_usd!==undefined?`$${s.total_cost_usd.toFixed(6)}`:'Unavailable'}</td></tr>)}</tbody></table></div>}{result.result&&<pre className="jsonbox">{JSON.stringify(result.result,null,2)}</pre>}{result.result?.cases&&<div className="tablewrap"><table><thead><tr><th>#</th><th>Provider</th><th>Latency</th><th>Tokens / sec</th><th>Quality</th><th>Cost</th><th>Status</th></tr></thead><tbody>{result.result.cases.map((c:any,i:number)=><tr key={i}><td>{c.index}</td><td>{c.provider}</td><td>{c.latency_ms??'—'}</td><td>{c.tokens_per_second??'—'}</td><td>{c.quality_pass?'Pass':'—'}</td><td>{c.cost_usd??'Unavailable'}</td><td>{c.status}</td></tr>)}</tbody></table></div>}</section>}
      {traces.length>0&&<section className="traces"><div className="sectiontop"><div><div className="eyebrow">TRACE STREAM</div><h3>Structured events <span className="tracecount">{traces.length}</span></h3></div><button className="textbutton" onClick={copyTraces}>Copy JSON ↗</button></div>{traces.map((t,i)=><div className="trace" key={i}><span className="tracebullet">{i+1}</span><code>{t.event}</code><time>{new Date(t.timestamp).toLocaleTimeString()}</time><span className="tracedetail">{JSON.stringify(t.details)}</span></div>)}</section>}
      <footer>Open Models Assessment <span>FastAPI · React · SQLite</span></footer>
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
