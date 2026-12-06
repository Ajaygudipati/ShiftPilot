import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { ArrowUpRight, CalendarDays, Check, ChevronDown, Clipboard, Clock3, FileSpreadsheet, LayoutDashboard, ListChecks, Menu, Moon, Radio, Search, ShieldCheck, Sun, Users, X } from 'lucide-react'
import axios from 'axios'

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const nav = [
  { label: 'Overview', icon: LayoutDashboard },
  { label: 'Generate assignments', icon: ListChecks, active: true },
  { label: 'Roster management', icon: FileSpreadsheet },
  { label: 'Analyst directory', icon: Users },
  { label: 'Weekly history', icon: Clock3 },
]
const shifts = [{ code: 'A', name: 'Morning', time: '06:00 — 14:00' }, { code: 'B', name: 'Afternoon', time: '14:00 — 22:00' }, { code: 'C', name: 'Night', time: '22:00 — 06:00' }]

function todayISO() { return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }) }
function sanityFirst(rows) { const rank=a=>a.roles.includes("Primary Sanity")?0:a.roles.includes("Secondary Sanity")?1:2; return [...rows].sort((a,b)=>rank(a)-rank(b)) }
function weekday(date) { return new Intl.DateTimeFormat('en', { weekday: 'long', timeZone: 'Asia/Kolkata' }).format(new Date(`${date}T12:00:00+05:30`)) }
function mondayOf(dateString) { const day = new Date(`${dateString}T12:00:00+05:30`); day.setDate(day.getDate() - ((day.getDay() + 6) % 7)); return day.toLocaleDateString('en-CA', {timeZone:'Asia/Kolkata'}) }

function AnimatedStatValue({value}) {
  const isNumber = typeof value === 'number' && Number.isFinite(value)
  const [display, setDisplay] = useState(isNumber ? 0 : value)
  useEffect(() => {
    if (!isNumber) { setDisplay(value); return }
    let frame = 0
    const started = performance.now()
    const tick = now => {
      const progress = Math.min(1, (now - started) / 500)
      setDisplay(Math.round(value * (1 - Math.pow(1 - progress, 3))))
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [value, isNumber])
  return <span className="stat-value" aria-label={String(value)}>{isNumber ? display : value}</span>
}

function App() {
  const [shift, setShift] = useState('A')
  const [date, setDate] = useState(todayISO())
  const [workingAnalysts, setWorkingAnalysts] = useState([])
  const [rosterLoadError, setRosterLoadError] = useState('')
  const [rosterText, setRosterText] = useState('')
  const nameByAlias = {}
  const [lead, setLead] = useState('')
  const [leadSanity, setLeadSanity] = useState(false)
  const [primary, setPrimary] = useState('')
  const [secondary, setSecondary] = useState('')
  const [poc, setPoc] = useState('')
  const [boc, setBoc] = useState('')
  const [boc1, setBoc1] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [copied, setCopied] = useState(false)
  const [apiState, setApiState] = useState('checking')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [sidebarPeek, setSidebarPeek] = useState(false)
  const [rosterFile, setRosterFile] = useState(null)
  const [rosterPreview, setRosterPreview] = useState(null)
  const [rosterMessage, setRosterMessage] = useState('')
  const [saveStatus, setSaveStatus] = useState('')
  const [page, setPage] = useState('Generate assignments')
  const [pageData, setPageData] = useState(null)
  const [pageError, setPageError] = useState('')
  const [pageLoading, setPageLoading] = useState(false)
  const [theme, setTheme] = useState(() => localStorage.getItem('shiftpilot-theme') || (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'))
  const [clockNow, setClockNow] = useState(new Date())
  const [notesText, setNotesText] = useState('')
  const [notesOwner, setNotesOwner] = useState('')
  const [weeklyHistory, setWeeklyHistory] = useState({})
  const [reassignHistory, setReassignHistory] = useState([])
  const [reassignBusy, setReassignBusy] = useState(false)
  const [allocationRound, setAllocationRound] = useState(0)
  const [scheduleData, setScheduleData] = useState(null)
  const analysts = workingAnalysts
  useEffect(() => { const timer=setInterval(()=>setClockNow(new Date()),1000); return ()=>clearInterval(timer) }, [])
  useEffect(() => { axios.get(`${API}/api/health`).then(() => setApiState('online')).catch(() => setApiState('offline')) }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('shiftpilot-theme', theme)
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#171719' : '#f4f1ef')
  }, [theme])
  useEffect(() => {
    if(page!=='Generate assignments') return
    setWorkingAnalysts([]); setRosterLoadError('')
    axios.get(`${API}/api/rosters/working`,{params:{date,shift}}).then(r=>{setWorkingAnalysts(r.data.analysts);if(!r.data.roster_loaded)setRosterLoadError('Import a roster in Roster Management first.')}).catch(e=>setRosterLoadError(e.response?.data?.detail||'Could not load this date and shift from the imported roster.'))
  }, [page,date,shift])
  useEffect(() => { axios.get(`${API}/api/schedules/${shift}`).then(r=>setScheduleData(r.data)).catch(()=>setScheduleData(null)) }, [shift])
  useEffect(() => {
    if (page === 'Generate assignments') return
    setPageLoading(true); setPageError('')
    const request = page === 'Analyst directory' ? axios.get(`${API}/api/analysts`)
      : page === 'Overview' ? Promise.all([axios.get(`${API}/api/assignments`),axios.get(`${API}/api/analysts`),Promise.all(shifts.map(s=>axios.get(`${API}/api/rosters/working`,{params:{date,shift:s.code}}).then(r=>({code:s.code,available:r.data.available_count})).catch(()=>({code:s.code,available:0})))),axios.get(`${API}/api/history/week/${mondayOf(date)}`).catch(()=>({data:{analysts:[]}}))]).then(([assignments,analysts,shiftCoverage,weekly])=>({data:{assignments:assignments.data,analysts:analysts.data,shiftCoverage,weekly:weekly.data,available:shiftCoverage.find(x=>x.code===shift)?.available||0}}))
      : page === 'Weekly history' ? axios.get(`${API}/api/assignments`)
      : page === 'Settings' ? axios.get(`${API}/api/config`)
      : page === 'Task configuration' ? axios.get(`${API}/api/config`)
      : page === 'Shift Notes' ? axios.get(`${API}/api/notes?date=${date}&shift=${shift}`)
      : page === 'Roster management' ? axios.get(`${API}/api/rosters/latest`)
      : axios.get(`${API}/api/rosters`)
    request.then(r=>setPageData(r.data)).catch(e=>setPageError(e.response?.data?.detail || `${page} data could not be loaded.`)).finally(()=>setPageLoading(false))
  }, [page,date,shift])
  useEffect(() => { setResult(null); setNotesOwner(''); setReassignHistory([]); setAllocationRound(0); setError(''); setPrimary(''); setSecondary(''); setPoc(''); setBoc(''); setBoc1(''); setLead(''); setLeadSanity(false) }, [shift, date])

  const eligible = analysts.filter(a => a.alias !== lead || leadSanity)
  const weekdays = weekday(date)
  const currentShift = shifts.find(s => s.code === shift)
  const clockDate = new Intl.DateTimeFormat('en-IN',{day:'2-digit',month:'short',year:'numeric',timeZone:'Asia/Kolkata'}).format(clockNow)
  const clockTime = new Intl.DateTimeFormat('en-IN',{hour:'2-digit',minute:'2-digit',hour12:true,timeZone:'Asia/Kolkata'}).format(clockNow).toUpperCase()
  const stats = [
    { label: 'Available analysts', value: analysts.length, note: analysts.length ? 'Rostered for this shift · OFF and leave excluded' : 'No rostered analysts for this shift', icon: Users },
    { label: 'Scheduled slots', value: scheduleData?.tasks?.filter(t=>t.status==='configured').reduce((n,t)=>n+t.times.length,0) ?? '—', note: 'Configured alert workload', icon: Radio },
    { label: 'Needs confirmation', value: scheduleData?.tasks?.filter(t=>t.status!=='configured').length ?? '—', note: 'Schedule times unresolved', icon: ShieldCheck },
  ]

  function toggleTheme() { const update = () => setTheme(current => current === 'dark' ? 'light' : 'dark'); if (document.startViewTransition) document.startViewTransition(update); else update() }

  async function generate(e, { replaceCurrent = false, allocationRound = 0 } = {}) {
    e?.preventDefault(); setError(''); if (!replaceCurrent) setResult(null)
    if (!analysts.length) { setError(rosterLoadError || 'No analysts are rostered for this date and shift.'); return }
    if (!primary) { setError('Select a Primary Sanity analyst to continue.'); return }
    setLoading(true)
    try {
      let weeklyHistory = {}; let historyVerified = false
      try {
        const {data:history} = await axios.get(`${API}/api/history/week/${mondayOf(date)}`)
        weeklyHistory = Object.fromEntries(history.analysts.map(a=>[a.alias,a.assignments.flatMap(x=>x.tasks)])); historyVerified = true
      } catch {}
      setWeeklyHistory(weeklyHistory)
      const { data } = await axios.post(`${API}/api/assignments/generate`, { date, shift, analysts, primary_sanity: primary, secondary_sanity: secondary || null, poc: poc || null, boc: boc || null, boc1: boc1 || null, shift_lead: lead || null, lead_works_sanity: leadSanity, weekly_history:weeklyHistory, history_verified:historyVerified, allocation_round:allocationRound })
      const assignmentData = replaceCurrent && result ? {
        ...data,
        notes_owner: result.notes_owner,
        assignments: data.assignments.map(assignment => ({
          ...assignment,
          roles: result.assignments.find(current => current.alias === assignment.alias)?.roles ?? assignment.roles,
        })),
      } : data
      if (replaceCurrent) {
        setSaveStatus('Preview regenerated. Click Save draft to save these changes.')
      }
      setResult(assignmentData); setNotesOwner(assignmentData.notes_owner||'')
      axios.get(`${API}/api/reassignments`,{params:{date,shift}}).then(r=>setReassignHistory(r.data)).catch(()=>setReassignHistory([]))
    } catch (err) {
      const detail = err.response?.data?.detail
      const message = (Array.isArray(detail?.conflicts) ? detail.conflicts.map(c => c.message).join(' ') : null) || (typeof detail === 'string' ? detail : null) || 'Could not reach the allocation service. Start the FastAPI server and try again.'
      setError(message)
      if (replaceCurrent) setSaveStatus('Reassignment failed; the current preview was kept')
    } finally { setLoading(false) }
  }
  async function reassignAll() {
    if (!result || loading || reassignBusy) return
    if (!window.confirm(`Regenerate all alert and manual task assignments for the ${currentShift.name} shift? Sanity, POC, BOC and BOC-1 will stay unchanged. The preview will update but will not be saved until you click Save draft.`)) return
    const nextRound = allocationRound + 1
    setAllocationRound(nextRound)
    await generate(null, {replaceCurrent:true,allocationRound:nextRound})
  }
  async function saveAssignment(published=false) {
    if (!result) return
    setSaveStatus(published?'Publishing…':'Saving…')
    try { await axios.post(`${API}/api/assignments`, {date,shift,payload:result,published}); setSaveStatus(published?'Published':'Draft saved') }
    catch(err) { setSaveStatus(err.response?.data?.detail || 'Could not save assignment') }
  }
  async function importRoster(body) {
    setPageError('')
    try {
      await axios.post(`${API}/api/rosters`, body)
      const {data} = await axios.get(`${API}/api/rosters/latest`)
      setPageData(data)
      setPageError('Roster imported and saved.')
    } catch (e) {
      setPageError(e.response?.data?.detail || 'Roster import could not be saved.')
    }
  }
  async function saveNotes(e) {
    e.preventDefault(); setPageError('')
    try { await axios.post(`${API}/api/notes`,{date,shift,owner:notesOwner||result?.notes_owner||'',notes:notesText}); setPageError('Shift notes saved.') }
    catch(e) { setPageError(e.response?.data?.detail || 'Could not save notes.') }
  }

  async function undoReassignment() {
    if(!reassignHistory.some(x=>x.action==='reassign'&&!x.undone)||!window.confirm('Undo the latest task reassignment? The previous assignment will be revalidated.'))return
    setReassignBusy(true)
    try {const {data}=await axios.post(`${API}/api/assignments/${date}/${shift}/reassign/undo`,{changed_by:'Shift Lead'});setResult(data.payload);setNotesOwner(data.payload.notes_owner||'');setReassignHistory((await axios.get(`${API}/api/reassignments`,{params:{date,shift}})).data);setSaveStatus('Reassignment undone and saved')}
    catch(err){const detail=err.response?.data?.detail;setSaveStatus(typeof detail==='string'?detail:detail?.reason||detail?.conflicts?.join(' ')||detail?.message||'Undo could not be completed.')}
    finally{setReassignBusy(false)}
  }

  const assignmentText = result ? `Hi Team,\n\nPlease find below tasks for ${currentShift.name} Shift (${date}).\n\nName\tTasks\n${'─'.repeat(52)}\n${sanityFirst(result.assignments).map(a => `${a.name}\t${[...a.roles, ...(a.alert_type?[a.alert_type]:[]), ...a.primary_manual_tasks, ...a.secondary_alert_tasks.map(t=>t.task), ...a.secondary_manual_tasks].join(', ') || '—'}`).join('\n')}\n\nShift Notes: ${result.notes_owner ? result.assignments.find(a=>a.alias===result.notes_owner)?.name : 'Unassigned'}` : ''
  async function copyOutput() { await navigator.clipboard.writeText(assignmentText); setCopied(true); setTimeout(() => setCopied(false), 1800) }
  async function previewRoster(file, sheetName) {
    if (!file) return
    setRosterFile(file); setRosterMessage('Reading workbook…'); setRosterPreview(null)
    const body = new FormData(); body.append('file', file)
    if (sheetName) body.append('sheet_name', sheetName)
    try {
      const {data} = await axios.post(`${API}/api/rosters/preview`, body, {headers:{'Content-Type':'multipart/form-data'}})
      setRosterPreview(data); setRosterMessage(data.message)
    } catch (err) { setRosterMessage(err.response?.data?.detail || 'Workbook preview failed. Check the file and API connection.') }
  }
  function useRosterAliases() {
    if (!rosterPreview || rosterPreview.mapping.status !== 'detected') return
    const codes = {A:['A','MORNING'],B:['B','AFTERNOON'],C:['C','NIGHT']}[shift]
    const selected = rosterPreview.analysts.filter(a => a.entries.some(e => (!e.date || e.date === date || e.date.endsWith(date.slice(5))) && codes.includes(e.code)))
    setRosterText(selected.map(a => `${a.alias}, ${a.name || nameByAlias[a.alias.toLowerCase()] || ''}`).join('\n'))
    setRosterMessage(`${selected.length} roster aliases added for ${currentShift.name} shift. Known full names were matched from Analyst Directory; add names for any unmapped aliases.`)
  }

  return <div className={`shell theme-${theme} ${sidebarCollapsed?'sidebar-collapsed':''} ${sidebarPeek?'sidebar-peek':''}`} data-theme={theme}>
    <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''} ${sidebarCollapsed?'collapsed':''}`} onMouseEnter={()=>{if(sidebarCollapsed)setSidebarPeek(true)}} onMouseLeave={()=>setSidebarPeek(false)}>
      <div className="brand"><div className="brand-mark" aria-label="ShiftPilot logo"><svg viewBox="0 0 32 32" width="21" height="21" fill="none" aria-hidden="true"><path d="M24 7.5H13.5a5.5 5.5 0 0 0 0 11h5a5.5 5.5 0 0 1 0 11H8" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round"/><path d="m19.5 4 4.5 3.5-4.5 3.5" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round"/></svg></div><span>ShiftPilot</span><button className="icon-button sidebar-collapse" type="button" aria-label={sidebarCollapsed?'Expand sidebar':'Collapse sidebar'} title={sidebarCollapsed?'Expand sidebar':'Collapse sidebar'} onClick={()=>{setSidebarPeek(false);setSidebarCollapsed(!sidebarCollapsed)}}><ChevronDown size={16}/></button><button className="icon-button mobile-close" onClick={() => setMobileOpen(false)}><X size={18}/></button></div>
      <div className="workspace"><div className="workspace-icon">S</div><div><strong>Security Operations</strong><small>Workspace</small></div><ChevronDown size={15}/></div>
      <div className="section-label">WORKSPACE</div>
      <nav>{nav.map(({label, icon: Icon}) => <button key={label} onClick={()=>{setPage(label);setMobileOpen(false)}} className={`nav-item ${page===label?'active':''}`}><Icon size={18}/><span>{label}</span></button>)}</nav>
    </aside>
    {mobileOpen && <button aria-label="Close navigation" className="scrim" onClick={() => setMobileOpen(false)}/>}
    <main className={`main ${sidebarCollapsed&&!sidebarPeek?'main-collapsed':''}`}>
      <header className="topbar"><button className="icon-button menu-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={19}/></button><div className="breadcrumbs"><span>Operations</span><span className="slash">/</span><strong>{page}</strong></div><div className="top-actions"><div className="date-time-display"><strong>{clockDate}</strong><span>{clockTime} IST</span></div><button className="theme-toggle" onClick={toggleTheme} aria-label={`Switch to ${theme==='dark'?'light':'dark'} theme`} title={`Switch theme`}>{theme==='dark'?<Sun size={17}/>:<Moon size={17}/>}</button></div></header>
      <motion.div key={page} className="content" initial={{opacity:0,y:7}} animate={{opacity:1,y:0}} transition={{duration:.2,ease:'easeOut'}}>
        {page !== 'Generate assignments' ? <OperationalPage page={page} data={pageData} setPageData={setPageData} setPage={setPage} loading={pageLoading} error={pageError} setPageError={setPageError} onImportRoster={importRoster} date={date} setDate={setDate} shift={shift} notesText={notesText} setNotesText={setNotesText} onSaveNotes={saveNotes} notesOwner={notesOwner} setNotesOwner={setNotesOwner} assignmentResult={result}/> : <>
        <div className="page-heading"><div><h1>Good {Number(new Intl.DateTimeFormat('en',{hour:'numeric',hour12:false,timeZone:'Asia/Kolkata'}).format(clockNow)) < 12 ? 'morning' : Number(new Intl.DateTimeFormat('en',{hour:'numeric',hour12:false,timeZone:'Asia/Kolkata'}).format(clockNow)) < 17 ? 'afternoon' : 'evening'}.</h1><p>Choose a shift and set up the team’s assignments.</p></div><label className="date-control"><CalendarDays size={18}/><input type="date" value={date} onChange={e => setDate(e.target.value)}/><span className="date-divider"/><b>{weekdays}</b></label></div>
        <section className="shift-strip"><div className="strip-caption"><span>SHIFT</span><span className="caption-line"/><span className="week-caption">Week of {new Intl.DateTimeFormat('en', {month:'short', day:'numeric'}).format(new Date(`${date}T12:00:00+05:30`))}</span></div><div className="shift-options">{shifts.map(s => <button key={s.code} type="button" aria-pressed={shift === s.code} onClick={() => setShift(s.code)} className={`shift-option ${shift === s.code ? 'selected' : ''}`}><span className="shift-code">{s.code}</span><span className="shift-copy"><strong>{s.name}</strong><small>{s.time}</small></span>{shift === s.code && <span className="shift-check"><Check size={13}/></span>}</button>)}</div></section>
        <div className="work-grid assignment-workspace">
          <div className="plan-stack">
            <section className="panel availability-panel">
              <div className="panel-head compact"><div><div className="panel-kicker">TEAM AVAILABILITY</div><h2>{analysts.length} analysts available</h2><p>Imported roster · {date} · Shift {shift}</p></div><span className="availability-chip">{currentShift.name}</span></div>
              {rosterLoadError&&<div className="roster-message">{rosterLoadError}</div>}
              <div className="available-table"><table><thead><tr><th>FULL NAME</th><th>ALIAS</th><th>SHIFT</th><th>STATUS</th></tr></thead><tbody>{analysts.length?analysts.map(a=><tr key={a.alias}><td>{a.name}</td><td>{a.alias}</td><td>{a.roster_code||shift}</td><td><span className="availability-pill">Available</span></td></tr>):<tr><td colSpan="4">No working analysts found for this date and shift.</td></tr>}</tbody></table></div>
            </section>
            <section className="panel setup-panel"><div className="panel-head"><div><div className="panel-kicker">ASSIGNMENT SETUP</div><h2>Build shift plan</h2><p>Choose your shift lead and on-call roles.</p></div></div>
              <form onSubmit={generate}>
                <div className="field-grid"><div><label className="field-label" htmlFor="lead">Shift lead <span className="field-hint">Optional</span></label><select id="lead" value={lead} onChange={e => setLead(e.target.value)}><option value="">Select lead</option>{analysts.map(a => <option key={a.alias} value={a.alias}>{a.name}</option>)}</select></div><div className="toggle-field"><div><strong>Lead works as Sanity</strong><small>Allow lead in Sanity selection</small></div><button type="button" role="switch" aria-checked={leadSanity} className={`switch ${leadSanity?'on':''}`} onClick={() => setLeadSanity(!leadSanity)}><span/></button></div></div>
                <div className="role-grid"><RoleSelect label="Primary Sanity" required value={primary} onChange={setPrimary} analysts={eligible}/><RoleSelect label="Secondary Sanity" value={secondary} onChange={setSecondary} analysts={eligible}/><RoleSelect label="POC · Primary on-call" value={poc} onChange={setPoc} analysts={analysts}/><RoleSelect label="BOC · Backup on-call" value={boc} onChange={setBoc} analysts={analysts}/><RoleSelect label="BOC-1" value={boc1} onChange={setBoc1} analysts={analysts}/></div>
                {error&&<div className="error-box"><X size={16}/><span>{error}</span></div>}
                <div className="form-actions"><span><ShieldCheck size={15}/> History checks require saved records</span><button className="primary-button" disabled={loading}>{loading?<><span className="spinner"/>Generating</>:<>Generate assignments <ArrowUpRight size={16}/></>}</button></div>
              </form>
            </section>
          </div>
          <aside className="dashboard-rail">
            <section className="metric-grid rail-metrics">{stats.map(({label,value,note,icon:Icon},i) => <motion.div key={label} className="metric" initial={{opacity:0,y:8}} animate={{opacity:1,y:0}} transition={{delay:i*.04}}><div className="metric-top"><span>{label}</span><Icon size={16}/></div><strong><AnimatedStatValue value={value}/></strong><small>{note}</small></motion.div>)}</section>
          <section className="panel schedule-panel" id="schedules"><div className="panel-head compact"><div><div className="panel-kicker">TASK SCHEDULE</div><h2>{currentShift.name} shift <span className="panel-subtitle">· {currentShift.time} IST</span></h2></div><span className="text-button">Asia/Kolkata</span></div><div className="schedule-summary"><div className="schedule-total"><strong>{scheduleData?.tasks?.filter(t=>t.status==='configured').reduce((n,t)=>n+t.times.length,0) ?? '—'}</strong><span>configured slots</span></div><span className="schedule-timezone">Shift-local times</span></div><div className="schedule-list">{scheduleData?.tasks?.map((task,i)=><div className="schedule-row schedule-detail" key={task.task}><span className={`task-dot dot-${i%7}`}/><span className="schedule-task-name">{task.task}</span><span className="schedule-times">{task.times.length ? task.times.join(' · ') : <em className="needs-confirm">Confirm times</em>}</span>{task.status==='configured'?<em className="schedule-ready">{task.times.length} slots</em>:<span className="schedule-empty"/>}</div>)}</div>{scheduleData?.tasks?.some(t=>t.status!=='configured')&&<div className="config-note"><ShieldCheck size={15}/><span>Some task schedules need execution time confirmation.</span></div>}</section>
          </aside>
        </div>
        <AnimatePresence>{result && <motion.section className="panel result-panel" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0}}><div className="panel-head"><div><div className="panel-kicker">DRAFT PREVIEW <span className={result.compliant?'compliant':'attention'}>{result.compliant?'READY':'REVIEW NEEDED'}</span></div><h2>{currentShift.name} shift assignments</h2><p>{date} · {result.assignments.length} assigned analysts · one alert type per analyst</p></div><div className="result-actions"><button className="copy-button" disabled={loading} onClick={copyOutput}><Clipboard size={15}/>{copied?'Copied':'Copy message'}</button><button className="copy-button" disabled={loading||reassignBusy} onClick={()=>saveAssignment(false)}>{saveStatus==='Saving…'?'Saving…':'Save draft'}</button><button className="copy-button" disabled={loading||reassignBusy} onClick={reassignAll}>{loading?'Reassigning…':'Reassign All'}</button><button className="copy-button publish-button" disabled={!result.compliant||loading||reassignBusy} onClick={()=>saveAssignment(true)}>Publish</button></div></div><div className="table-wrap"><table><thead><tr><th>ANALYST</th><th>RESPONSIBILITY</th><th>TASK ASSIGNMENTS</th></tr></thead><tbody>{sanityFirst(result.assignments).map(a=><tr key={a.alias}><td><strong>{a.name}</strong><small>{a.alias}</small></td><td>{a.roles.map(r=><span className="role-pill" key={r}>{r}</span>)}{a.alert_type&&<span className="role-pill alert-pill">ALERT ASSIGNED</span>}{!a.roles.length&&!a.alert_type&&<span className="role-pill">MANUAL ONLY</span>}</td><td>{a.alert_type&&<span className="task-pill task-primary-alert" key={`alert-${a.alias}`}>{a.alert_type}</span>}{a.primary_manual_tasks.map(task=><span className="task-pill task-primary-manual" key={task}>{task}</span>)}{a.secondary_alert_tasks.map((item,i)=><span className="task-pill task-secondary-alert" key={`${item.task}-${i}`}>{item.task}</span>)}{a.secondary_manual_tasks.map(task=><span className="task-pill task-secondary-manual" key={task}>{task}</span>)}</td></tr>)}</tbody></table></div>{saveStatus&&<div className="save-status">{saveStatus}</div>}{result.conflicts.length>0&&<div className="conflict-list">{result.conflicts.map((c,i)=><div key={i}><span className="warning-dot"/><span>{c.message}</span></div>)}</div>}<div className="notes-line"><Moon size={14}/><span>Shift Notes owner</span><select disabled={loading} aria-label="Shift Notes owner" value={notesOwner} onChange={e=>{setNotesOwner(e.target.value);setResult({...result,notes_owner:e.target.value})}}>{result.notes_eligible.map(alias=><option key={alias} value={alias}>{result.assignments.find(a=>a.alias===alias)?.name||alias}</option>)}</select><span className="auto-tag">Suggested · editable</span></div></motion.section>}</AnimatePresence>
        {result&&reassignHistory.length>0&&<section className="panel reassignment-history operational-card"><div className="history-heading"><div><h2>Reassignment history</h2><p>Task moves saved for {date} · Shift {shift}</p></div><button className="copy-button" disabled={reassignBusy||!reassignHistory.some(x=>x.action==='reassign'&&!x.undone)} onClick={undoReassignment}>Undo latest</button></div><DataTable headers={['Task','From','To','When','Changed by','Reason','Action']} rows={reassignHistory.map(x=>[x.task,x.original_analyst_name||x.original_analyst,x.new_analyst_name||x.new_analyst,new Date(x.created_at).toLocaleString(),x.changed_by,x.reason||'—',x.action==='undo'?'Undo':'Reassigned'])}/></section>}
        <footer>ShiftPilot</footer>
        </>}
      </motion.div>
    </main>

  </div>
}

function assignmentTasks(row){return [row?.alert_type,...(row?.secondary_alert_tasks||[]).map(x=>x.task),...(row?.primary_manual_tasks||[]),...(row?.secondary_manual_tasks||[])].filter(Boolean)}
function assignmentWorkload(row,classification={}){if(!row)return 0;const weight=task=>Number(classification[task]?.workloadWeight??({"FN Outlier":9,"FN Outlier Sender Prevalence":9,"Aggressive FP":1,"Manual FN VA 60":6,"SEWR TDNA Outbound":6}[task]??2));return (row.alert_type?weight(row.alert_type):0)+(row.secondary_alert_tasks||[]).reduce((s,x)=>s+weight(x.task),0)+(row.primary_manual_tasks||[]).reduce((s,x)=>s+weight(x),0)+(row.secondary_manual_tasks||[]).reduce((s,x)=>s+weight(x),0)}
function workloadLabel(value){return value>=14?'High workload':value>=7?'Medium workload':'Low workload'}
function ReassignmentModal({state,setState,result,analysts,weeklyHistory,onSubmit,busy,error}){
 const source=result.assignments.find(x=>x.alias===state.from);const classification=result.task_classification?.[state.task]||{};const isAlert=Boolean(classification.isAlert);
 const currentTasks=assignmentTasks(source);const rowsByAlias=Object.fromEntries(result.assignments.map(x=>[x.alias,x]));
 const candidates=analysts.map(person=>{const row=rowsByAlias[person.alias]||{alias:person.alias,roles:[],manual_tasks:[],primary_manual_tasks:[],secondary_manual_tasks:[],secondary_alert_tasks:[]};const roles=row.roles||[];const role=['POC','BOC','BOC-1'].find(x=>roles.includes(x))||'Analyst';let reason='';
  if(person.alias===state.from)reason='Choose another analyst.';else if(person.alias===result.shift_lead)reason='Shift Lead cannot receive operational tasks.';else if(roles.some(x=>x==='Primary Sanity'||x==='Secondary Sanity'))reason='Sanity analysts are excluded from task work.';else if(isAlert&&role==='POC')reason='POC is manual-only.';else if(isAlert&&row.alert_type&&row.alert_type!==state.task)reason='Already owns another primary alert.';else if(state.task==='Clustering by Subject'&&row.alert_type)reason='Clustering by Subject cannot be paired with an alert.';else if(role!=='Analyst'&&!(classification.eligibleRoles||['Analyst','POC','BOC','BOC-1']).includes(role))reason=`${state.task} is not eligible for ${role}.`;else if((weeklyHistory[person.alias]||[]).includes(state.task))reason='Task was already completed this week.';else if(currentTasks.includes(state.task))reason='Already has this task this shift.';
  const paired={'FP URL List':'FP Domain List','FP Domain List':'FP URL List','ML Model FP':'FP by From Sender','FP by From Sender':'ML Model FP'}[state.task];if(!reason&&paired&&(row.secondary_manual_tasks||[]).includes(paired))reason=`Must be separate from ${paired}.`;
  return {...person,row,role,reason,workload:assignmentWorkload(row,result.task_classification)}
 }).sort((a,b)=>a.workload-b.workload||a.name.localeCompare(b.name));
 const eligible=candidates.filter(x=>!x.reason);const selected=eligible.find(x=>x.alias===state.to);const update=(key,value)=>setState({...state,[key]:value});
 return <div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget&&!busy)setState(null)}}><motion.section className="reassign-modal" role="dialog" aria-modal="true" aria-labelledby="reassign-title" initial={{opacity:0,y:8,scale:.98}} animate={{opacity:1,y:0,scale:1}}><div className="modal-head"><div><div className="panel-kicker">TASK MANAGEMENT</div><h2 id="reassign-title">Reassign task</h2><p>Move one task without regenerating the shift.</p></div><button type="button" className="icon-button" aria-label="Close" onClick={()=>setState(null)}>×</button></div><div className="reassign-summary"><div><small>Current analyst</small><strong>{source?.name} · {source?.alias}</strong></div><div><small>Current workload</small><strong>{workloadLabel(assignmentWorkload(source,result.task_classification))}</strong></div></div><form onSubmit={onSubmit}><label className="field-label">Task<select required value={state.task} onChange={e=>update('task',e.target.value)}>{currentTasks.map(task=><option key={task} value={task}>{task}</option>)}</select></label><label className="field-label">Move to eligible analyst<select required value={state.to} onChange={e=>update('to',e.target.value)}><option value="">Select an analyst</option>{eligible.map(person=><option key={person.alias} value={person.alias}>{person.name} · {person.alias} — {workloadLabel(person.workload)} ({person.workload.toFixed(1)})</option>)}</select></label><div className="candidate-workloads">{eligible.slice(0,4).map(person=><div key={person.alias}><strong>{person.name}</strong><span>{workloadLabel(person.workload)} · {person.workload.toFixed(1)} points</span><small>{[...(person.row.roles||[]),...assignmentTasks(person.row)].join(' · ')||'No current assignments'}</small></div>)}</div>{selected&&<div className="selected-candidate"><strong>{selected.name}</strong><span>Current responsibilities: {[...(selected.row.roles||[]),...assignmentTasks(selected.row)].join(' · ')||'None'}</span></div>}<div className="field-grid"><label className="field-label">Changed by<input required value={state.changedBy} onChange={e=>update('changedBy',e.target.value)} maxLength="120"/></label><label className="field-label">Reason <span className="field-hint">Optional</span><input value={state.reason} onChange={e=>update('reason',e.target.value)} maxLength="500"/></label></div>{error&&<div className="error-box">{error}</div>}{eligible.length===0&&<div className="error-box">No eligible analyst can receive this task without breaking current assignment rules.</div>}<div className="modal-actions"><button type="button" className="copy-button" onClick={()=>setState(null)} disabled={busy}>Cancel</button><button className="primary-button" disabled={busy||!selected}>{busy?'Saving…':'Confirm reassignment'}</button></div></form></motion.section></div>
}

function RoleSelect({label,required,value,onChange,analysts}) { return <div><label className="field-label">{label}{required&&<span className="required">Required</span>}</label><select value={value} onChange={e=>onChange(e.target.value)}><option value="">Select analyst</option>{analysts.map(a=><option key={a.alias} value={a.alias}>{a.name} · {a.alias}</option>)}</select></div> }

function FullRosterGrid({roster,selectedDate}) {
 const [query,setQuery]=useState(''),[shiftFilter,setShiftFilter]=useState('ALL'),[statusFilter,setStatusFilter]=useState('ALL'),[dateFilter,setDateFilter]=useState('ALL'),[startDate,setStartDate]=useState(''),[endDate,setEndDate]=useState(''),[full,setFull]=useState(false)
 const analysts=roster?.analysts||[]
 const dates=[...new Set(analysts.flatMap(a=>a.entries.map(e=>e.date).filter(Boolean)))].sort((a,b)=>(rosterISODate(a,selectedDate)||a).localeCompare(rosterISODate(b,selectedDate)||b))
 const validDates=dates.map(d=>rosterISODate(d,selectedDate)).filter(Boolean).sort()
 const minDate=validDates[0]||''; const maxDate=validDates.at(-1)||''
 const visibleDates=dates.filter(d=>{
  const iso=rosterISODate(d,selectedDate)
  return (dateFilter==='ALL'||d===dateFilter)&&(!startDate||!iso||iso>=startDate)&&(!endDate||!iso||iso<=endDate)
 })
 const invalidDateRange=Boolean(startDate&&endDate&&startDate>endDate)
 const filtered=analysts.filter(a=>{
  if(query&&!`${a.alias} ${a.name}`.toLowerCase().includes(query.toLowerCase()))return false
  const entries=visibleDates.map(d=>a.entries.find(e=>e.date===d)?.code||'')
  if(shiftFilter!=='ALL'&&!entries.some(x=>x===shiftFilter||x===`${shiftFilter}OC`))return false
  if(statusFilter==='OFF'&&!entries.some(x=>['OFF','WO','WEEK-OFF'].includes(x)))return false
  if(statusFilter==='LEAVE'&&!entries.some(x=>['L','LEAVE','HOLIDAY','H'].includes(x)))return false
  return true
 })
 function exportCsv(){const values=[['Alias','Full Name',...visibleDates],...filtered.map(a=>[a.alias,a.name,...visibleDates.map(d=>a.entries.find(e=>e.date===d)?.code||'')])];const csv=values.map(r=>r.map(v=>`"${String(v).replaceAll('"','""')}"`).join(',')).join('\r\n');const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));link.download='shiftpilot-roster.csv';link.click();URL.revokeObjectURL(link.href)}
 return <section className={`full-roster ${full?'roster-fullscreen':''}`}><div className="full-roster-head"><div><div className="panel-kicker">COMPLETE TEAM ROSTER</div><h2>{roster?.filename||'Imported roster'} <small>{analysts.length} analysts · {dates.length} days</small></h2></div><div className="roster-tools"><input aria-label="Search analyst" placeholder="Search analyst" value={query} onChange={e=>setQuery(e.target.value)}/><select aria-label="Filter shift" value={shiftFilter} onChange={e=>setShiftFilter(e.target.value)}><option value="ALL">All shifts</option><option value="A">A · Morning</option><option value="B">B · Afternoon</option><option value="C">C · Night</option></select><label className="date-range-field">Start date<input aria-label="Start date" type="date" value={startDate} min={minDate} max={maxDate} onChange={e=>setStartDate(e.target.value)}/></label><label className="date-range-field">End date<input aria-label="End date" type="date" value={endDate} min={minDate} max={maxDate} onChange={e=>setEndDate(e.target.value)}/></label><select aria-label="Filter date" value={dateFilter} onChange={e=>setDateFilter(e.target.value)}><option value="ALL">All dates</option>{dates.map(d=><option key={d}>{d}</option>)}</select><select aria-label="Filter status" value={statusFilter} onChange={e=>setStatusFilter(e.target.value)}><option value="ALL">All statuses</option><option value="OFF">OFF</option><option value="LEAVE">Leave</option></select><button onClick={exportCsv}>Export CSV</button><button onClick={()=>setFull(!full)}>{full?'Exit full screen':'Full screen'}</button></div></div>{invalidDateRange&&<div className="roster-range-error">Start date must be on or before end date.</div>}<div className="roster-grid-scroll"><table className="roster-grid-table"><thead><tr><th>Analyst Alias</th><th>Analyst Full Name</th>{visibleDates.map(d=><th key={d}>{d}<small>{rosterWeekday(d,selectedDate)}</small></th>)}</tr></thead><tbody>{filtered.map(a=><tr key={a.alias}><th>{a.alias}</th><td>{a.name}</td>{visibleDates.map(d=>{const code=a.entries.find(e=>e.date===d)?.code||'—';return <td key={d} className={`roster-code roster-${code.toLowerCase().replace(/[^a-z0-9]/g,'')}`}>{code}</td>})}</tr>)}</tbody></table>{!analysts.length&&<div className="roster-empty">No imported roster yet. Upload the workbook below.</div>}</div><div className="shift-summary">{['A','B','C'].map(code=><button type="button" key={code} className={shiftFilter===code?'selected':''} onClick={()=>{const selected=dates.find(d=>rosterDateMatches(d,selectedDate))||dates[0];setDateFilter(selected||'ALL');setShiftFilter(shiftFilter===code?'ALL':code)}}><b>{code}</b><span>{code==='A'?'Morning':code==='B'?'Afternoon':'Night'} Shift</span><strong>{analysts.reduce((n,a)=>n+Number(a.entries.some(e=>rosterDateMatches(e.date,selectedDate)&&e.code===code)),0)} available</strong></button>)}</div></section>
}
function rosterISODate(value,referenceDate){
 const raw=String(value||'').trim()
 if(/^\d{4}-\d{2}-\d{2}$/.test(raw))return raw
 const short=raw.match(/^(\d{1,2})-([A-Za-z]{3})$/)
 if(short&&referenceDate){const month=new Date(Date.parse(short[2]+' 1, 2000')).getMonth()+1;return `${referenceDate.slice(0,4)}-${String(month).padStart(2,'0')}-${short[1].padStart(2,'0')}`}
 const parsed=Date.parse(raw)
 return Number.isNaN(parsed)?'':new Date(parsed).toISOString().slice(0,10)
}
function rosterDateMatches(value,target){if(value===target)return true;const short=String(value).match(/^(\d{1,2})-([A-Za-z]{3})$/);if(!short||!target)return false;const month=new Date(Date.parse(short[2]+' 1, 2000')).getMonth()+1;return Number(target.slice(5,7))===month&&Number(target.slice(8,10))===Number(short[1])}
function rosterWeekday(value,referenceDate){try{const display=/^\d{1,2}-[A-Za-z]{3}$/.test(value)?`${value}-${(referenceDate||'').slice(0,4)}`:value;const d=Date.parse(display);return Number.isNaN(d)?'':new Intl.DateTimeFormat('en',{weekday:'short',timeZone:'Asia/Kolkata'}).format(new Date(d))}catch{return ''}}
function OperationalPage({page,data,setPageData,setPage,loading,error,setPageError,onImportRoster,date,setDate,shift,notesText,setNotesText,onSaveNotes,notesOwner,setNotesOwner,assignmentResult}) {
 const [rosterFile,setRosterFile]=useState(null); const [headerRow,setHeaderRow]=useState(1); const [aliasCol,setAliasCol]=useState(''); const [nameCol,setNameCol]=useState(''); const [shiftCols,setShiftCols]=useState([]); const [importMessage,setImportMessage]=useState('')
 const [rosterPreviewInPage,setRosterPreviewInPage]=useState(null)
 async function uploadRoster(file) {
  setRosterFile(file); setRosterPreviewInPage(null); setImportMessage('Reading workbook…')
  const form=new FormData(); form.append('file',file)
  try { const response=await axios.post(`${API}/api/rosters/preview`,form,{headers:{'Content-Type':'multipart/form-data'}}); setRosterPreviewInPage(response.data); setImportMessage(response.data.message) }
  catch(err) { setImportMessage(err.response?.data?.detail||'Workbook preview failed. Check that the file is a valid .xlsx or .xls workbook.') }
 }
 async function mapRosterColumns(e) { e.preventDefault(); if(!rosterFile||aliasCol==='')return; const f=new FormData(); f.append('file',rosterFile); if(rosterPreviewInPage?.selected_sheet)f.append('sheet_name',rosterPreviewInPage.selected_sheet); f.append('header_row',String(headerRow)); f.append('alias_column',String(aliasCol)); if(nameCol!=='')f.append('name_column',String(nameCol)); if(shiftCols.length)f.append('shift_columns',shiftCols.join(',')); setImportMessage('Mapping and previewing…'); try{const r=await axios.post(`${API}/api/rosters/preview`,f);setRosterPreviewInPage(r.data);setImportMessage(r.data.message)}catch(e){setImportMessage(e.response?.data?.detail||'Could not map workbook columns')}}
  useEffect(() => {
   if(page!=='Shift Notes'||!Array.isArray(data)) return
   const existing=data.find(note=>note.date===date&&note.shift===shift)
   setNotesText(existing?.notes||''); setNotesOwner(existing?.owner||assignmentResult?.notes_owner||'')
  }, [page,data,date,shift,assignmentResult,setNotesText,setNotesOwner])
  async function saveTaskWeight(task,weight) { const item=(data?.tasks||[]).find(x=>x.task===task); if(!item)return; const body={task:item.task,taskCategory:item.taskCategory,priorityLevel:item.priorityLevel,isAlert:item.isAlert,isPrimary:item.isPrimary,isSecondary:item.isSecondary,eligibleRoles:item.eligibleRoles,workloadWeight:Number(weight),frequency:item.frequency,executionSchedule:item.executionSchedule}; try{await axios.put(`${API}/api/config/tasks/${encodeURIComponent(task)}`,body);setPageData((await axios.get(`${API}/api/config`)).data);setPageError('Workload weight saved.')}catch(e){setPageError(e.response?.data?.detail||'Could not save workload weight.')}}
 const title=page; const records=Array.isArray(data)?data:[]
 return <div className="content operational-page"><div className="page-heading"><div><h1>{title}</h1></div>{['Weekly history','Shift Notes','Roster management'].includes(page)&&<label className="date-control"><CalendarDays size={16}/><input type="date" value={date} onChange={e=>setDate(e.target.value)}/><select value={shift} disabled className="inline-shift"><option>{shift}</option></select></label>}</div>
 {loading?<div className="panel operational-card">Loading {page.toLowerCase()}…</div>:error&&<div className="error-box">{error}</div>}
 {page==='Analyst directory'&&<AnalystDirectoryTable records={records}/> }
 {page==='Roster management'&&<div className="panel operational-card"><FullRosterGrid roster={data} selectedDate={date}/><h2>Roster workbook</h2><p>Upload the roster. ShiftPilot detects Date/Day header rows and matches aliases with names from the Analyst Directory.</p><label className="upload-trigger"><FileSpreadsheet size={14}/><span>{rosterFile?.name||'Choose .xlsx or .xls file'}</span><input type="file" accept=".xlsx,.xls" onChange={e=>{const f=e.target.files?.[0];if(f)uploadRoster(f)}}/><span className="upload-action">Browse</span></label>{importMessage&&<div className="roster-message">{importMessage}</div>}{rosterPreviewInPage&&<><div className="preview-head"><strong>Worksheet: {rosterPreviewInPage.selected_sheet}</strong><span>{rosterPreviewInPage.analysts.length||rosterPreviewInPage.columns.length} {rosterPreviewInPage.analysts.length?'analysts':'columns'}</span></div>{rosterPreviewInPage.mapping.status==='manual_required'&&<form className="mapping-form" onSubmit={mapRosterColumns}><label>Header row<input type="number" min="1" max="30" value={headerRow} onChange={e=>setHeaderRow(Number(e.target.value))}/></label><label>Alias column<select required value={aliasCol} onChange={e=>setAliasCol(e.target.value)}><option value="">Choose column</option>{rosterPreviewInPage.columns.map((c,i)=><option key={i} value={i}>{c}</option>)}</select></label><label>Full-name column<select value={nameCol} onChange={e=>setNameCol(e.target.value)}><option value="">Use Analyst Directory mapping</option>{rosterPreviewInPage.columns.map((c,i)=><option key={i} value={i}>{c}</option>)}</select></label><label>Date/shift columns <small>Optional; select multiple</small><select multiple value={shiftCols.map(String)} onChange={e=>setShiftCols(Array.from(e.target.selectedOptions).map(x=>Number(x.value)))}>{rosterPreviewInPage.columns.map((c,i)=><option key={i} value={i}>{c}</option>)}</select></label><button className="primary-button">Preview mapped file</button></form>}{rosterPreviewInPage.mapping.status!=='manual_required'&&<><DataTable headers={['Alias','Full name','Roster entries']} rows={rosterPreviewInPage.analysts.map(a=>[a.alias,a.name||'Resolved from Analyst Directory on import',a.entries.map(x=>`${x.date} · ${x.code}`).join(', ')||'Directory record'])}/><button className="primary-button" disabled={!rosterPreviewInPage.analysts.length} onClick={()=>onImportRoster({filename:rosterFile?.name,selected_sheet:rosterPreviewInPage.selected_sheet,analysts:rosterPreviewInPage.analysts,mapping:rosterPreviewInPage.mapping})}>Confirm import to MongoDB</button></>}</>}</div>}
 {page==='Weekly history'&&<WeeklyHistoryView records={records}/>}
 {page==='Overview'&&<OverviewDashboard data={data} date={date} shift={shift} scheduleData={scheduleData} onNavigate={setPage}/>}
 {page==='Task configuration'&&<TaskConfigTable tasks={data?.tasks||[]} onSave={saveTaskWeight}/>}
 {page==='Settings'&&<div className="panel operational-card"><h2>Service status</h2><p>Time zone: {data?.timezone||'—'}</p><p>MongoDB connection is established when this API starts with the configured Atlas URL.</p></div>}
 {page==='Shift Notes'&&<><form className="panel operational-card" onSubmit={onSaveNotes}><h2>Shift notes · {date} · Shift {shift}</h2><label className="field-label">Owner<select required value={notesOwner} onChange={e=>setNotesOwner(e.target.value)}>{(assignmentResult?.notes_eligible||[]).map(alias=><option key={alias} value={alias}>{assignmentResult.assignments.find(a=>a.alias===alias)?.name||alias}</option>)}</select></label><textarea required value={notesText} onChange={e=>setNotesText(e.target.value)} placeholder="Record handover notes for the next shift…"/><button className="primary-button">Save notes</button></form><DataTable headers={['Date','Shift','Owner','Notes']} rows={records.map(n=>[n.date,n.shift,n.owner,n.notes])}/></>}
 </div>
}
function TaskConfigTable({tasks,onSave}) {
 return <section className="panel operational-card task-config"><div className="section-heading"><div><div className="panel-kicker">ALLOCATION RULES</div><h2>Task configuration</h2><p>Review category, priority, frequency, eligibility and configured shift times.</p></div></div><div className="table-wrap"><table><thead><tr><th>Task</th><th>Category</th><th>Priority</th><th>Frequency</th><th>Scheduled slots</th><th>Eligible roles</th><th>Weight</th></tr></thead><tbody>{tasks.length?tasks.map(t=><tr key={t.task}><td><strong>{t.task}</strong></td><td>{t.taskCategory}</td><td><span className={`priority-tag ${t.isPrimary?'priority-primary':'priority-secondary'}`}>{t.priorityLevel}</span></td><td>{t.frequency||'—'}</td><td><div className="schedule-config">{Object.entries(t.executionSchedule||{}).map(([code,times])=><span key={code}><b>{code}</b> · {times.join(', ')||'No slots'}</span>)}</div></td><td>{(t.eligibleRoles||[]).join(', ')||'—'}</td><td><input className="weight-input" aria-label={`${t.task} workload weight`} type="number" min="0.1" max="20" step="0.1" defaultValue={t.workloadWeight} onBlur={e=>{if(Number(e.target.value)!==Number(t.workloadWeight))onSave(t.task,e.target.value)}}/></td></tr>):<tr><td colSpan="7">No task configuration records.</td></tr>}</tbody></table></div><p className="config-help">Change a workload weight and move focus away to save it. Higher weights count as more work during allocation.</p></section>
}
function AnalystDirectoryTable({records}) {
 const [query,setQuery]=useState('')
 const visible=records.filter(a=>`${a.name} ${a.alias}`.toLowerCase().includes(query.trim().toLowerCase()))
 return <section className="panel operational-card analyst-directory"><div className="directory-toolbar"><div><div className="panel-kicker">TEAM DIRECTORY</div><h2>Analyst directory</h2><p>{records.length} analysts · read-only roster identity list</p></div><label className="directory-search"><Search size={17}/><input placeholder="Search by name or alias" value={query} onChange={e=>setQuery(e.target.value)}/></label></div><div className="table-wrap"><table><thead><tr><th>Alias</th><th>Full name</th><th>Status</th></tr></thead><tbody>{visible.length?visible.map(row=><tr key={row.alias}><td><span className="alias-code">{row.alias}</span></td><td><strong>{row.name||'—'}</strong></td><td><span className={`status-badge ${row.active===false?'inactive':'active'}`}>{row.active===false?'Inactive':'Active'}</span></td></tr>):<tr><td colSpan="3">No analysts match this search.</td></tr>}</tbody></table></div></section>
}
function WeeklyHistoryView({records}) {
 const [weekStart,setWeekStart]=useState(()=>mondayOf(todayISO()))
 const [shiftFilter,setShiftFilter]=useState('ALL'),[dateFilter,setDateFilter]=useState('ALL'),[query,setQuery]=useState('')
 const weekEnd=new Date(`${weekStart}T12:00:00+05:30`); weekEnd.setDate(weekEnd.getDate()+6)
 const endISO=weekEnd.toLocaleDateString('en-CA',{timeZone:'Asia/Kolkata'})
 const weekRecords=records.filter(item=>item.date>=weekStart&&item.date<=endISO&&(shiftFilter==='ALL'||item.shift===shiftFilter)&&(dateFilter==='ALL'||item.date===dateFilter))
 const rows=weekRecords.flatMap(item=>(item.payload?.assignments||[]).filter(person=>`${person.name} ${person.alias}`.toLowerCase().includes(query.trim().toLowerCase())).map(person=>({item,person,tasks:[...(person.alert_type?[person.alert_type]:[]),...(person.secondary_alert_tasks||[]).map(x=>x.task),...(person.primary_manual_tasks||[]),...(person.secondary_manual_tasks||[])]})))
 const dates=[...new Set(records.filter(x=>x.date>=weekStart&&x.date<=endISO).map(x=>x.date))].sort()
 return <><section className="panel history-toolbar"><div><div className="panel-kicker">ASSIGNMENT ARCHIVE</div><h2>Weekly task history</h2><p>{weekStart} through {endISO} · {rows.length} analyst entries</p></div><div className="history-filters"><label>Week of<input type="date" value={weekStart} onChange={e=>e.target.value&&setWeekStart(mondayOf(e.target.value))}/></label><label>Shift<select value={shiftFilter} onChange={e=>setShiftFilter(e.target.value)}><option value="ALL">All shifts</option><option value="A">A · Morning</option><option value="B">B · Afternoon</option><option value="C">C · Night</option></select></label><label>Date<select value={dateFilter} onChange={e=>setDateFilter(e.target.value)}><option value="ALL">All dates</option>{dates.map(d=><option key={d}>{d}</option>)}</select></label><label>Analyst<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search name or alias"/></label></div></section><section className="panel operational-card history-table"><div className="table-wrap"><table><thead><tr><th>Date</th><th>Shift</th><th>Analyst</th><th>Tasks</th><th>Plan status</th><th>Version</th></tr></thead><tbody>{rows.length?rows.map(({item,person,tasks})=><tr key={`${item.id||item.version}-${person.alias}`}><td>{item.date}</td><td><span className={`shift-badge shift-${item.shift.toLowerCase()}`}>{item.shift}</span></td><td><strong>{person.name}</strong><small>{person.alias}</small></td><td><div className="history-task-list">{tasks.length?tasks.map((task,index)=><span className="task-pill" key={`${task}-${index}`}>{task}</span>):'—'}</div></td><td><span className={`status-badge ${item.published?'active':'inactive'}`}>{item.published?'Published':'Draft'}</span></td><td>v{item.version}</td></tr>):<tr><td colSpan="6">No assignments match these filters.</td></tr>}</tbody></table></div></section></>
}
function OverviewDashboard({data,date,shift,scheduleData,onNavigate}) {
 const assignments=data?.assignments||[], analysts=data?.analysts||[]
 const latest=assignments.find(x=>x.date===date&&x.shift===shift), assigned=latest?.payload?.assignments||[]
 const assignedTasks=assigned.reduce((n,row)=>n+(row.alert_type?1:0)+(row.secondary_alert_tasks||[]).length+(row.primary_manual_tasks||[]).length+(row.secondary_manual_tasks||[]).length,0)
 const monday=mondayOf(date), endDate=new Date(`${monday}T12:00:00+05:30`); endDate.setDate(endDate.getDate()+6)
 const sunday=endDate.toLocaleDateString('en-CA',{timeZone:'Asia/Kolkata'})
 const currentWeek=assignments.filter(x=>x.date>=monday&&x.date<=sunday)
 const latestPlans=Object.values(currentWeek.reduce((map,item)=>{const key=`${item.date}:${item.shift}`;if(!map[key]||item.version>map[key].version)map[key]=item;return map},{}))
 const weeklyTasks=(data?.weekly?.analysts||[]).reduce((n,a)=>n+(a.assignments||[]).reduce((m,x)=>m+(x.tasks||[]).length,0),0)
 const cards=[['Total analysts scheduled',analysts.length,'Directory team size'],['Available analysts',data?.available??0,`Shift ${shift} · ${date}`],['Selected shift',shift==='A'?'A · Morning':shift==='B'?'B · Afternoon':'C · Night','Asia/Kolkata'],['Scheduled alert workload',scheduleData?.tasks?.filter(task=>task.status==='configured').reduce((n,task)=>n+task.times.length,0)??'—',`${assignedTasks} tasks in current plan`],['Pending confirmations',scheduleData?.tasks?.filter(task=>task.status!=='configured').length??'—','Schedule times to confirm'],['Weekly assignment overview',latestPlans.length,`${weeklyTasks} task entries in published history`]]
 const coverage=data?.shiftCoverage||[]
 return <div className="overview-page grid gap-4 bg-page text-ink"><section className="overview-welcome"><div><h2>Daily operations</h2><p>Roster coverage and assignment activity for {date}.</p></div><button className="primary-button" onClick={()=>onNavigate('Generate assignments')}>Generate assignments <ArrowUpRight size={17}/></button></section><section className="overview-cards">{cards.map(([label,value,note],i)=><motion.article className={`overview-card overview-card-${i+1}`} key={label} initial={{opacity:0,y:10}} animate={{opacity:1,y:0}} transition={{delay:i*.045}}><span>{label}</span><strong>{value}</strong><small>{note}</small></motion.article>)}</section><section className="panel shift-overview"><div className="section-heading"><div><div className="panel-kicker">TODAY'S COVERAGE</div><h2>Shift overview</h2></div><span className="timezone"><span/>IST · Asia/Kolkata</span></div><div className="shift-overview-grid">{shifts.map(item=>{const count=coverage.find(x=>x.code===item.code)?.available??0;const plans=assignments.filter(x=>x.date===date&&x.shift===item.code);const published=plans.some(x=>x.published);const ratio=analysts.length?Math.min(100,Math.round(count/analysts.length*100)):0;return <button type="button" key={item.code} className={`shift-overview-card ${shift===item.code?'selected':''}`} onClick={()=>{if(item.code!==shift)onNavigate('Generate assignments')}}><span className={`shift-badge shift-${item.code.toLowerCase()}`}>{item.code}</span><span className="shift-overview-copy"><strong>{item.name} shift</strong><small>{item.time} IST</small></span><strong className="coverage-count">{count}<small>available</small></strong><span className="plan-state">{published?'Published':plans.length?'Draft':'No plan'}</span><span className="coverage-meter"><i style={{width:`${ratio}%`}}/></span></button>})}</div></section><section className="panel operational-card overview-activity"><div className="directory-toolbar"><div><div className="panel-kicker">LATEST SAVED PLANS</div><h2>Recent assignment activity</h2><p>Drafts and published plans across shifts</p></div><button className="secondary-button" onClick={()=>onNavigate('Weekly history')}>Open weekly history <ArrowUpRight size={16}/></button></div><DataTable headers={['Date','Shift','Version','Status','Analysts']} rows={assignments.slice(0,8).map(x=>[x.date,x.shift,`v${x.version}`,x.published?'Published':'Draft',x.payload?.assignments?.length||0])}/></section><section className="overview-shortcuts"><button onClick={()=>onNavigate('Roster management')}><strong>Roster management</strong><span>Review availability and date ranges</span><ArrowUpRight size={17}/></button><button onClick={()=>onNavigate('Analyst directory')}><strong>Analyst directory</strong><span>Search and manage analyst records</span><ArrowUpRight size={17}/></button><button onClick={()=>onNavigate('Shift Notes')}><strong>Shift Notes</strong><span>Review handover notes</span><ArrowUpRight size={17}/></button><button onClick={()=>onNavigate('Task configuration')}><strong>Task configuration</strong><span>Review categories and workload settings</span><ArrowUpRight size={17}/></button></section></div>
}
function DataTable({headers,rows}) {return <div className="panel operational-card table-wrap"><table><thead><tr>{headers.map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{rows.length?rows.map((row,i)=><tr key={i}>{row.map((v,j)=><td key={j}>{v}</td>)}</tr>):<tr><td colSpan={headers.length}>No records yet.</td></tr>}</tbody></table></div>}

export default App
