const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let role = null, view = "dash";

async function api(url, method = "GET", body) {
  const r = await fetch(url, {method, headers: {"Content-Type": "application/json"}, body: body ? JSON.stringify(body) : undefined});
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && url !== "/api/login") { showLogin(); throw new Error("login"); }
  if (!r.ok) { toast(d.error || "Something went wrong"); throw new Error(d.error); }
  return d;
}
function toast(m) { const t = $("#toast"); t.textContent = m; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 2500); }
function showLogin() { $("#login").classList.remove("hidden"); $("#app").classList.add("hidden"); }
function showApp() { $("#login").classList.add("hidden"); $("#app").classList.remove("hidden"); $("#nav").classList.toggle("hidden", role === "parent"); document.querySelector("[data-v=parents]").classList.toggle("hidden", role !== "admin"); role === "parent" ? parentView() : render(); }

$("#loginBtn").onclick = async () => {
  try { const d = await api("/api/login", "POST", {username: $("#u").value, password: $("#p").value}); role = d.role; $("#loginErr").textContent = ""; showApp(); }
  catch (e) { $("#loginErr").textContent = "Wrong username or password"; }
};
$("#p").addEventListener("keydown", e => e.key === "Enter" && $("#loginBtn").click());
$("#logout").onclick = async () => { await fetch("/api/logout", {method: "POST"}); showLogin(); };
$("#nav").onclick = e => { const v = e.target.dataset.v; if (!v) return; view = v; document.querySelectorAll("#nav button").forEach(b => b.classList.toggle("on", b === e.target)); render(); };

function render() { ({dash, students, att, marks, parents})[view](); }

async function dash() {
  const s = await api("/api/stats");
  $("#view").innerHTML = `<h2>Dashboard</h2><div class="cards">
    <div class="stat"><b>${s.total}</b>Students</div>
    <div class="stat"><b>${s.present_today}</b>Present today</div>
    <div class="stat"><b>${s.avg_score ?? "–"}${s.avg_score ? "%" : ""}</b>Average score</div></div>
    <div class="panel"><h3>Attendance below 75%</h3>${s.low_attendance.length ?
      `<table><tr><th>Name</th><th>Class</th><th>Attendance</th></tr>${s.low_attendance.map(r => `<tr><td>${esc(r.name)}</td><td>${esc(r.class)}</td><td>${r.pct}%</td></tr>`).join("")}</table>`
      : "<p>No students are below 75%, or no attendance has been taken yet.</p>"}</div>`;
}

async function students(q = "") {
  const rows = await api("/api/students?q=" + encodeURIComponent(q));
  $("#view").innerHTML = `<h2>Students</h2>
  <div class="panel"><div class="row">
    <input id="sr" placeholder="Roll no."><input id="sn" placeholder="Full name"><input id="sc" placeholder="Class"><input id="sg" placeholder="Guardian"><input id="sp" placeholder="Parent phone (e.g. 9876543210)">
    <button id="add">Add student</button></div></div>
  <div class="panel"><div class="row"><input id="q" placeholder="Search by name, roll or class" value="${esc(q)}"><a href="/api/export/students.csv"><button>Download CSV</button></a></div>
  <table><tr><th>Roll</th><th>Name</th><th>Class</th><th>Guardian</th><th>Phone</th><th></th></tr>
  ${rows.map(r => `<tr><td>${esc(r.roll)}</td><td>${esc(r.name)}</td><td>${esc(r.class)}</td><td>${esc(r.guardian)}</td><td>${esc(r.phone)}</td>
  <td>${role === "admin" ? `<button data-del="${r.id}">Move to trash</button>` : ""}</td></tr>`).join("") || "<tr><td colspan=6>No students yet. Add the first one above.</td></tr>"}</table></div>`;
  $("#add").onclick = async () => { await api("/api/students", "POST", {roll: $("#sr").value, name: $("#sn").value, class: $("#sc").value, guardian: $("#sg").value, phone: $("#sp").value}); toast("Student added"); students(); };
  $("#q").oninput = e => { clearTimeout(window.t); window.t = setTimeout(() => students(e.target.value), 300); };
  document.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (confirm("Move this student to trash? Admin data is purged after 1 year.")) { await api("/api/students/" + b.dataset.del, "DELETE"); students(); } });
}

async function att() {
  const date = new Date().toISOString().slice(0, 10);
  $("#view").innerHTML = `<h2>Attendance</h2><div class="panel"><div class="row"><input type="date" id="d" value="${date}"><button id="save">Save attendance</button></div><div id="list"></div></div><div class="panel"><h3>Recent parent alerts</h3><div id="al"></div></div>`;
  const loadAl = async () => { const r = await api("/api/alerts"); $("#al").innerHTML = r.length ? `<table><tr><th>Date</th><th>Student</th><th>Channel</th><th>Status</th></tr>${r.map(x => `<tr><td>${esc(x.date)}</td><td>${esc(x.name)}</td><td>${esc(x.channel)}</td><td title="${esc(x.detail)}">${esc(x.status)}${x.detail ? " – " + esc(x.detail) : ""}</td></tr>`).join("")}</table>` : "No alerts yet. They are sent when today's attendance is saved with absent students."; }; loadAl();
  const load = async () => {
    const rows = await api("/api/attendance?date=" + $("#d").value);
    $("#list").innerHTML = `<table><tr><th>Roll</th><th>Name</th><th>Class</th><th>Status</th></tr>${rows.map(r => `<tr><td>${esc(r.roll)}</td><td>${esc(r.name)}</td><td>${esc(r.class)}</td>
      <td><select data-id="${r.id}"><option value="P" ${r.status !== "A" ? "selected" : ""}>Present</option><option value="A" ${r.status === "A" ? "selected" : ""}>Absent</option></select></td></tr>`).join("")}</table>`;
  };
  $("#d").onchange = load; load();
  $("#save").onclick = async () => { const records = [...document.querySelectorAll("[data-id]")].map(s => ({id: +s.dataset.id, status: s.value})); const d = await api("/api/attendance", "POST", {date: $("#d").value, records}); toast(d.alerts ? d.alerts + " absence alert(s) being sent to parents" : "Attendance saved"); setTimeout(loadAl, 2500); };
}

async function marks() {
  const [st, rows] = await Promise.all([api("/api/students"), api("/api/marks")]);
  $("#view").innerHTML = `<h2>Marks</h2><div class="panel"><div class="row">
    <select id="ms">${st.map(s => `<option value="${s.id}">${esc(s.roll)} – ${esc(s.name)}</option>`).join("")}</select>
    <input id="sub" placeholder="Subject"><input id="ex" placeholder="Exam (e.g. Unit Test 1)"><input id="sc" type="number" placeholder="Score"><input id="mx" type="number" placeholder="Out of" value="100">
    <button id="addm">Add marks</button></div></div>
    <div class="panel"><table><tr><th>Student</th><th>Subject</th><th>Exam</th><th>Score</th></tr>
    ${rows.map(r => `<tr><td>${esc(r.name)}</td><td>${esc(r.subject)}</td><td>${esc(r.exam)}</td><td>${r.score}/${r.max}</td></tr>`).join("") || "<tr><td colspan=4>No marks recorded yet.</td></tr>"}</table></div>`;
  $("#addm").onclick = async () => { await api("/api/marks", "POST", {student_id: +$("#ms").value, subject: $("#sub").value, exam: $("#ex").value, score: $("#sc").value, max: $("#mx").value}); toast("Marks added"); marks(); };
}

async function parents() {
  $("#view").innerHTML = `<h2>Parent accounts</h2><div class="panel"><p>Create a login for a parent and link it to their child's roll number(s), separated by commas.</p><div class="row">
    <input id="pu" placeholder="Parent username"><input id="pp" type="password" placeholder="Password (6+ characters)"><input id="pr" placeholder="Roll numbers, e.g. 12, 13"><button id="addp">Create parent login</button></div></div>`;
  $("#addp").onclick = async () => { const d = await api("/api/parents", "POST", {username: $("#pu").value, password: $("#pp").value, rolls: $("#pr").value}); toast(d.linked + " student(s) linked"); parents(); };
}

async function parentView(month = "") {
  const d = await api("/api/parent/summary" + (month ? "?month=" + month : ""));
  $("#view").innerHTML = `<h2>बच्चे की स्कूल उपस्थिति</h2><div class="panel"><div class="row"><input type="month" id="pm" value="${d.month}"></div></div>` +
  (d.children.map(k => `<div class="panel"><h3>${esc(k.name)} <small>(कक्षा ${esc(k.cls)})</small></h3>
    <p class="banner ${k.today === "A" ? "bad" : k.today === "P" ? "ok" : ""}">${k.today === "A" ? "आज आपका बच्चा स्कूल नहीं गया है।" : k.today === "P" ? "आज आपका बच्चा स्कूल गया है।" : "आज की उपस्थिति अभी दर्ज नहीं हुई है।"}</p>
    <div class="cards"><div class="stat"><b>${k.present}</b>दिन स्कूल गया</div><div class="stat"><b>${k.absent}</b>दिन स्कूल नहीं गया</div><div class="stat"><b>${k.pct ?? "–"}${k.pct != null ? "%" : ""}</b>उपस्थिति</div></div>
    <div>${k.days.map(x => `<span class="pill ${x.status === "P" ? "p" : "a"}" title="${x.status === "P" ? "गया" : "नहीं गया"}">${x.date.slice(8)} ${x.status === "P" ? "✓" : "✗"}</span> `).join("") || "इस महीने का कोई रिकॉर्ड नहीं है।"}</div></div>`).join("")
   || `<div class="panel">आपके खाते से कोई बच्चा जुड़ा नहीं है। कृपया स्कूल से संपर्क करें।</div>`);
  $("#pm").onchange = e => parentView(e.target.value);
}

api("/api/me").then(d => { if (d.user) { role = d.role; showApp(); } else showLogin(); });
