"use strict";
const $ = s => document.querySelector(s);
const KINDS = [
  ["bookmarks", "Bookmarks", "Added, renamed into folders, or deleted on any device"],
  ["extensions", "Extensions", "Store extensions install themselves on your other computers"],
  ["settings", "Settings", "Search engine, home page, privacy, theme and clock"],
  ["tabs", "Open tabs", "See and open tabs from your other devices below"],
];
const ago = t => {
  if (!t) return "never";
  const s = (Date.now() - (typeof t === "number" ? t * 1000 : Date.parse(t))) / 1000;
  return s < 45 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " d ago";
};
let renamed = false;

function render(st) {
  const acc = $("#account");
  acc.innerHTML = "";
  const signedIn = !!st.user;
  $("#what").hidden = $("#this").hidden = $("#others").hidden = !signedIn;
  if (!signedIn) {
    acc.append(qsEl(`<div class="cin-cta"><img src="quicksilver://cinnabar/assets/logo.png" alt="Cinnabar">
      <p>Sign in with your Cinnabar account to turn on sync. Your data is stored in your account and only you can read it.</p>
      <a class="btn cin" href="quicksilver://cinnabar/index.html">Sign in to Cinnabar</a></div>`));
    return;
  }
  const row = qsEl(`<div class="row"><span class="av"></span><div class="who"><b></b><small></small>
    <div class="state ${st.state}"><i></i><span></span></div></div><button class="btn" id="now">Sync now</button></div>`);
  row.querySelector(".av").textContent = (st.user.name || st.user.email || "?")[0];
  row.querySelector("b").textContent = "Syncing as " + (st.user.name || st.user.email);
  row.querySelector("small").textContent = st.user.email || "";
  row.querySelector(".state span").textContent = st.state === "syncing" ? "Syncing…" : st.state === "error" ? "Couldn't sync: " + st.error : "Last synced " + ago(st.last);
  row.querySelector("#now").onclick = async () => render(await qs("sync.now"));
  acc.append(row);

  const kinds = $("#kinds"); kinds.innerHTML = "";
  for (const [k, title, desc] of KINDS) {
    const el = qsEl(`<div class="kind"><div><b>${title}</b><small>${desc}</small></div><button class="switch" role="switch" aria-label="${title}" aria-checked="${!!st.prefs[k]}"></button></div>`);
    el.querySelector(".switch").onclick = async () => render(await qs("sync.set", { kind: k, on: !st.prefs[k] }));
    kinds.append(el);
  }
  if (!renamed && document.activeElement !== $("#devname")) $("#devname").value = st.device.name;

  const box = $("#devices"); box.innerHTML = "";
  const tabsBy = Object.fromEntries((st.tabs || []).map(t => [t.device, t]));
  if (!st.devices.length) box.append(qsEl(`<div class="dev"><div class="none">No other devices yet. Sign in to Cinnabar in Quicksilver on another computer and its tabs show up here.</div></div>`));
  for (const d of st.devices) {
    const el = qsEl(`<div class="dev"><header><b></b><small></small><button class="btn danger">Remove</button></header><ul></ul></div>`);
    el.querySelector("b").textContent = d.name;
    el.querySelector("small").textContent = (d.platform ? d.platform + " · " : "") + "active " + ago(d.last_seen);
    el.querySelector(".btn").onclick = async () => { if (confirm(`Remove “${d.name}” from sync? Its open tabs disappear here until it syncs again.`)) { await qs("sync.forget", { id: d.id }); refresh(); } };
    const ul = el.querySelector("ul");
    const wins = (tabsBy[d.id] && tabsBy[d.id].windows) || [];
    const all = wins.flat();
    if (!all.length) ul.append(qsEl(`<li class="none">No open tabs synced.</li>`));
    for (const t of all.slice(0, 60)) {
      const li = qsEl(`<li><a href="#"><span></span><small></small></a></li>`);
      li.querySelector("span").textContent = t.title || t.url;
      try { li.querySelector("small").textContent = new URL(t.url).hostname.replace(/^www\./, ""); } catch (e) { /* keep empty */ }
      li.querySelector("a").onclick = ev => { ev.preventDefault(); qs("sync.open", { url: t.url }); };
      ul.append(li);
    }
    box.append(el);
  }
}
const refresh = async () => render(await qs("sync.status"));
$("#rename").addEventListener("submit", async e => { e.preventDefault(); renamed = false; render(await qs("sync.rename", { name: $("#devname").value })); qsToast("Device renamed"); });
$("#devname").addEventListener("input", () => (renamed = true));
browser.sync.onChanged.addListener(render);
browser.storage.onChanged.addListener(ch => { if ("cinnabar_account" in ch) setTimeout(refresh, 1500); });
setInterval(refresh, 30000);
(async () => { const S = await QSStore.getSettings(); qsApplyAccent(S.theme.accent); qsApplyMode(S.theme.mode); refresh(); })();
