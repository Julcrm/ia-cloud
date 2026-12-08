"""Page unique de l'IHM (dans le module pour être embarquée dans l'image sans package-data).

Ni police ni script externes : la CSP n'autorise que le <script> et le <style> de cette page.
"""

PAGE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Livraison express</title>
<style>
/* VOICE work, a dispatcher's console
   IDEA the parcel label of the order being handled, stamped EXPRESS yes or no
   PICTURE the label: order id, verdict stamp, probability gauge with the 50 % threshold
   COLOUR white label on stone ground, black ink, green for yes, brick for no
   TYPE system sans for text, system mono for ids and figures
   LAYOUT feed of incoming orders on the left, label on the right; phone: label first */
:root{color-scheme:light dark;--bg:light-dark(#e9e6e1,#141311);--panel:light-dark(#fff,#1e1c1a);--ink:light-dark(#141414,#efece8);--muted:light-dark(#5f5a54,#a39d95);--line:light-dark(#d4cfc8,#34312d);--yes:light-dark(#0f7a4a,#3fcf8e);--no:light-dark(#b4361c,#ff7a59);--sel:light-dark(#f4f1ec,#28251f);--accent:light-dark(#141414,#efece8)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;display:flex;flex-direction:column;overflow-x:clip}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 20px;padding:18px max(16px,3vw) 14px}
h1{margin:0;font-size:clamp(24px,3vw,32px);line-height:1.05;letter-spacing:-.02em}
#status{color:var(--muted);font-size:14px;display:flex;align-items:center;gap:8px}
#status i{width:8px;height:8px;border-radius:50%;background:var(--yes);display:inline-block}
#status.down i{background:var(--no)}
#tally{font-size:14px;color:var(--muted)}
#demo{margin-left:auto;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
#demo[hidden]{display:none}
#demo-text{font-size:14px;color:var(--muted)}
#demo-start{font:inherit;font-weight:600;min-height:44px;padding:0 18px;border-radius:8px;border:1px solid var(--ink);background:var(--ink);color:var(--panel);cursor:pointer}
#demo-start:disabled{opacity:.4;cursor:default}
#demo-start:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
#tally b{color:var(--ink)}
main{flex:1;display:grid;grid-template-columns:minmax(0,340px) minmax(0,1fr);gap:16px;padding:0 max(16px,3vw) 16px;min-height:0}
section{background:var(--panel);border:1px solid var(--line);border-radius:10px;display:flex;flex-direction:column;min-height:0}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 16px;border-bottom:1px solid var(--line);font-size:14px;color:var(--muted)}
.head h2{margin:0;font-size:16px;color:var(--ink)}
label.follow{display:flex;align-items:center;gap:6px;cursor:pointer}
label.follow input{width:18px;height:18px;accent-color:var(--ink)}
ul{list-style:none;margin:0;padding:0;overflow-y:auto;flex:1}
li button{all:unset;box-sizing:border-box;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;width:100%;padding:10px 16px;border-bottom:1px solid var(--line);cursor:pointer}
li button:hover,li button:focus-visible{background:var(--sel)}
li button:focus-visible{outline:2px solid var(--ink);outline-offset:-2px}
li.current button{background:var(--sel);box-shadow:inset 4px 0 var(--ink)}
li.new button{animation:arrive 1.6s ease-out}
@keyframes arrive{from{background:color-mix(in srgb,var(--yes) 18%,transparent)}}
li .id{font-weight:600}
li small{color:var(--muted);font-size:13px;grid-column:1}
.tag{grid-row:1/3;grid-column:2;align-self:center;font-size:13px;font-weight:700;padding:2px 8px;border-radius:4px;border:1px solid currentColor;white-space:nowrap}
.tag.oui{color:var(--yes)}.tag.non{color:var(--no)}.tag.wait{color:var(--muted);border-color:transparent;font-weight:500}
.label{flex:1;overflow-y:auto;padding:clamp(16px,3vw,32px)}
.top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:16px 24px;padding-bottom:20px;border-bottom:2px solid var(--ink)}
.top .id{font-size:clamp(28px,4vw,44px);font-weight:700;line-height:1.05;letter-spacing:-.02em}
.top .when{color:var(--muted);font-size:15px;margin-top:6px}
.stamp{border:4px solid currentColor;border-radius:8px;padding:8px 18px;text-align:center;transform:rotate(-3deg);line-height:1}
.stamp small{display:block;font-size:13px;font-weight:700;letter-spacing:.08em}
.stamp b{display:block;font-size:clamp(40px,6vw,64px);font-weight:800;letter-spacing:-.02em}
.stamp.oui{color:var(--yes)}.stamp.non{color:var(--no)}.stamp.wait{color:var(--muted);border-style:dashed;transform:none}
.gauge{margin:24px 0 8px}
.gauge .row{display:flex;justify-content:space-between;align-items:baseline;gap:12px;font-size:15px}
.gauge .row b{font-size:28px;letter-spacing:-.02em}
.track{position:relative;height:14px;border-radius:7px;background:var(--sel);border:1px solid var(--line);margin-top:8px;overflow:hidden}
.fill{height:100%;background:var(--muted);transition:width .4s ease}
.fill.oui{background:var(--yes)}.fill.non{background:var(--no)}
.threshold{position:absolute;top:-3px;bottom:-3px;left:50%;width:2px;background:var(--ink)}
.scale{display:flex;justify-content:space-between;font-size:13px;color:var(--muted);margin-top:4px}
.groups{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px 24px;margin-top:24px}
.groups h3{margin:0 0 8px;font-size:15px;padding-bottom:6px;border-bottom:1px solid var(--line)}
dl{margin:0;display:grid;grid-template-columns:auto minmax(0,1fr);gap:6px 12px;font-size:15px}
dt{color:var(--muted)}dd{margin:0;font-weight:600;text-align:right;white-space:nowrap}
.model{margin-top:24px;font-size:13px;color:var(--muted)}
.msg{color:var(--muted);padding:24px 0}
.msg.err{color:var(--no)}
footer.nav{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 16px;border-top:1px solid var(--line)}
.nav .pos{color:var(--muted);font-size:14px}
.nav div{display:flex;gap:8px}
.nav button{font:inherit;font-weight:600;min-height:44px;padding:0 18px;border-radius:8px;border:1px solid var(--ink);background:var(--panel);color:var(--ink);cursor:pointer}
.nav button.primary{background:var(--ink);color:var(--panel)}
.nav button:disabled{opacity:.4;cursor:default}
.nav button:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.note{padding:0 max(16px,3vw) 14px;font-size:13px;color:var(--muted)}
@media(max-width:900px){.groups{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:720px){html,body{height:auto}main{grid-template-columns:minmax(0,1fr)}#feed{order:2}#feed ul{max-height:45vh}.groups{grid-template-columns:minmax(0,1fr)}#tally{width:100%}#demo{margin-left:0;width:100%}.hint{display:none}}
@media(prefers-reduced-motion:reduce){li.new button{animation:none}.fill{transition:none}}
</style>
</head>
<body>
<header>
  <h1>Livraison express</h1>
  <span id="status"><i></i><span id="status-text">Connexion…</span></span>
  <span id="tally"></span>
  <div id="demo" hidden><span id="demo-text" aria-live="polite"></span><button id="demo-start" type="button" disabled>Lancer une démo</button></div>
</header>
<main>
  <section id="feed" aria-labelledby="feed-title">
    <div class="head"><h2 id="feed-title">Commandes reçues</h2>
      <label class="follow"><input type="checkbox" id="follow" checked> Suivre le flux</label></div>
    <ul id="orders"></ul>
  </section>
  <section aria-labelledby="label-title">
    <div class="head"><h2 id="label-title">Commande à traiter</h2><span class="hint">← → pour naviguer</span></div>
    <div class="label" id="label" aria-live="polite"><p class="msg">En attente des commandes de l'ERP…</p></div>
    <footer class="nav"><span class="pos" id="pos"></span>
      <div><button id="prev" type="button">Précédente</button><button id="next" type="button" class="primary">Suivante</button></div></footer>
  </section>
</main>
<p class="note">Démo publique : les commandes viennent d'un ERP simulé, la décision est celle du modèle en service, appelé par l'API.</p>
<script>
{
const MAX_ORDERS = 200;
const DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
const NAMES = {normal: "normale", pluie: "pluie", neige: "neige", orage: "orage", centre: "centre",
  proche_banlieue: "proche banlieue", banlieue: "banlieue", rurale: "rurale", standard: "standard", premium: "premium"};
const fmt = (v, unit = "", digits = 1) => v == null ? "—" : Number(v).toLocaleString("fr-FR", {maximumFractionDigits: digits}) + unit;
const GROUPS = [
  ["Trajet", [["Zone", o => NAMES[o.delivery_zone] ?? "—"], ["Distance", o => fmt(o.distance_km, " km")], ["Météo", o => NAMES[o.weather] ?? "—"]]],
  ["Colis", [["Poids", o => fmt(o.weight_kg, " kg")], ["Valeur", o => fmt(o.order_value_eur, " €", 2)], ["Stock", o => o.stock_available ? "disponible" : "rupture"], ["Préparation", o => fmt(o.preparation_time_min, " min", 0)]]],
  ["Contexte", [["Client", o => NAMES[o.customer_type] ?? "—"], ["Capacité transporteur", o => fmt(o.carrier_capacity * 100, " %", 0)], ["Jour", o => DAYS[o.day_of_week] ?? "—"]]],
];
const orders = [];
const predictions = {};   // order_id -> prédiction de l'API, ou {error}
const pending = {};       // order_id -> appel en cours : une seule prédiction par commande
let firstPoll = true;
let current = -1;
const $ = id => document.getElementById(id);
const el = (tag, attrs = {}, ...children) => { const n = Object.assign(document.createElement(tag), attrs); n.append(...children); return n; };

function tagFor(id) {
  const p = predictions[id];
  if (!p) return el("span", {className: "tag wait"}, "à traiter");
  if (p.error) return el("span", {className: "tag wait"}, "incomplète");
  return el("span", {className: "tag " + p.decision}, p.decision.toUpperCase());
}

function renderList(fresh = new Set()) {
  $("orders").replaceChildren(...orders.map((o, i) => el("li", {className: [i === current && "current", fresh.has(o.order_id) && "new"].filter(Boolean).join(" ")},
    el("button", {type: "button", onclick: () => select(i, true), ariaCurrent: i === current ? "true" : "false"},
      el("span", {className: "id mono"}, o.order_id), tagFor(o.order_id),
      el("small", {}, `${NAMES[o.delivery_zone] ?? "—"} · ${fmt(o.distance_km, " km")} · ${o.hour} h`)))).reverse());
  const done = Object.values(predictions).filter(p => !p.error);
  const yes = done.filter(p => p.decision === "oui").length;
  $("tally").replaceChildren(...(done.length ? [el("b", {}, String(done.length)), done.length > 1 ? " traitées · " : " traitée · ", el("b", {}, String(yes)), yes > 1 ? " éligibles en express" : " éligible en express"] : []));
}

function renderLabel(order) {
  const p = predictions[order.order_id];
  const verdict = !p ? el("div", {className: "stamp wait"}, el("small", {}, "EXPRESS"), el("b", {}, "…"))
    : p.error ? el("div", {className: "stamp wait"}, el("small", {}, "EXPRESS"), el("b", {}, "?"))
    : el("div", {className: "stamp " + p.decision}, el("small", {}, "EXPRESS"), el("b", {}, p.decision.toUpperCase()));
  const pct = p && !p.error ? Math.round(p.probability * 100) : null;
  const gauge = p?.error ? el("p", {className: "msg err"}, "Prédiction impossible : " + p.error)
    : el("div", {className: "gauge"},
      el("div", {className: "row"}, el("span", {}, "Probabilité d'éligibilité"), el("b", {}, pct == null ? "…" : pct + "\u202f%")),
      el("div", {className: "track"}, el("div", {className: "fill " + (p?.decision ?? ""), style: `width:${pct ?? 0}%`}), el("div", {className: "threshold", title: "Seuil de décision : 50 %"})),
      el("div", {className: "scale"}, el("span", {}, "0 %"), el("span", {}, "seuil 50 %"), el("span", {}, "100 %")));
  const date = order.order_date ? new Date(order.order_date + "T00:00").toLocaleDateString("fr-FR", {weekday: "long", day: "numeric", month: "long", year: "numeric"}) : "date inconnue";
  $("label").replaceChildren(
    el("div", {className: "top"}, el("div", {}, el("div", {className: "id mono"}, order.order_id), el("div", {className: "when"}, `${date}, ${order.hour} h`)), verdict),
    gauge,
    el("div", {className: "groups"}, ...GROUPS.map(([title, rows]) => el("div", {}, el("h3", {}, title),
      el("dl", {}, ...rows.flatMap(([k, f]) => [el("dt", {}, k), el("dd", {}, f(order))]))))),
    el("p", {className: "model"}, p && !p.error ? `Modèle ${p.model_version}, prédiction en ${fmt(p.latency_ms, " ms", 1)}` : ""));
}

function updateNav() {
  $("prev").disabled = current <= 0;
  $("next").disabled = current < 0 || current >= orders.length - 1;
  $("pos").textContent = current >= 0 ? `${current + 1} sur ${orders.length}` : "";
}

function predict(order) {
  return pending[order.order_id] ??= (async () => {
    try {
      const r = await fetch(`api/orders/${encodeURIComponent(order.order_id)}/prediction`);
      const body = await r.json().catch(() => ({}));
      predictions[order.order_id] = r.ok ? body : {error: body.detail || "erreur " + r.status};
    } catch (e) {
      predictions[order.order_id] = {error: "API injoignable"};
    }
  })();
}

// Chaque commande reçue est prédite à son arrivée, pas seulement celle affichée.
async function predictAll(fresh) {
  for (const order of fresh) {
    await predict(order);
    renderList();
    if (orders[current] === order) renderLabel(order);
  }
}

async function select(index, manual = false) {
  if (index < 0 || index >= orders.length) return;
  if (manual) $("follow").checked = index === orders.length - 1;
  current = index;
  const order = orders[index];
  renderList(); renderLabel(order); updateNav();
  await predict(order);
  if (orders[current] === order) renderLabel(order);
  renderList();
}

async function poll() {
  try {
    const r = await fetch("api/orders");
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "erreur " + r.status);
    const known = new Set(orders.map(o => o.order_id));
    const fresh = (await r.json()).filter(o => !known.has(o.order_id));
    orders.push(...fresh);
    const drop = Math.max(0, orders.length - MAX_ORDERS);
    if (drop) { orders.splice(0, drop); current = Math.max(-1, current - drop); }
    $("status").className = "";
    $("status-text").textContent = `${orders.length} commandes · mise à jour ${new Date().toLocaleTimeString("fr-FR")}`;
    if (fresh.length && ($("follow").checked || current < 0)) select(orders.length - 1);
    else renderList(new Set(fresh.map(o => o.order_id)));
    updateNav();
    // Au premier chargement, l'historique reste « à traiter » : pas 50 prédictions par visiteur.
    if (!firstPoll) predictAll(fresh);
    firstPoll = false;
  } catch (e) {
    $("status").className = "down";
    $("status-text").textContent = `Commandes indisponibles (${e.message}), nouvel essai dans 5 s`;
  }
}

function renderDemo(s) {
  let text = s.message || "Démo indisponible", ready = false;
  if (s.running) text = `Démo en cours : ${s.produced} / ${s.orders} commandes`;
  else if (s.retry_after_seconds > 0) text = `Prochaine démo dans ${Math.ceil(s.retry_after_seconds / 60)} min`;
  else if (s.remaining_today < s.orders) text = "Plafond de démos du jour atteint";
  else if ("orders" in s) { text = `${s.orders} commandes générées en une minute environ`; ready = true; }
  $("demo").hidden = false;
  $("demo-text").textContent = text;
  $("demo-start").disabled = !ready;
}

async function pollDemo() {
  try {
    const r = await fetch("api/demo");
    if (r.status === 404) { $("demo").hidden = true; return; }
    renderDemo(await r.json());
  } catch (e) {
    renderDemo({message: "Simulateur ERP injoignable"});
  }
}

$("demo-start").onclick = async () => {
  $("demo-start").disabled = true;
  try {
    const r = await fetch("api/demo", {method: "POST", headers: {"X-Demo": "1"}});
    renderDemo(await r.json().catch(() => ({})));
    if (r.status === 202) $("follow").checked = true;   // on regarde les commandes arriver
  } catch (e) {
    renderDemo({message: "Simulateur ERP injoignable"});
  }
};

$("prev").onclick = () => select(current - 1, true);
$("next").onclick = () => select(current + 1, true);
document.addEventListener("keydown", e => {
  if (e.target.closest("input")) return;
  if (e.key === "ArrowLeft") select(current - 1, true);
  if (e.key === "ArrowRight") select(current + 1, true);
});
poll();
pollDemo();
setInterval(() => { poll(); pollDemo(); }, 5000);
}
</script>
</body>
</html>
"""
