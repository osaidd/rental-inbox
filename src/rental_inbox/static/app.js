/* rental-inbox — table UI per the "Apartment Database" design handoff.
   Sortable dense table + collapsible Leaflet strip with row↔pin hover sync,
   full Map view with labeled pins, inline-editable nickname + notes,
   ♥ save / ✕ archive with archived rows inline under "All incl. archived". */
const $ = (id) => document.getElementById(id);
const esc = (s) => (s ?? "").toString().replace(/[&<>"]/g, c => (
  {"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));

const DOT = { high:"#1a7f37", medium:"#c8930c", low:"#a8a29e" };
const PRI_ORD = { high:0, medium:1, low:2 };
const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

let DATA = null;
let VIEW = "table";            // "table" | "map"
let MAP_OPEN = true;           // strip visibility in table view
let SORT = { key: "pri", dir: 1 };
let FIL = { q:"", beds:"all", pri:"all", maxP:"any", status:"active", src:"all" };
let MAP = null, MARKERS = {};  // listing id -> leaflet marker (strip)
const SELECTED = new Set();    // multi-select for bulk actions

/* ---------- helpers ---------- */
function fmtDate(iso){
  if(!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return "—";
  const p = iso.split("-");
  return MONTHS[parseInt(p[1],10)-1] + " " + parseInt(p[2],10);
}
function ago(iso){
  if(!iso) return "";
  const s=(Date.now()-Date.parse(iso.replace(" ","T")))/1000;
  if(isNaN(s)) return "";
  if(s<3600) return Math.max(1,Math.round(s/60))+"m ago";
  if(s<86400) return Math.round(s/3600)+"h ago";
  return Math.round(s/86400)+"d ago";
}
function kmBetween(lat1,lng1,lat2,lng2){
  const R=6371, rad=x=>x*Math.PI/180;
  const a=Math.sin(rad(lat2-lat1)/2)**2 +
          Math.cos(rad(lat1))*Math.cos(rad(lat2))*Math.sin(rad(lng2-lng1)/2)**2;
  return 2*R*Math.asin(Math.sqrt(a));
}
function factsFor(l){
  const f=[];
  if(l.bldg_class){
    const c=l.bldg_class.toUpperCase();
    if(c[0]==="R") f.push("Condo");
    if(c[0]==="D"||c==="R4") f.push("Elevator");
    else if("ABCS".includes(c[0])) f.push("Walk-up");
  }
  if(l.floors) f.push(l.floors+" fl"+(l.year_built?" · built "+l.year_built:""));
  if(l.station_name) f.push("🚇 "+l.station_name+(l.station_lines?" ("+l.station_lines+")":"")+" · "+Math.round(l.station_walk_min)+" min");
  const a=DATA&&DATA.anchor;
  if(a && l.lat!=null){ const km=kmBetween(l.lat,l.lng,a.lat,a.lng);
    f.push("📍 "+(km<10?km.toFixed(1):Math.round(km))+" km"); }
  return f;
}
function priceChg(r){
  if (r.prev_price==null || r.prev_price===r.price) return "";
  const drop = r.prev_price > r.price;
  return `<span class="pchg ${drop?"down":"up"}" title="was $${r.prev_price.toLocaleString()}">${drop?"↓":"↑"}</span>`;
}
function isStale(r){
  const seen = r.last_seen || r.first_seen;
  if (!seen || r.dead) return false;
  const days = (Date.now() - Date.parse(seen.replace(" ","T"))) / 86400000;
  return days > 21;   // not re-seen in any alert/source for 3 weeks — likely gone
}
function showErr(m){ $("banner").style.display="block"; $("banner").textContent=m; }
function showFlash(m){ $("flash").style.display="block"; $("flash").textContent=m; }
function clearMsgs(){ $("banner").style.display="none"; $("flash").style.display="none"; }

/* ---------- data ---------- */
async function load(){
  let d;
  try { d = await (await fetch("/api/listings")).json(); }
  catch(e){ return showErr("Can't reach the app — is it still running?"); }
  DATA = d;
  const c = d.counts, lc = d.last_check || {};
  let line = `${c.total||0} listings · ${c.high||0} high · ${c.medium||0} med · ${c.low||0} low`;
  if (lc.error) line += " · last check failed";
  else if (lc.at) line += ` · checked ${ago(lc.at)}`;
  $("counts").textContent = line;
  $("counts").title = lc.error ? lc.error :
    (d.check_every_minutes>0 ? `checks automatically every ${d.check_every_minutes} min while open` : "");
  const eb = $("emailBtn");
  eb.disabled = !d.saved;
  eb.textContent = d.saved ? `Email ♥ (${d.saved})` : "Email ♥";
  eb.title = d.email_to ? `send your ${d.saved||0} saved listing(s) to ${d.email_to}` : "";

  if (d.demo && !document.getElementById("demoBadge")){
    const b = document.createElement("span");
    b.id = "demoBadge"; b.className = "demobadge"; b.textContent = "DEMO DATA";
    document.querySelector("header").insertBefore(b, $("counts"));
  }
  const firstRun = !d.demo && !d.configured && !d.listings.length && !wizDone();
  $("fbar").style.display = firstRun ? "none" : "";
  $("seg").style.display = firstRun ? "none" : "";
  $("q").style.display = firstRun ? "none" : "";
  $("settingsLink").style.display = firstRun ? "none" : "";
  $("counts").style.display = firstRun ? "none" : "";
  if (firstRun){ startWizard("first"); return; }
  if (!load._hashRead){ load._hashRead = true; readHash(); }
  render();
}

function merged(){
  const act = DATA.listings.map(l => ({...l, dead:false}));
  if (FIL.status !== "all") return act;
  return act.concat(DATA.archived.map(l => ({...l, dead:true})));
}

function applyFilters(list){
  const q = FIL.q.trim().toLowerCase();
  return list.filter(r => {
    if (FIL.status==="active" && r.dead) return false;
    if (FIL.status==="saved" && r.status!=="saved") return false;
    if (FIL.beds!=="all"){
      const b = parseInt(FIL.beds,10);
      if (r.beds==null) return false;
      if (b===2 ? r.beds<2 : r.beds!==b) return false;
    }
    if (FIL.pri!=="all" && r.priority!==FIL.pri) return false;
    if (FIL.src==="nocl" && r.source==="craigslist") return false;
    if (FIL.src!=="all" && FIL.src!=="nocl" && r.source!==FIL.src) return false;
    if (FIL.maxP!=="any" && (r.price||0) > parseInt(FIL.maxP,10)) return false;
    if (q){
      const hay = [r.address, r.nickname, r.neighborhood, r.notes, r.source, r.broker]
        .map(x=>x||"").join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function sorted(list){
  const k = SORT.key, dir = SORT.dir;
  return [...list].sort((a,b)=>{
    let va, vb;
    if (k==="pri"){ va=PRI_ORD[a.priority]; vb=PRI_ORD[b.priority]; }
    else if (k==="name"){ va=(a.nickname||a.address||"").toLowerCase(); vb=(b.nickname||b.address||"").toLowerCase(); }
    else if (k==="hood"){ va=(a.neighborhood||"").toLowerCase(); vb=(b.neighborhood||"").toLowerCase(); }
    else if (k==="fee"){ va=a.no_fee?0:1; vb=b.no_fee?0:1; }
    else if (k==="source"){ va=a.source; vb=b.source; }
    else if (k==="avail"){ va=a.available_date||"9999"; vb=b.available_date||"9999"; }
    else { va=a[k]??-1; vb=b[k]??-1; }
    return (va<vb?-1:va>vb?1:0)*dir;
  });
}

/* ---------- shareable state: filters/sort/view live in the URL hash ---------- */
function syncHash(){
  const s = { q:FIL.q, beds:FIL.beds, pri:FIL.pri, maxP:FIL.maxP, status:FIL.status,
              src:FIL.src, sk:SORT.key, sd:SORT.dir, v:VIEW };
  const enc = Object.entries(s).filter(([,v]) => v!=="" && v!=null)
    .map(([k,v])=>`${k}=${encodeURIComponent(v)}`).join("&");
  history.replaceState(null, "", enc ? "#"+enc : location.pathname);
}
function readHash(){
  if (!location.hash) return;
  const p = new URLSearchParams(location.hash.slice(1));
  FIL.q = p.get("q") || "";
  for (const k of ["beds","pri","maxP","status","src"]) if (p.get(k)) FIL[k] = p.get(k);
  if (p.get("sk")) SORT = { key: p.get("sk"), dir: parseInt(p.get("sd")||"1",10) || 1 };
  if (p.get("v")==="map") VIEW = "map";
  // reflect into the controls
  $("q").value = FIL.q;
  $("f_beds").value = FIL.beds; $("f_pri").value = FIL.pri;
  $("f_maxp").value = FIL.maxP; $("f_status").value = FIL.status;
  $("f_src").value = FIL.src;
  $("segTable").classList.toggle("on", VIEW==="table");
  $("segMap").classList.toggle("on", VIEW==="map");
}

/* ---------- CSV export of the current filtered view ---------- */
function exportCsv(){
  const list = sorted(applyFilters(merged()));
  const cols = ["address","nickname","beds","baths","price","prev_price","neighborhood",
                "no_fee","available_date","source","priority","status","notes",
                "station_name","station_walk_min","url"];
  const cell = v => `"${(v??"").toString().replace(/"/g,'""')}"`;
  const csv = [cols.join(",")]
    .concat(list.map(r => cols.map(c=>cell(r[c])).join(","))).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], {type:"text/csv"}));
  a.download = `apartments-${new Date().toISOString().slice(0,10)}.csv`;
  a.click(); URL.revokeObjectURL(a.href);
}

/* ---------- render ---------- */
function render(){
  if (WIZ) wizExit();     // any table render supersedes an open wizard
  const list = sorted(applyFilters(merged()));
  $("shown").textContent = `showing ${list.length} of ${merged().length}`;
  $("mapToggle").style.display = VIEW==="table" ? "" : "none";
  $("mapToggle").textContent = MAP_OPEN ? "Hide map ▴" : "Show map ▾";
  syncHash();
  if (VIEW==="map"){ renderFullMap(list); return; }
  renderTable(list);
}

const COLS = [
  [null,"SEL"], ["pri","●"], ["name","Listing"], ["beds","Bd"], ["baths","Ba"], ["price","Price"],
  ["hood","Neighborhood"], ["fee","Fee"], ["avail","Avail"], ["source","Source"],
  [null,"Notes"], [null,""]
];

/* ---------- multi-select + bulk archive ---------- */
function toggleSel(id, on){
  on ? SELECTED.add(id) : SELECTED.delete(id);
  updateSelBar();
  const row = document.querySelector(`.trow[data-id="${id}"]`);
  if (row) row.classList.toggle("selected", on);
  const cb = document.querySelector(`.selbox[data-id="${id}"]`);
  if (cb) cb.checked = on;
}
function toggleSelAll(on){
  document.querySelectorAll(".selbox").forEach(cb => {
    toggleSel(parseInt(cb.dataset.id, 10), on);
  });
}
function clearSel(){
  SELECTED.clear();
  document.querySelectorAll(".selbox").forEach(cb => cb.checked = false);
  document.querySelectorAll(".trow.selected").forEach(r => r.classList.remove("selected"));
  updateSelBar();
}
function updateSelBar(){
  const bar = $("selbar");
  if (!bar) return;
  bar.style.display = SELECTED.size ? "flex" : "none";
  const n = $("selcount");
  if (n) n.textContent = `${SELECTED.size} selected`;
}
async function bulkArchive(){
  if (!SELECTED.size) return;
  const ids = [...SELECTED];
  clearMsgs();
  for (const id of ids) {
    await fetch(`/api/listings/${id}/dismiss`, { method: "POST" });
  }
  SELECTED.clear();
  showFlash(`Archived ${ids.length} listing${ids.length===1?"":"s"} — find them under "All incl. archived".`);
  await load();
}

function renderTable(list){
  const arrow = k => SORT.key===k ? (SORT.dir===1?"▲":"▼") : "";
  const head = COLS.map(([k,label]) =>
    label==="SEL"
      ? `<div class="th selth"><input type="checkbox" title="select all shown"
           onchange="toggleSelAll(this.checked)"></div>`
      : `<div class="th" ${k?`onclick="sortBy('${k}')"`:""}>${label} <span class="arr">${arrow(k)}</span></div>`).join("");

  const rows = list.map(r=>{
    const saved = r.status==="saved";
    const facts = factsFor(r);
    const title = facts.length ? ` title="${esc(facts.join(" · "))}"` : "";
    return `<div class="trow ${r.dead?"dead":""} ${isStale(r)?"stale":""} ${SELECTED.has(r.id)?"selected":""}" data-id="${r.id}"
      onmouseenter="pinHot(${r.id},true)" onmouseleave="pinHot(${r.id},false)">
      <input type="checkbox" class="selbox" data-id="${r.id}" ${SELECTED.has(r.id)?"checked":""}
        onchange="toggleSel(${r.id}, this.checked)">
      <div class="dot" title="${r.priority} priority" style="background:${DOT[r.priority]||"#a8a29e"}"></div>
      <div class="namecell">
        <div class="nameline">
          <input class="edit name" value="${esc(r.nickname||"")}" placeholder="${esc((r.address||"").split(" #")[0])}"
            onchange="saveName(${r.id}, this.value)">
          ${(r.is_new && r.status==="new" && !r.dead) ? `<span class="newtag">NEW</span>` : ``}
        </div>
        ${r.url ? `<a class="addr" href="${esc(r.url)}" target="_blank" rel="noreferrer"${title}>${esc(r.address||"")} ↗</a>`
                : `<span class="addr"${title}>${esc(r.address||"")}</span>`}
      </div>
      <div class="num">${r.beds==null?"—":(r.beds===0?"St.":r.beds)}</div>
      <div class="num">${r.baths==null?"—":r.baths}</div>
      <div class="num price">$${(r.price||0).toLocaleString()}${priceChg(r)}</div>
      <div class="hood">${esc(r.neighborhood||"—")}</div>
      <div><span class="fee ${r.no_fee?"no":"yes"}">${r.no_fee?"no fee":"fee"}</span></div>
      <div class="avail">${fmtDate(r.available_date)}</div>
      <div class="src">${esc(r.source||"")}</div>
      <input class="edit note ${r.notes?"":"blank"}" value="${esc(r.notes||"")}" placeholder="add note…"
        onchange="saveNote(${r.id}, this.value)">
      <div class="acts">
        <button class="save ${saved?"on":""}" title="Save" onclick="act(${r.id},'${saved?"unsave":"save"}')">${saved?"♥ saved":"♥"}</button>
        <button title="${r.dead?"Restore":"Archive"}" onclick="${r.dead?`restoreRow(${r.id})`:`act(${r.id},'dismiss')`}">${r.dead?"restore":"✕"}</button>
      </div>
    </div>`;
  }).join("");

  $("body").innerHTML =
    (MAP_OPEN ? `<div id="mapstrip"></div>` : ``) +
    `<div class="tablebox"><div class="thead">${head}</div>${rows}
      ${list.length ? "" : `<div class="tempty">No listings match the current filters.</div>`}</div>
    <div class="hintline">Click any column header to sort · click a name or note to edit ·
      hover an address for building &amp; subway facts · ♥ saves, ✕ archives</div>`;
  if (MAP_OPEN) initStrip(list);
}

/* ---------- maps ---------- */
function destroyMap(){ if (MAP){ MAP.remove(); MAP=null; MARKERS={}; } }

function baseMap(elId){
  destroyMap();
  MAP = L.map(elId, { zoomControl: elId==="mapfull" });
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    { maxZoom:19, attribution:"© OpenStreetMap contributors" }).addTo(MAP);
  return MAP;
}

function popupHtml(l){
  const img = l.image_url ? `<img src="${esc(l.image_url)}">` : "";
  const facts = factsFor(l);
  return `<div class="pp">${img}<b>$${(l.price||0).toLocaleString()}</b> · ${esc(l.neighborhood||"")}<br>`+
    `${esc(l.nickname||l.address||"")}<br>`+
    `${l.beds==null?"":(l.beds===0?"Studio":l.beds+" bd")}${l.baths!=null?` · ${l.baths} ba`:""}`+
    (facts.length?`<br><span style="color:#78716c;font-size:12px">${esc(facts.join(" · "))}</span>`:"")+
    (l.url?`<br><a href="${esc(l.url)}" target="_blank" rel="noreferrer">View listing →</a>`:"")+`</div>`;
}

function initStrip(list){
  if (typeof L==="undefined" || !$("mapstrip")) return;
  const m = baseMap("mapstrip");
  const pts=[];
  for (const l of list){
    if (l.lat==null || l.dead) continue;
    const mk = L.circleMarker([l.lat,l.lng], { radius:6.5, color:"#fff", weight:2,
      fillColor:DOT[l.priority]||"#a8a29e", fillOpacity:.95 });
    mk.bindTooltip(`${esc(l.nickname||l.address)} — $${(l.price||0).toLocaleString()}`);
    mk.bindPopup(popupHtml(l));
    // clicking a pin selects its table row and scrolls it into view
    mk.on("click", () => {
      toggleSel(l.id, !SELECTED.has(l.id));
      const row = document.querySelector(`.trow[data-id="${l.id}"]`);
      if (row){
        row.scrollIntoView({ behavior:"smooth", block:"center" });
        row.classList.add("flash-row");
        setTimeout(() => row.classList.remove("flash-row"), 1200);
      }
    });
    mk.addTo(m); MARKERS[l.id]=mk; pts.push([l.lat,l.lng]);
  }
  if (pts.length) m.fitBounds(pts, { padding:[24,24], maxZoom:14 });
  else m.setView([40.73,-73.97], 11);
}

function renderFullMap(list){
  $("body").innerHTML = `<div id="mapfull"></div>
    <div class="hintline">Hover a pin for details · filters and search apply here too</div>`;
  if (typeof L==="undefined") return;
  const m = baseMap("mapfull");
  const pts=[];
  for (const l of list){
    if (l.lat==null || l.dead) continue;
    const mk = L.circleMarker([l.lat,l.lng], { radius:7.5, color:"#fff", weight:2,
      fillColor:DOT[l.priority]||"#a8a29e", fillOpacity:.95 });
    mk.bindTooltip(`$${(l.price||0).toLocaleString()} · ${esc(l.nickname||l.neighborhood||"")}`,
      { permanent:true, direction:"right", offset:[8,0], className:"biglabel" });
    mk.bindPopup(popupHtml(l));
    mk.addTo(m); pts.push([l.lat,l.lng]);
  }
  if (pts.length) m.fitBounds(pts, { padding:[46,46], maxZoom:14 });
  else m.setView([40.73,-73.97], 11);
}

function pinHot(id, on){
  const mk = MARKERS[id];
  if (!mk) return;
  mk.setStyle(on ? { radius:9.5, weight:4, color:"rgba(47,94,140,.4)" }
                 : { radius:6.5, weight:2, color:"#fff" });
  if (on) mk.bringToFront();
}

/* ---------- interactions ---------- */
function setView(v){
  VIEW = v; clearMsgs();
  $("segTable").classList.toggle("on", v==="table");
  $("segMap").classList.toggle("on", v==="map");
  render();
}
function toggleStrip(){ MAP_OPEN = !MAP_OPEN; render(); }
function sortBy(k){
  SORT = SORT.key===k ? { key:k, dir:-SORT.dir } : { key:k, dir:1 };
  render();
}
function onSearch(){ FIL.q = $("q").value; render(); }
function onFilter(){
  FIL.beds=$("f_beds").value; FIL.pri=$("f_pri").value;
  FIL.maxP=$("f_maxp").value; FIL.status=$("f_status").value;
  FIL.src=$("f_src").value;
  render();
}

async function saveName(id, text){
  const l = (DATA.listings.concat(DATA.archived)).find(x=>x.id===id);
  if (!l || (l.nickname||"")===text) return;
  await fetch(`/api/listings/${id}/name`, { method:"POST",
    headers:{"Content-Type":"application/json"}, body:JSON.stringify({text}) });
  l.nickname = text;
}
async function saveNote(id, text){
  const l = (DATA.listings.concat(DATA.archived)).find(x=>x.id===id);
  if (!l || (l.notes||"")===text) return;
  await fetch(`/api/listings/${id}/note`, { method:"POST",
    headers:{"Content-Type":"application/json"}, body:JSON.stringify({text}) });
  l.notes = text;
}
async function act(id, action){
  clearMsgs();
  try{
    const r = await fetch(`/api/listings/${id}/${action}`, { method:"POST" });
    if (!r.ok){ const d=await r.json(); showErr(d.error||"That didn't work."); return; }
    await load();
  }catch(e){ showErr(String(e)); }
}
async function restoreRow(id){
  await fetch(`/api/listings/${id}/restore`, { method:"POST" });
  await load();
}

/* ---------- header actions ---------- */
async function pull(){
  const btn=$("pullBtn"); btn.disabled=true; btn.textContent="Checking…"; clearMsgs();
  try{
    const r=await fetch("/api/pull",{method:"POST"});
    const d=await r.json();
    if(!r.ok) showErr(d.error||"Couldn't check your inbox.");
    else {
      const s=d.stats, n=s.new;
      if (d.mail_error){
        // email failed but scrapers still ran — never swallow the mail problem
        showErr(d.mail_error);
      } else if ((s.emails||0)===0){
        showErr(`Checked ${d.user||"your Gmail"} — no StreetEasy or Zillow alert emails in the last 30 days. `+
                `Alerts only arrive if you create a saved-search alert on streeteasy.com / zillow.com `+
                `and it emails THIS address. (Craigslist still runs without email.)`);
      }
      const parts=[];
      if (s.emails) parts.push(`read ${s.emails} alert email${s.emails===1?"":"s"}`);
      parts.push(`${s.found} listing${s.found===1?"":"s"} found`);
      parts.push(n ? `${n} new` : "0 new");
      if (s.skipped) parts.push(`${s.skipped} outside your searches/area`);
      showFlash(`Check done: ${parts.join(" · ")}.`);
      await load(); }
  }catch(e){ showErr(String(e)); }
  finally{ btn.disabled=false; btn.textContent="Check now"; }
}

async function emailSaved(){
  const btn=$("emailBtn"); if(btn.disabled) return;
  btn.disabled=true; const orig=btn.textContent; btn.textContent="Sending…"; clearMsgs();
  try{
    const r=await fetch("/api/email-saved",{method:"POST"});
    const d=await r.json();
    if(!r.ok) showErr(d.error||"Couldn't send the email.");
    else showFlash(`Emailed ${d.sent} saved listing(s) to ${d.to}.`);
  }catch(e){ showErr(String(e)); }
  finally{ btn.disabled=false; btn.textContent=orig; }
}

/* ---------- setup wizard / settings ----------
   Four steps (Gmail · Area · Searches · Go) rendered into #body, backed by
   GET/POST /api/settings. The same wizard is the Settings page: it opens on a
   step chooser instead of step 1 and saves from wherever you are. */
const WIZ_NAMES = ["Gmail","Area","Searches","Go"];
const WIZ_BOROS = [["manhattan","Manhattan"],["brooklyn","Brooklyn"],["queens","Queens"],
                   ["bronx","Bronx"],["staten_island","Staten Island"],
                   ["jersey_city","Jersey City"]];
const PLACEHOLDER_GMAIL = "you@gmail.com";
const SETUP_FLAG = "rental-inbox.setup-done";
const BOXSTYLE = { color:"#2f5e8c", weight:1.5, fillOpacity:.08 };
let WIZ = null;                                   // {mode:"first"|"settings", step, data, err}
let WIZMAP = null, WIZBOX = null, WIZSTART = null, WIZDRAW = false;

/* A scrapers-only setup never becomes `configured` (that needs Gmail), so the
   server can't tell "finished the wizard" from "never ran it" — remember it here. */
function wizDone(){ try { return localStorage.getItem(SETUP_FLAG)==="1"; } catch(e){ return false; } }
function wizMarkDone(){ try { localStorage.setItem(SETUP_FLAG,"1"); } catch(e){} }

function wizDefaults(){
  return { gmail:"", app_password:"", email_to:"", boroughs:["manhattan"], bounds:null,
           anchor:"", no_fee_preferred:true, move_in:"",
           searches:[{name:"one_two_br", max_price:5000, beds_min:1, beds_max:2, baths_min:1},
                     {name:"studio", max_price:3200, beds_min:0, beds_max:0, baths_min:1}],
           new_per_check:10, check_every_minutes:30 };
}

async function startWizard(mode){
  clearMsgs();
  const data = wizDefaults();
  try{
    const s = await (await fetch("/api/settings")).json();
    for (const k of Object.keys(data))
      if (k!=="app_password" && s[k]!=null) data[k] = s[k];
    if (mode==="first"){
      // the shipped placeholder config isn't an answer the user gave
      if (data.gmail === PLACEHOLDER_GMAIL) data.gmail = "";
      if (data.email_to === PLACEHOLDER_GMAIL) data.email_to = "";
      data.boroughs = ["manhattan"]; data.bounds = null;
    }
  }catch(e){ /* offline/first boot — defaults are fine */ }
  if (mode==="settings"){
    $("fbar").style.display="none";
    if ($("selbar")) $("selbar").style.display="none";
  }
  WIZ = { mode, step: mode==="first" ? 1 : 0, data, err:"" };
  renderWizard();
}
function showSettings(){ startWizard("settings"); }

function wizExit(){
  wizMapDestroy(); WIZ = null;
  for (const id of ["fbar","seg","q","settingsLink","counts"]) if ($(id)) $(id).style.display="";
  updateSelBar();
}
function wizCancel(){ wizExit(); clearMsgs(); if (DATA) render(); else load(); }

function wizGoto(step){
  wizHarvest(); WIZ.err = ""; WIZ.step = step; renderWizard();
}

/* ---------- wizard: reading the DOM back into WIZ.data ---------- */
function wizVal(id){ const el=$(id); return el ? el.value.trim() : null; }
function wizHarvest(){
  if (!WIZ) return;
  const d = WIZ.data;
  if (WIZ.step===1){
    if (wizVal("wiz_gmail")!=null) d.gmail = wizVal("wiz_gmail");
    if ($("wiz_pass")) d.app_password = $("wiz_pass").value.replace(/\s/g,"");
    if (wizVal("wiz_to")!=null) d.email_to = wizVal("wiz_to");
  } else if (WIZ.step===2){
    const boxes = document.querySelectorAll(".wiz-boros input");
    if (boxes.length) d.boroughs = [...boxes].filter(c=>c.checked).map(c=>c.value);
  } else if (WIZ.step===3){
    if (document.querySelector(".wiz-row")) d.searches = wizReadRows();
    if (wizVal("wiz_anchor")!=null) d.anchor = wizVal("wiz_anchor");
    if ($("wiz_nofee")) d.no_fee_preferred = $("wiz_nofee").checked;
    if (wizVal("wiz_movein")!=null) d.move_in = wizVal("wiz_movein");
    if ($("wiz_npc")) d.new_per_check = Math.max(0, parseInt($("wiz_npc").value,10) || 0);
    if ($("wiz_every")) d.check_every_minutes = Math.max(0, parseInt($("wiz_every").value,10) || 0);
  }
}
function wizReadRows(){
  const used = new Set();
  return [...document.querySelectorAll(".wiz-row")].map(r=>{
    const g = c => r.querySelector("."+c).value;
    const s = { beds_min:parseInt(g("r_bmin"),10), beds_max:parseInt(g("r_bmax"),10),
                baths_min:parseInt(g("r_ba"),10), max_price:parseInt(g("r_price"),10)||0 };
    s.name = wizRowName(s, used);
    return s;
  });
}
function wizRowName(s, used){
  const base = (s.beds_min===0 && s.beds_max===0) ? "studio"
    : s.beds_min===s.beds_max ? `${s.beds_min}br` : `${s.beds_min}_${s.beds_max}br`;
  let n = base, k = 2;
  while (used.has(n)) n = `${base}_${k++}`;
  used.add(n); return n;
}

/* ---------- wizard: render ---------- */
function renderWizard(){
  wizMapDestroy();
  const s = WIZ.step;
  const html = s===0 ? wizChooser() : s===1 ? wizGmail() : s===2 ? wizArea()
             : s===3 ? wizSearches() : wizGo();
  $("body").innerHTML = html;
  if (s===2) wizMapInit();
  window.scrollTo(0,0);
}

function wizShell(title, sub, body, foot){
  const steps = WIZ.mode==="first"
    ? `<div class="wiz-steps">` + WIZ_NAMES.map((n,i)=>
        `<span class="${WIZ.step===i+1?"on":""}">${i+1} ${n}</span>`).join(`<i>·</i>`) + `</div>`
    : WIZ.step===0 ? ``   // the chooser's own heading already says Settings
    : `<div class="wiz-steps"><span class="on">Settings</span></div>`;
  return `<div class="wiz">${steps}<h2>${title}</h2>` +
    (sub ? `<p class="wiz-sub">${sub}</p>` : ``) +
    (WIZ.err ? `<div class="wiz-err">${esc(WIZ.err)}</div>` : ``) +
    body + `<div class="wiz-foot">${foot}</div></div>`;
}
/* First-run walks 1→4; Settings edits one section and saves from anywhere. */
function wizFoot(nextStep, nextLabel, extra){
  if (WIZ.mode==="settings")
    return (extra||``) + `<div class="right">
      <button class="btn" onclick="wizGoto(0)">Back</button>
      <button class="btn primary" id="wizGo" onclick="wizSave()">Save changes</button></div>`;
  return (extra||``) + `<div class="right">
    ${WIZ.step>1 ? `<button class="btn" onclick="wizGoto(${WIZ.step-1})">Back</button>` : ``}
    <button class="btn primary" onclick="wizGoto(${nextStep})">${nextLabel||"Next"}</button></div>`;
}

function wizChooser(){
  const d = WIZ.data;
  const area = wizAreaText();
  const rows = [
    [1,"Gmail", d.gmail ? esc(d.gmail) : "not connected — scrapers only"],
    [2,"Area", area],
    [3,"Searches", `${d.searches.length} search${d.searches.length===1?"":"es"}` +
       (d.anchor ? ` · anchored at ${esc(d.anchor)}` : ``)],
  ].map(([st,name,val]) =>
    `<div class="wiz-pick" onclick="wizGoto(${st})"><span>${name}</span>
       <span class="wiz-pick-val">${val}</span><span class="wiz-pick-go">Edit</span></div>`).join("");
  return wizShell("Settings", "", `<div class="wiz-picks">${rows}</div>`,
    `<div class="right"><button class="btn" onclick="wizCancel()">Done</button>
     <button class="btn primary" id="wizGo" onclick="wizSave()">Save changes</button></div>`);
}

function wizGmail(){
  const d = WIZ.data;
  const body = `
    <label for="wiz_gmail">Gmail address</label>
    <input class="f" id="wiz_gmail" type="email" autocomplete="off" placeholder="name@gmail.com"
      value="${esc(d.gmail)}">
    <label for="wiz_pass">App password</label>
    <input class="f" id="wiz_pass" type="password" autocomplete="off" placeholder="xxxx xxxx xxxx xxxx">
    <div class="hint">Stored only in a file on this computer (~/rental-inbox/.env), never sent anywhere else.
      ${WIZ.mode==="settings" ? `Leave blank to keep the current one.` : ``}</div>
    <label for="wiz_to">Send saved listings to</label>
    <input class="f" id="wiz_to" type="email" placeholder="defaults to your Gmail" value="${esc(d.email_to)}">
    <details><summary>How to get an app password</summary>
      <ol>
        <li>Turn on 2-Step Verification for your Google account.</li>
        <li>Open <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">myaccount.google.com/apppasswords</a> and create one named “Mail”.</li>
        <li>Copy the 16 characters into the field above — spaces don't matter.</li>
      </ol>
      <p>You also need a StreetEasy or Zillow saved search with email alerts turned
      on; this app reads those alert emails and ranks what they contain.</p>
    </details>`;
  const skip = WIZ.mode==="first"
    ? `<span class="wiz-link" onclick="wizSkipGmail()">Skip — I'll use scrapers only</span>` : ``;
  return wizShell("Connect your Gmail",
    "StreetEasy and Zillow email you every new match for a saved search. This app reads those alert emails from your own inbox. Everything stays on this computer.",
    body, wizFoot(2, "Next", skip));
}
function wizSkipGmail(){
  WIZ.data.gmail = ""; WIZ.data.app_password = ""; WIZ.data.email_to = "";
  WIZ.err = ""; WIZ.step = 2; renderWizard();
}

function wizArea(){
  const d = WIZ.data;
  const boxes = WIZ_BOROS.map(([v,label]) =>
    `<label><input type="checkbox" value="${v}" ${d.boroughs.includes(v)?"checked":""}>${label}</label>`).join("");
  const body = `
    <div class="wiz-boros">${boxes}</div>
    <div class="wiz-map" id="wizmap"></div>
    <div class="wiz-maprow">
      <button class="btn" id="wizDrawBtn" onclick="wizDrawToggle()">Draw a box</button>
      <span class="wiz-link" onclick="wizClearBox()">Clear box</span>
      <span class="wiz-box" id="wizBoxInfo">${wizBoxText()}</span>
    </div>`;
  return wizShell("Where are you looking?",
    "Listings outside your area are archived automatically. The optional box narrows it further — only listings inside both the selected areas and the box are kept.",
    body, wizFoot(3));
}
function wizBoxText(){
  const b = WIZ.data.bounds;
  return b ? `box ${b[0].toFixed(3)}, ${b[1].toFixed(3)} → ${b[2].toFixed(3)}, ${b[3].toFixed(3)}`
           : `no box — areas only`;
}
function wizMapDestroy(){
  if (WIZMAP){ WIZMAP.remove(); }
  WIZMAP = null; WIZBOX = null; WIZSTART = null; WIZDRAW = false;
}
function wizMapInit(){
  if (typeof L === "undefined" || !$("wizmap")) return;
  WIZMAP = L.map("wizmap", { zoomControl:true });
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    { maxZoom:19, attribution:"© OpenStreetMap contributors" }).addTo(WIZMAP);
  WIZMAP.setView([40.73,-73.98], 11);
  const b = WIZ.data.bounds;
  if (b) WIZBOX = L.rectangle([[b[0],b[1]],[b[2],b[3]]], BOXSTYLE).addTo(WIZMAP);
  WIZMAP.on("mousedown", e => {
    if (!WIZDRAW) return;
    WIZSTART = e.latlng;
    if (WIZBOX) WIZMAP.removeLayer(WIZBOX);
    WIZBOX = L.rectangle([WIZSTART, WIZSTART], BOXSTYLE).addTo(WIZMAP);
  });
  WIZMAP.on("mousemove", e => { if (WIZSTART) WIZBOX.setBounds(L.latLngBounds(WIZSTART, e.latlng)); });
  WIZMAP.on("mouseup", e => {
    if (!WIZSTART) return;
    const bb = L.latLngBounds(WIZSTART, e.latlng);
    WIZSTART = null;
    // a plain click isn't a box — drop it and stay in draw mode
    if (bb.getNorth()-bb.getSouth() < 0.002 || bb.getEast()-bb.getWest() < 0.002){
      WIZMAP.removeLayer(WIZBOX); WIZBOX = null; return;
    }
    WIZBOX.setBounds(bb);
    WIZ.data.bounds = [bb.getSouth(), bb.getWest(), bb.getNorth(), bb.getEast()];
    wizDrawToggle();
  });
  setTimeout(()=>{ if (WIZMAP) WIZMAP.invalidateSize(); }, 0);
}
function wizDrawToggle(){
  if (!WIZMAP) return;
  WIZDRAW = !WIZDRAW;
  WIZDRAW ? WIZMAP.dragging.disable() : WIZMAP.dragging.enable();
  WIZMAP.getContainer().style.cursor = WIZDRAW ? "crosshair" : "";
  $("wizDrawBtn").textContent = WIZDRAW ? "Drawing — drag on the map" : "Draw a box";
  $("wizDrawBtn").classList.toggle("primary", WIZDRAW);
  $("wizBoxInfo").textContent = wizBoxText();
}
function wizClearBox(){
  WIZ.data.bounds = null;
  if (WIZBOX && WIZMAP){ WIZMAP.removeLayer(WIZBOX); WIZBOX = null; }
  $("wizBoxInfo").textContent = wizBoxText();
}

const BEDS = [[0,"Studio"],[1,"1"],[2,"2"],[3,"3"],[4,"4"]];
function wizOpts(list, val){
  return list.map(([v,l])=>`<option value="${v}" ${v===val?"selected":""}>${l}</option>`).join("");
}
function wizRowsHtml(){
  const rows = WIZ.data.searches.map((s,i)=>`
    <div class="wiz-row">
      <select class="r_bmin">${wizOpts(BEDS, s.beds_min)}</select>
      <select class="r_bmax">${wizOpts(BEDS.concat([[99,"4+"]]), s.beds_max)}</select>
      <select class="r_ba">${wizOpts([[0,"Any"],[1,"1"],[2,"2"],[3,"3"]], s.baths_min)}</select>
      <input class="r_price" type="number" min="0" step="100" value="${s.max_price}">
      <button class="rx" title="Remove this search" onclick="wizDelRow(${i})">✕</button>
    </div>`).join("");
  return `<div class="wiz-rowhead"><span>Beds min</span><span>Beds max</span><span>Baths min</span>
    <span>Max price</span><span></span></div>${rows}`;
}
function wizSearches(){
  const d = WIZ.data;
  const body = `
    <div id="wizRows">${wizRowsHtml()}</div>
    <div class="wiz-addrow"><span class="wiz-link" onclick="wizAddRow()">+ Add search</span></div>
    <label for="wiz_anchor">Anchor address</label>
    <input class="f" id="wiz_anchor" type="text" value="${esc(d.anchor)}"
      placeholder="optional — a street address works best, e.g. 401 9th Ave">
    <div class="hint">Optional — shown as a distance on every listing.</div>
    <label for="wiz_movein">Move-in date</label>
    <input class="f" id="wiz_movein" type="date" value="${esc(d.move_in)}">
    <label class="wiz-check"><input type="checkbox" id="wiz_nofee" ${d.no_fee_preferred?"checked":""}>
      Prefer no-fee listings</label>
    <details><summary>Advanced</summary>
      <label for="wiz_npc">New listings per check, from scraped sources</label>
      <input class="f" id="wiz_npc" type="number" min="0" step="1" value="${d.new_per_check}">
      <label for="wiz_every">Check every (minutes, 0 = off)</label>
      <input class="f" id="wiz_every" type="number" min="0" step="5" value="${d.check_every_minutes}">
    </details>`;
  return wizShell("What are you looking for?",
    "One row per apartment type. Each listing is filed under the first row it matches; listings matching none are dropped.",
    body, wizFoot(4));
}
function wizAddRow(){
  WIZ.data.searches = wizReadRows();
  WIZ.data.searches.push({ name:"", max_price:4000, beds_min:1, beds_max:1, baths_min:1 });
  $("wizRows").innerHTML = wizRowsHtml();
}
function wizDelRow(i){
  const rows = wizReadRows();
  rows.splice(i,1);
  WIZ.data.searches = rows;
  $("wizRows").innerHTML = wizRowsHtml();
}

function wizAreaText(){
  const d = WIZ.data;
  const names = d.boroughs.map(b => (WIZ_BOROS.find(x=>x[0]===b)||[b,b])[1]);
  const area = (names.length===5 && !d.boroughs.includes("jersey_city")) ? "All of NYC" : names.length ? names.join(" + ") : "no area selected";
  return area + (d.bounds ? " + box" : "");
}
function wizGo(){
  const d = WIZ.data;
  const n = d.searches.length;
  const summary = `${n} search${n===1?"":"es"} · ${wizAreaText()} · ` +
    (d.gmail ? `Gmail — verified on Start` : `scrapers only`);
  const list = d.searches.map(s => {
    const beds = s.beds_min===s.beds_max
      ? (s.beds_min===0 ? "Studio" : `${s.beds_min} bd`)
      : `${s.beds_min===0?"Studio":s.beds_min}–${s.beds_max>=5?"4+":s.beds_max} bd`;
    return `<div>${beds} · ${s.baths_min?`${s.baths_min}+ ba · `:``}up to $${(s.max_price||0).toLocaleString()}</div>`;
  }).join("");
  const body = `<p class="wiz-summary">${esc(summary)}</p><div class="wiz-recap">${list}</div>` +
    `<div class="hint">Craigslist runs on every check with no account needed; StreetEasy and Zillow
     arrive through your Gmail alerts. You can change any of this later under Settings.</div>`;
  return wizShell("Ready", "", body,
    `<div class="right">
       <button class="btn" onclick="wizGoto(3)">Back</button>
       <button class="btn primary" id="wizGo" onclick="wizSave()">Start hunting</button></div>`);
}

function wizErrStep(msg){
  const m = (msg||"").toLowerCase();
  if (m.includes("gmail") || m.includes("app password")) return 1;
  if (m.includes("search")) return 3;
  return WIZ.step;
}
async function wizSave(){
  wizHarvest();
  const d = WIZ.data, btn = $("wizGo"), label = btn ? btn.textContent : "";
  if (btn){ btn.disabled = true; btn.textContent = "Saving…"; }
  const payload = { gmail:d.gmail, email_to:d.email_to, boroughs:d.boroughs, bounds:d.bounds,
                    anchor:d.anchor, no_fee_preferred:d.no_fee_preferred, move_in:d.move_in,
                    searches:d.searches, new_per_check:d.new_per_check,
                    check_every_minutes:d.check_every_minutes };
  if (d.app_password) payload.app_password = d.app_password;
  try{
    const r = await fetch("/api/settings", { method:"POST",
      headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload) });
    const out = await r.json();
    if (!r.ok){
      WIZ.err = out.error || "Couldn't save those settings.";
      WIZ.step = wizErrStep(WIZ.err);
      renderWizard();
      return;
    }
  }catch(e){
    WIZ.err = String(e);
    if (btn){ btn.disabled = false; btn.textContent = label; }
    return renderWizard();
  }
  const firstRun = WIZ.mode==="first";
  wizMarkDone(); wizExit();
  VIEW = "table";
  showFlash(firstRun ? "Saved. Checking for listings…" : "Settings saved.");
  await load();
  if (firstRun) await pull();
}

/* Gentle background refresh — never mid-typing, never during setup. */
setInterval(() => {
  const typing = document.activeElement &&
    ["TEXTAREA","INPUT","SELECT"].includes(document.activeElement.tagName);
  // table view only: refreshing the Map view would reset the user's pan/zoom
  if (VIEW==="table" && DATA && DATA.configured && !typing && !WIZ) load();
}, 60_000);

load();
