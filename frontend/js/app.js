/* MediCare Pro front-end (vanilla JS, no build step).
   Talks to the FastAPI backend at APP_CONFIG.API_BASE_URL.
   The server enforces every permission; this file only hides what a role cannot use. */

const API_BASE = ((window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) || "").replace(/\/$/, "");
const $ = (sel) => document.querySelector(sel);
const content = $("#content");
const IDLE_MINUTES = 15;

const session = {
  user: null,
  aiEnabled: true,
  get token() { return sessionStorage.getItem("mcp_token"); },
  set token(v) { v ? sessionStorage.setItem("mcp_token", v) : sessionStorage.removeItem("mcp_token"); },
};
const state = { aiPatient: null };
const can = (perm) => !!(session.user && session.user.permissions.includes(perm));

/* ---------- helpers ---------- */

// Escape anything that came from the database before putting it in innerHTML (prevents XSS).
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function formatError(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const field = (d.loc || []).filter((x) => x !== "body").join(".");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  return "Request failed.";
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  if (session.token) headers.Authorization = "Bearer " + session.token;
  let res;
  try {
    res = await fetch(API_BASE + path, { ...options, headers });
  } catch {
    throw new Error("Cannot reach the server. Check your connection and that the backend address is correct.");
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && session.token && !path.startsWith("/api/auth/login")) {
    endSession("Your session has ended. Please sign in again.");
    throw new Error("Session ended.");
  }
  if (!res.ok) throw new Error(formatError(data.detail));
  return data;
}

let toastTimer;
function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.style.display = "block";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.style.display = "none"), 3600);
}

function page(title, html) {
  $("#title").textContent = title;
  content.innerHTML = html;
  const current = location.hash.slice(1) || "dashboard";
  document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.page === current));
}

const formValues = (form) => Object.fromEntries(new FormData(form));
const nullIfBlank = (obj, keys) => { for (const k of keys) if (obj[k] === "" || obj[k] === undefined) obj[k] = null; return obj; };

function bindForm(selector, { path, method = "POST", success, done, transform }) {
  const form = $(selector);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button");
    btn.disabled = true;
    try {
      let body = formValues(form);
      if (transform) body = transform(body);
      await api(path, { method, body: JSON.stringify(body) });
      toast(success);
      done();
    } catch (err) { toast(err.message); }
    finally { btn.disabled = false; }
  };
}

const options = (items, value, label) =>
  items.map((x) => `<option value="${esc(x[value])}">${esc(x[value])} — ${esc(x[label])}</option>`).join("");
const emptyRow = (cols, text) => `<tr><td colspan="${cols}" class="empty">${text}</td></tr>`;
const restricted = '<span class="restricted">Restricted for your role</span>';

/* ---------- sign-in, setup, password change ---------- */

function authScreen(title, subtitle, formHtml, extra = "") {
  $("#app").hidden = true;
  const box = $("#auth");
  box.hidden = false;
  box.innerHTML = `<div class="auth-card">
    <div class="brand"><div class="logo">M</div><div><b>MediCare Pro</b><small>Health Management</small></div></div>
    <h2>${title}</h2><p class="muted">${subtitle}</p>${formHtml}${extra}</div>`;
}

const PW_HINT = "At least 10 characters, with a letter and a number.";

function showLogin(message) {
  authScreen("Sign in", message || "Use the account issued to you by your administrator.", `
    <form id="lf" class="form">
      <div><label>Username</label><input name="username" autocomplete="username" required autofocus></div>
      <div><label>Password</label><input name="password" type="password" autocomplete="current-password" required></div>
      <div><button class="btn" style="width:100%">Sign in</button></div>
    </form>`, `<p class="notice" style="margin-top:14px">Authorised staff only. Access to patient records is logged.</p>`);
  $("#lf").onsubmit = async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector("button");
    btn.disabled = true;
    try {
      const r = await api("/api/auth/login", { method: "POST", body: JSON.stringify(formValues(e.target)) });
      session.token = r.access_token;
      await boot();
    } catch (err) { toast(err.message); btn.disabled = false; }
  };
}

function showSetup(needKey) {
  authScreen("Welcome — create the administrator", "This one-time step creates the first administrator account. That person then creates accounts for doctors, nurses and receptionists.", `
    <form id="sf" class="form">
      <div><label>Full name</label><input name="full_name" required></div>
      <div><label>Username</label><input name="username" autocomplete="username" required></div>
      <div><label>Password</label><input name="password" type="password" autocomplete="new-password" required><small class="muted">${PW_HINT}</small></div>
      <div><label>Confirm password</label><input name="confirm" type="password" autocomplete="new-password" required></div>
      ${needKey ? '<div><label>Setup key</label><input name="setup_key" type="password" required><small class="muted">Provided by whoever deployed the system.</small></div>' : ""}
      <div><button class="btn" style="width:100%">Create administrator</button></div>
    </form>`);
  $("#sf").onsubmit = async (e) => {
    e.preventDefault();
    const v = formValues(e.target);
    if (v.password !== v.confirm) return toast("Passwords do not match.");
    delete v.confirm;
    const btn = e.target.querySelector("button");
    btn.disabled = true;
    try {
      await api("/api/auth/setup", { method: "POST", body: JSON.stringify(v) });
      toast("Administrator created. Please sign in.");
      showLogin();
    } catch (err) { toast(err.message); btn.disabled = false; }
  };
}

function showChangePassword(forced) {
  const form = `<form id="cf" class="form">
      <div><label>Current password</label><input name="current_password" type="password" autocomplete="current-password" required></div>
      <div><label>New password</label><input name="new_password" type="password" autocomplete="new-password" required><small class="muted">${PW_HINT}</small></div>
      <div><label>Confirm new password</label><input name="confirm" type="password" autocomplete="new-password" required></div>
      <div><button class="btn" style="width:100%">Change password</button></div></form>`;
  const submit = async (e) => {
    e.preventDefault();
    const v = formValues(e.target);
    if (v.new_password !== v.confirm) return toast("Passwords do not match.");
    delete v.confirm;
    const btn = e.target.querySelector("button");
    btn.disabled = true;
    try {
      const r = await api("/api/auth/change-password", { method: "POST", body: JSON.stringify(v) });
      session.token = r.access_token;
      toast("Password changed");
      await boot();
    } catch (err) { toast(err.message); btn.disabled = false; }
  };
  if (forced) {
    authScreen("Set a new password", "Your account uses a temporary password. Choose your own before continuing.", form);
    $("#cf").onsubmit = submit;
  } else {
    page("My Account", `<div class="card" style="max-width:460px"><h3>Change password</h3>${form}</div>`);
    $("#cf").onsubmit = submit;
  }
}

function endSession(message) {
  session.token = null;
  session.user = null;
  clearTimeout(idleTimer);
  showLogin(message);
}

async function signOut() {
  try { await api("/api/auth/logout", { method: "POST" }); } catch { /* already ended */ }
  endSession("You have been signed out.");
}

// Sign out automatically after IDLE_MINUTES without activity (shared hospital computers).
let idleTimer;
function resetIdle() {
  if (!session.user) return;
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => endSession("Signed out after inactivity."), IDLE_MINUTES * 60 * 1000);
}
["click", "keydown", "mousemove", "touchstart"].forEach((ev) => window.addEventListener(ev, resetIdle, { passive: true }));

/* ---------- dashboard ---------- */

async function dashboard() {
  const d = await api("/api/dashboard");
  const cards = [["patients", "Patients"], ["doctors", "Doctors"], ["appointments", "Appointments"], ["medical_records", "Medical Records"], ["prescriptions", "Prescriptions"]];
  page("Dashboard", `
    <div class="grid">${cards.map(([k, label]) => `<div class="card"><div class="muted">${label}</div><div class="metric">${esc(d[k])}</div></div>`).join("")}</div>
    <div class="section card">
      <h3>Welcome, ${esc(session.user.full_name)}</h3>
      <p class="muted">You are signed in as <b>${esc(session.user.role)}</b>. The menu shows only what your role may use.</p>
      <p class="notice"><b>Clinical safety:</b> The AI feature flags patterns and urgent signals for qualified staff. It does not diagnose disease or generate prescriptions.</p>
    </div>`);
}

/* ---------- patients ---------- */

async function patients() {
  const list = await api("/api/patients");
  page("Patients", `
    <div class="toolbar">
      <input id="ps" placeholder="Search by patient ID or name" style="max-width:360px">
      ${can("patients.write") ? '<button class="btn" id="addPatient">+ Register Patient</button>' : "<span></span>"}
    </div>
    <div id="plist"></div>`);
  renderPatients(list);
  if ($("#addPatient")) $("#addPatient").onclick = showPatientForm;
  let timer;
  $("#ps").oninput = (e) => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try { renderPatients(await api("/api/patients?search=" + encodeURIComponent(e.target.value))); }
      catch (err) { toast(err.message); }
    }, 250);
  };
}

function renderPatients(list) {
  $("#plist").innerHTML = `<div class="table-wrap"><table>
    <tr><th>ID</th><th>Name</th><th>Age</th><th>Gender</th><th>Blood</th><th>Genotype</th><th>Phone</th><th></th></tr>
    ${list.map((p) => `<tr><td>${esc(p.patient_id)}</td><td>${esc(p.name)}</td><td>${esc(p.age)}</td><td>${esc(p.gender)}</td>
      <td>${esc(p.blood_group)}</td><td>${esc(p.genotype)}</td><td>${esc(p.phone_number)}</td>
      <td><button class="btn secondary small" data-view="${esc(p.patient_id)}">View</button></td></tr>`).join("") || emptyRow(8, "No patients found.")}
    </table></div>`;
  document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => viewPatient(b.dataset.view)));
}

function showPatientForm() {
  const text = [
    ["patient_id", "Patient ID"], ["name", "Full name"], ["age", "Age", "number"],
    ["phone_number", "Phone (11 digits, starts with 0)"], ["email", "Email", "email"],
    ["weight", "Weight (kg)", "number"], ["height", "Height (cm)", "number"],
    ["address", "Address", "text", false], ["next_of_kin", "Next of kin", "text", false],
  ];
  const select = (name, label, items) => `<div><label>${label}</label><select name="${name}">${items.map((x) => `<option>${x}</option>`).join("")}</select></div>`;
  page("Register Patient", `<div class="card"><form id="pf" class="form">
    ${text.map(([n, l, t = "text", req = true]) => `<div><label>${l}</label><input name="${n}" type="${t}" ${t === "number" ? 'step="any" min="0"' : ""} ${req ? "required" : ""}></div>`).join("")}
    ${select("gender", "Gender", ["Male", "Female"])}
    ${select("blood_group", "Blood group", ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"])}
    ${select("genotype", "Genotype", ["AA", "AS", "SS", "AC", "SC"])}
    <div><label>Allergies</label><input name="allergies"></div>
    <div class="full"><label>Medical history</label><textarea name="medical_history"></textarea></div>
    <div class="full"><button class="btn">Save Patient</button></div>
  </form></div>`);
  bindForm("#pf", { path: "/api/patients", success: "Patient registered", done: patients });
}

async function viewPatient(id) {
  const p = await api("/api/patients/" + encodeURIComponent(id));
  const bmi = p.height > 0 ? (p.weight / (p.height / 100) ** 2).toFixed(1) : "-";
  const info = (label, value) => `<div class="card"><b>${label}</b><div>${value === null ? restricted : esc(value || "—")}</div></div>`;
  const clinical = can("records.read");
  page(p.name, `
    <div class="detail-grid">
      ${info("Patient ID", p.patient_id)}${info("Age / Gender", `${p.age} / ${p.gender}`)}${info("Blood / Genotype", `${p.blood_group} / ${p.genotype}`)}
      ${info("Phone", p.phone_number)}${info("Email", p.email)}${info("Weight / Height / BMI", `${p.weight} kg / ${p.height} cm / ${bmi}`)}
      ${info("Allergies", p.allergies)}${info("Address", p.address)}${info("Next of kin", p.next_of_kin)}
    </div>
    <div class="section card"><h3>Medical history</h3><p>${p.medical_history === null ? restricted : esc(p.medical_history || "None recorded")}</p></div>
    ${clinical ? `<div class="section card"><h3>Medical Records</h3><div class="table-wrap"><table>
      <tr><th>Date</th><th>Symptoms</th><th>Vitals</th><th>Diagnosis</th><th>Treatment</th></tr>
      ${p.medical_records.map((r) => `<tr><td>${esc(r.date)}</td><td>${esc(r.symptoms)}</td>
        <td>${esc(r.temperature ?? "-")}°C · ${esc(r.blood_pressure || "-")} · ${esc(r.pulse_rate ?? "-")} bpm · ${esc(r.oxygen_saturation ?? "-")}% SpO₂</td>
        <td>${esc(r.diagnosis || "-")}</td><td>${esc(r.treatment || "-")}</td></tr>`).join("") || emptyRow(5, "No records.")}
    </table></div></div>` : ""}
    <div class="actions">
      ${can("ai.use") && session.aiEnabled ? '<button class="btn" id="runAi">🧠 Run AI Clinical Support</button>' : ""}
      ${can("records.write") ? '<button class="btn secondary" id="addRec">+ Add Medical Record</button>' : ""}
      ${can("patients.delete") ? '<button class="btn danger" id="delPatient">Delete Patient</button>' : ""}
    </div>`);
  if ($("#runAi")) $("#runAi").onclick = () => openAi(p.patient_id);
  if ($("#addRec")) $("#addRec").onclick = () => showRecordForm(p.patient_id);
  if ($("#delPatient")) $("#delPatient").onclick = async () => {
    if (!confirm(`Delete ${p.name} and ALL of their records, appointments, prescriptions and assessments? This cannot be undone.`)) return;
    try { await api("/api/patients/" + encodeURIComponent(p.patient_id), { method: "DELETE" }); toast("Patient deleted"); patients(); }
    catch (err) { toast(err.message); }
  };
}

/* ---------- doctors ---------- */

async function doctors() {
  const d = await api("/api/doctors");
  page("Doctors", `
    <div class="toolbar"><span></span>${can("doctors.write") ? '<button class="btn" id="addDoctor">+ Register Doctor</button>' : ""}</div>
    <div class="table-wrap"><table>
      <tr><th>ID</th><th>Name</th><th>Specialty</th><th>Phone</th><th>Email</th></tr>
      ${d.map((x) => `<tr><td>${esc(x.doctor_id)}</td><td>${esc(x.name)}</td><td>${esc(x.specialty)}</td><td>${esc(x.phone_number)}</td><td>${esc(x.email)}</td></tr>`).join("") || emptyRow(5, "No doctors.")}
    </table></div>`);
  if ($("#addDoctor")) $("#addDoctor").onclick = showDoctorForm;
}

function showDoctorForm() {
  const f = [["doctor_id", "Doctor ID"], ["name", "Full name"], ["specialty", "Specialty"], ["phone_number", "Phone (11 digits, starts with 0)"], ["email", "Email", "email"]];
  page("Register Doctor", `<div class="card"><form id="df" class="form">
    ${f.map(([n, l, t = "text"]) => `<div><label>${l}</label><input name="${n}" type="${t}" required></div>`).join("")}
    <div class="full"><button class="btn">Save Doctor</button></div></form></div>`);
  bindForm("#df", { path: "/api/doctors", success: "Doctor registered", done: doctors });
}

/* ---------- appointments ---------- */

const STATUSES = ["Scheduled", "Confirmed", "Completed", "Cancelled"];

async function appointments() {
  const d = await api("/api/appointments");
  const editable = can("appointments.write");
  page("Appointments", `
    <div class="toolbar"><span></span>${editable ? '<button class="btn" id="addAppt">+ Book Appointment</button>' : ""}</div>
    <div class="table-wrap"><table>
      <tr><th>ID</th><th>Patient</th><th>Doctor</th><th>Date</th><th>Time</th><th>Reason</th><th>Status</th></tr>
      ${d.map((x) => `<tr><td>${esc(x.appointment_id)}</td><td>${esc(x.patient_name)}</td><td>${esc(x.doctor_name)}</td>
        <td>${esc(x.date)}</td><td>${esc(x.time)}</td><td>${esc(x.reason)}</td>
        <td>${editable ? `<select data-appt="${esc(x.appointment_id)}">${STATUSES.map((s) => `<option ${s === x.status ? "selected" : ""}>${s}</option>`).join("")}</select>` : esc(x.status)}</td></tr>`).join("") || emptyRow(7, "No appointments.")}
    </table></div>`);
  if ($("#addAppt")) $("#addAppt").onclick = showAppointmentForm;
  document.querySelectorAll("[data-appt]").forEach((sel) => {
    sel.onchange = async () => {
      try { await api(`/api/appointments/${encodeURIComponent(sel.dataset.appt)}/status`, { method: "PATCH", body: JSON.stringify({ status: sel.value }) }); toast("Status updated"); }
      catch (err) { toast(err.message); appointments(); }
    };
  });
}

async function showAppointmentForm() {
  const [p, d] = await Promise.all([api("/api/patients"), api("/api/doctors")]);
  if (!p.length || !d.length) {
    page("Book Appointment", `<div class="card empty">You need at least one registered patient and one registered doctor before booking an appointment.</div>`);
    return;
  }
  page("Book Appointment", `<div class="card"><form id="af" class="form">
    <div><label>Appointment ID</label><input name="appointment_id" required></div>
    <div><label>Date</label><input type="date" name="date" required></div>
    <div><label>Time</label><input type="time" name="time" required></div>
    <div><label>Patient</label><select name="patient_id">${options(p, "patient_id", "name")}</select></div>
    <div><label>Doctor</label><select name="doctor_id">${options(d, "doctor_id", "name")}</select></div>
    <div class="full"><label>Reason</label><textarea name="reason" required></textarea></div>
    <div class="full"><button class="btn">Book</button></div></form></div>`);
  bindForm("#af", { path: "/api/appointments", success: "Appointment booked", done: appointments });
}

/* ---------- medical records ---------- */

async function records() {
  const p = await api("/api/patients");
  page("Medical Records", `
    <div class="toolbar"><span></span>${can("records.write") ? '<button class="btn" id="addRecord">+ Add Medical Record</button>' : ""}</div>
    <p class="muted">Select a patient to view their recorded vitals and clinical notes.</p>
    <div class="table-wrap"><table><tr><th>ID</th><th>Name</th><th>Action</th></tr>
      ${p.map((x) => `<tr><td>${esc(x.patient_id)}</td><td>${esc(x.name)}</td><td><button class="btn secondary small" data-view="${esc(x.patient_id)}">View Records</button></td></tr>`).join("") || emptyRow(3, "No patients.")}
    </table></div>`);
  if ($("#addRecord")) $("#addRecord").onclick = () => showRecordForm();
  document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => viewPatient(b.dataset.view)));
}

async function showRecordForm(patientId) {
  const p = await api("/api/patients");
  if (!p.length) { page("Add Medical Record", `<div class="card empty">Register a patient first.</div>`); return; }
  const vitals = [["temperature", "Temperature °C"], ["blood_pressure", "Blood pressure e.g. 120/80"], ["pulse_rate", "Pulse rate bpm"], ["respiratory_rate", "Respiratory rate /min"], ["oxygen_saturation", "SpO₂ %"]];
  page("Add Medical Record", `<div class="card"><form id="rf" class="form">
    <div><label>Patient</label><select name="patient_id">${options(p, "patient_id", "name")}</select></div>
    <div><label>Date</label><input type="date" name="date" required></div>
    ${vitals.map(([n, l]) => `<div><label>${l}</label><input name="${n}"></div>`).join("")}
    <div class="full"><label>Symptoms</label><textarea name="symptoms"></textarea></div>
    <div class="full"><label>Clinician diagnosis (optional)</label><input name="diagnosis"></div>
    <div class="full"><label>Treatment/notes (optional)</label><textarea name="treatment"></textarea></div>
    <div class="full"><button class="btn">Save Record</button></div></form></div>`);
  if (patientId) $("#rf").elements.patient_id.value = patientId;
  bindForm("#rf", {
    path: "/api/medical-records", success: "Record saved", done: records,
    transform: (o) => nullIfBlank(o, ["temperature", "pulse_rate", "respiratory_rate", "oxygen_saturation"]),
  });
}

/* ---------- prescriptions ---------- */

async function prescriptions() {
  const d = await api("/api/prescriptions");
  page("Prescriptions", `
    <div class="toolbar"><span></span>${can("prescriptions.write") ? '<button class="btn" id="addRx">+ Add Prescription</button>' : '<span class="muted">View only — prescriptions are written by doctors.</span>'}</div>
    <div class="table-wrap"><table>
      <tr><th>ID</th><th>Patient</th><th>Doctor</th><th>Medication</th><th>Dosage</th><th>Frequency</th><th>Duration</th><th>Date</th></tr>
      ${d.map((x) => `<tr><td>${esc(x.prescription_id)}</td><td>${esc(x.patient_name)}</td><td>${esc(x.doctor_name)}</td><td>${esc(x.medication)}</td>
        <td>${esc(x.dosage)}</td><td>${esc(x.frequency)}</td><td>${esc(x.duration)}</td><td>${esc(x.date)}</td></tr>`).join("") || emptyRow(8, "No prescriptions.")}
    </table></div>`);
  if ($("#addRx")) $("#addRx").onclick = showPrescriptionForm;
}

async function showPrescriptionForm() {
  const [p, d] = await Promise.all([api("/api/patients"), api("/api/doctors")]);
  if (!p.length || !d.length) { page("Add Prescription", `<div class="card empty">You need at least one registered patient and one registered doctor first.</div>`); return; }
  const f = [["prescription_id", "Prescription ID"], ["medication", "Medication"], ["dosage", "Dosage"], ["frequency", "Frequency"], ["duration", "Duration"], ["date", "Date", "date"]];
  page("Add Prescription", `<div class="card">
    <p class="notice"><b>Clinical control:</b> Prescriptions are entered by an authorised doctor. The AI module does not generate prescriptions.</p>
    <form id="rx" class="form">
      ${f.map(([n, l, t = "text"]) => `<div><label>${l}</label><input name="${n}" type="${t}" required></div>`).join("")}
      <div><label>Patient</label><select name="patient_id">${options(p, "patient_id", "name")}</select></div>
      <div><label>Prescribing doctor</label><select name="doctor_id">${options(d, "doctor_id", "name")}</select></div>
      <div class="full"><button class="btn">Save Prescription</button></div></form></div>`);
  bindForm("#rx", { path: "/api/prescriptions", success: "Prescription saved", done: prescriptions });
}

/* ---------- AI clinical support ---------- */

const bullets = (items) => `<ul class="list">${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;

async function ai() {
  const ps = await api("/api/patients");
  page("AI Clinical Support", `<div class="ai-box">
    <div class="notice"><b>Safety boundary:</b> This module is an explainable screening aid for qualified staff. It does not diagnose conditions or prescribe medication, and its thresholds have not been clinically validated. It flags abnormal patterns and urgent symptoms for clinician review.</div>
    <form id="aif" class="form">
      <div><label>Patient (optional)</label><select name="patient_id" id="aip"><option value="">Manual assessment</option>${options(ps, "patient_id", "name")}</select></div>
      <div><label>Age</label><input name="age" type="number" min="0" max="120"></div>
      <div><label>Temperature °C</label><input name="temperature" type="number" step="any"></div>
      <div><label>Blood pressure</label><input name="blood_pressure" placeholder="120/80"></div>
      <div><label>Pulse rate bpm</label><input name="pulse_rate" type="number"></div>
      <div><label>Respiratory rate</label><input name="respiratory_rate" type="number"></div>
      <div><label>SpO₂ %</label><input name="oxygen_saturation" type="number" step="any"></div>
      <div class="full"><label>Symptoms</label><textarea name="symptoms" placeholder="Describe reported symptoms and duration"></textarea></div>
      <div><label>Allergies</label><input name="allergies"></div>
      <div><label>Medical history</label><input name="medical_history"></div>
      <div class="full"><button class="btn">Run Clinical Support Assessment</button></div>
    </form><div id="aiout"></div></div>`);
  const form = $("#aif");

  $("#aip").onchange = async (e) => {
    if (!e.target.value) return;
    try {
      const p = await api("/api/patients/" + encodeURIComponent(e.target.value));
      for (const k of ["age", "allergies", "medical_history"]) if (p[k] != null) form.elements[k].value = p[k];
      const r = p.medical_records[0];
      if (r) {
        for (const k of ["temperature", "blood_pressure", "pulse_rate", "respiratory_rate", "oxygen_saturation"]) if (r[k] != null) form.elements[k].value = r[k];
        form.elements.symptoms.value = r.symptoms || "";
      }
    } catch (err) { toast(err.message); }
  };

  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button");
    btn.disabled = true;
    try {
      const o = formValues(form);
      for (const k of ["age", "temperature", "pulse_rate", "respiratory_rate", "oxygen_saturation"]) o[k] = o[k] === "" ? null : Number(o[k]);
      const r = await api("/api/ai/clinical-assessment", { method: "POST", body: JSON.stringify(o) });
      $("#aiout").innerHTML = `
        <div class="section risk ${esc(r.risk_level)}"><b>Risk level: ${esc(r.risk_level.toUpperCase())}</b></div>
        <h3>Findings</h3>${r.findings.length ? bullets(r.findings) : '<p class="muted">No predefined abnormality detected.</p>'}
        <h3>Risk flags</h3>${r.risk_flags.length ? bullets(r.risk_flags) : '<p class="muted">No urgent flag detected by this rule set.</p>'}
        <h3>Clinical considerations</h3>${bullets(r.clinical_considerations)}
        <h3>Next steps</h3>${bullets(r.next_steps)}
        <p class="notice"><b>Medication guidance:</b> ${esc(r.medication_guidance)}</p>
        <p class="muted">${esc(r.disclaimer)}</p>`;
    } catch (err) { toast(err.message); }
    finally { btn.disabled = false; }
  };

  if (state.aiPatient) {
    $("#aip").value = state.aiPatient;
    state.aiPatient = null;
    $("#aip").dispatchEvent(new Event("change"));
  }
}

function openAi(patientId) {
  state.aiPatient = patientId;
  if (location.hash === "#ai") render(); else location.hash = "ai";
}

/* ---------- administration: users, audit trail, settings ---------- */

const ROLES = ["doctor", "nurse", "receptionist", "admin"];

async function users() {
  const list = await api("/api/users");
  const me = session.user.user_id;
  page("Staff Accounts", `
    <div class="toolbar"><span class="muted">Create accounts for your staff. New users must change the temporary password at first sign-in.</span><button class="btn" id="addUser">+ Add Staff Account</button></div>
    <div class="table-wrap"><table>
      <tr><th>Username</th><th>Name</th><th>Role</th><th>Status</th><th>Last sign-in</th><th></th></tr>
      ${list.map((u) => `<tr><td>${esc(u.username)}</td><td>${esc(u.full_name)}</td>
        <td>${u.user_id === me ? esc(u.role) : `<select data-role="${u.user_id}">${ROLES.map((r) => `<option ${r === u.role ? "selected" : ""}>${r}</option>`).join("")}</select>`}</td>
        <td>${u.is_active ? '<span class="pill-ok">Active</span>' : '<span class="pill-fail">Disabled</span>'}${u.must_change_password ? " · temp password" : ""}</td>
        <td class="nowrap">${esc((u.last_login || "never").slice(0, 16).replace("T", " "))}</td>
        <td class="nowrap">${u.user_id === me ? "<i>you</i>" : `<button class="btn secondary small" data-toggle="${u.user_id}" data-active="${u.is_active}">${u.is_active ? "Disable" : "Enable"}</button>
          <button class="btn secondary small" data-reset="${u.user_id}" data-name="${esc(u.username)}">Reset password</button>`}</td></tr>`).join("")}
    </table></div>`);
  $("#addUser").onclick = showUserForm;
  document.querySelectorAll("[data-toggle]").forEach((b) => (b.onclick = async () => {
    try { await api(`/api/users/${b.dataset.toggle}`, { method: "PATCH", body: JSON.stringify({ is_active: b.dataset.active !== "1" }) }); toast("Account updated"); users(); }
    catch (err) { toast(err.message); }
  }));
  document.querySelectorAll("[data-role]").forEach((s) => (s.onchange = async () => {
    try { await api(`/api/users/${s.dataset.role}`, { method: "PATCH", body: JSON.stringify({ role: s.value }) }); toast("Role updated"); }
    catch (err) { toast(err.message); users(); }
  }));
  document.querySelectorAll("[data-reset]").forEach((b) => (b.onclick = async () => {
    const pw = prompt(`Enter a temporary password for ${b.dataset.name}.\n${PW_HINT}\nThey must change it at next sign-in.`);
    if (!pw) return;
    try { await api(`/api/users/${b.dataset.reset}/reset-password`, { method: "POST", body: JSON.stringify({ new_password: pw }) }); toast("Temporary password set"); users(); }
    catch (err) { toast(err.message); }
  }));
}

function showUserForm() {
  page("Add Staff Account", `<div class="card"><form id="uf" class="form">
    <div><label>Full name</label><input name="full_name" required></div>
    <div><label>Username</label><input name="username" required></div>
    <div><label>Role</label><select name="role">${ROLES.map((r) => `<option>${r}</option>`).join("")}</select></div>
    <div><label>Temporary password</label><input name="password" required><small class="muted">${PW_HINT} Share it with the person securely.</small></div>
    <div class="full"><p class="notice"><b>Roles:</b> doctor — clinical care and prescribing · nurse — clinical records, no prescribing · receptionist — registration and appointments, no clinical data · admin — accounts, settings and audit log, no clinical data.</p></div>
    <div class="full"><button class="btn">Create account</button></div></form></div>`);
  bindForm("#uf", { path: "/api/users", success: "Account created", done: users });
}

async function audit() {
  const q = new URLSearchParams(auditFilter);
  const rows = await api("/api/audit?limit=300&" + q.toString());
  page("Audit Log", `
    <p class="muted">A permanent record of who signed in and who viewed or changed patient information. Entries cannot be edited or deleted here.</p>
    <form class="filters" id="af2">
      <input name="username" placeholder="Username" value="${esc(auditFilter.username || "")}">
      <input name="action" placeholder="Action starts with… e.g. patient." value="${esc(auditFilter.action || "")}">
      <button class="btn secondary">Filter</button>
    </form>
    <div class="table-wrap"><table>
      <tr><th>Time (UTC)</th><th>User</th><th>Role</th><th>Action</th><th>Item</th><th>Detail</th><th>IP</th><th>Result</th></tr>
      ${rows.map((r) => `<tr><td class="nowrap">${esc(r.created_at)}</td><td>${esc(r.username || "—")}</td><td>${esc(r.role || "")}</td><td>${esc(r.action)}</td>
        <td>${esc([r.resource_type, r.resource_id].filter(Boolean).join(" "))}</td><td>${esc(r.detail || "")}</td><td>${esc(r.ip || "")}</td>
        <td>${r.success ? '<span class="pill-ok">OK</span>' : '<span class="pill-fail">DENIED/FAILED</span>'}</td></tr>`).join("") || emptyRow(8, "No entries.")}
    </table></div>`);
  $("#af2").onsubmit = (e) => { e.preventDefault(); auditFilter = formValues(e.target); audit().catch((err) => toast(err.message)); };
}
let auditFilter = {};

async function settings() {
  const s = await api("/api/settings");
  page("Settings", `<div class="card" style="max-width:640px"><h3>AI clinical-support module</h3>
    <p class="muted">When off, the AI menu and endpoints are disabled for everyone. Recommended until your clinicians have reviewed and approved the screening rules.</p>
    <label style="display:flex;gap:10px;align-items:center;margin:14px 0"><input type="checkbox" id="aiToggle" ${s.ai_enabled ? "checked" : ""} style="width:auto"> Enable AI clinical support</label>
    <button class="btn" id="saveSettings">Save settings</button></div>`);
  $("#saveSettings").onclick = async () => {
    try {
      const r = await api("/api/settings", { method: "PUT", body: JSON.stringify({ ai_enabled: $("#aiToggle").checked }) });
      session.aiEnabled = r.ai_enabled; buildNav(); toast("Settings saved");
    } catch (err) { toast(err.message); }
  };
}

/* ---------- router and navigation ---------- */

const NAV = [
  { id: "dashboard", label: "Dashboard", show: () => true, view: dashboard },
  { id: "patients", label: "Patients", show: () => can("patients.read"), view: patients },
  { id: "doctors", label: "Doctors", show: () => can("doctors.read"), view: doctors },
  { id: "appointments", label: "Appointments", show: () => can("appointments.read"), view: appointments },
  { id: "records", label: "Medical Records", show: () => can("records.read"), view: records },
  { id: "prescriptions", label: "Prescriptions", show: () => can("prescriptions.read"), view: prescriptions },
  { id: "ai", label: "🧠 AI Clinical Support", show: () => can("ai.use") && session.aiEnabled, view: ai },
  { id: "users", label: "Staff Accounts", show: () => can("users.manage"), view: users },
  { id: "audit", label: "Audit Log", show: () => can("audit.read"), view: audit },
  { id: "settings", label: "Settings", show: () => can("settings.manage"), view: settings },
  { id: "account", label: "My Account", show: () => true, view: () => showChangePassword(false) },
];

function buildNav() {
  $("#nav").innerHTML = NAV.filter((n) => n.show()).map((n) => `<button data-page="${n.id}">${n.label}</button>`).join("");
  document.querySelectorAll("#nav button").forEach((b) => {
    b.onclick = () => (location.hash === "#" + b.dataset.page ? render() : (location.hash = b.dataset.page));
  });
}

async function render() {
  if (!session.user) return;
  const name = location.hash.slice(1) || "dashboard";
  const entry = NAV.find((n) => n.id === name && n.show()) || NAV[0];
  try {
    await entry.view();
  } catch (err) {
    if (session.user) page("Something went wrong", `<div class="card error-card">${esc(err.message)}</div>`);
  }
}

window.addEventListener("hashchange", render);
$("#logout").onclick = signOut;

/* ---------- start-up ---------- */

async function boot() {
  let me = null;
  if (session.token) {
    try { me = await api("/api/auth/me"); } catch { session.token = null; }
  }
  if (!me) {
    try {
      const st = await api("/api/auth/status");
      return st.setup_required ? showSetup(st.setup_key_required) : showLogin();
    } catch (err) {
      return authScreen("Cannot reach the server", esc(err.message), '<button class="btn" onclick="location.reload()">Try again</button>');
    }
  }
  session.user = me;
  session.aiEnabled = me.ai_enabled;
  if (me.must_change_password) return showChangePassword(true);
  $("#auth").hidden = true;
  $("#app").hidden = false;
  $("#uname").textContent = me.full_name;
  $("#urole").textContent = me.role;
  buildNav();
  resetIdle();
  render();
}

boot();
