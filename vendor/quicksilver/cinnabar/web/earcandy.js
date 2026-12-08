/* EarCandy: music on Cinnabar. Browse, search, liked songs, playlists, artists, and a player that keeps going while browsing (media.js, db/media.sql). */
"use strict";
let UI, STATS = {}, SAVED = new Map();
const isLiked = t => t.dz ? SAVED.has(t.dz) : STATS[t.id]?.mine === 1;
const COLS = "id,owner,kind,title,body,file,cover,duration,artist,album,genre,visibility,views,created_at";
const route = () => Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
const tracks = () => sb.from("mc_media").select(COLS).eq("kind", "track");
const artistOf = t => t.artist || hubWho(t.owner);
const coverOf = t => t.cover ? (t.dz ? t.cover : mcURL(t.cover)) : "";
const coverStyle = t => ({ background: t.cover ? `center/cover url("${coverOf(t)}")` : mcArt(t.title + t.artist) });

/* ── player ── */
const vidCard = cbEl("div", { class: "ea-video", hidden: true });
const P = { html: new Audio(), yt: new YTAudio(vidCard), queue: [], i: -1, shuffle: false, repeat: "off", seq: 0 };
P.audio = P.html; P.html.preload = "auto";
try { P.html.volume = P.yt.volume = +(localStorage.getItem("ea-vol") ?? 0.9); } catch { }
const onBoth = (ev, f) => { P.html.addEventListener(ev, e => P.audio === P.html && f(e)); P.yt.addEventListener(ev, e => P.audio === P.yt && f(e)); };
function play(list, i) { P.queue = list.slice(); P.i = i; load(true); }
async function load(go) {
  const t = P.queue[P.i]; if (!t) return;
  const seq = ++P.seq;
  P.html.pause(); P.yt.stop(); t.isPreview = false;
  if (!t.dz) { P.audio = P.html; vidCard.hidden = true; P.html.src = mcURL(t.file); if (go) P.html.play().catch(() => 0); sb.rpc("mc_view", { p: t.id }).then(() => 0, () => 0); }
  else {
    P.loading = true; bar();
    const found = await ytCandidates(t).catch(() => ({ ids: [] }));
    if (seq !== P.seq) return;
    P.loading = false;
    if (found.ids.length) {
      P.audio = P.yt; vidCard.hidden = false;
      P.yt.onfound = found.cached ? null : () => sb.from("ea_yt").insert({ dz: t.dz, yt: P.yt.src }).then(() => 0, () => 0);
      try { await P.yt.load(t, found.ids, go); } catch (e) { return usePreview(t, go, e.message); }
    } else usePreview(t, go);
  }
  if ("mediaSession" in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: t.title, artist: artistOf(t), album: t.album || "EarCandy", artwork: t.cover ? [{ src: coverOf(t), sizes: "512x512" }] : [] });
    for (const [a, f] of [["play", () => P.audio.play()], ["pause", () => P.audio.pause()], ["nexttrack", next], ["previoustrack", prev], ["seekto", d => { P.audio.currentTime = d.seekTime; }]]) try { navigator.mediaSession.setActionHandler(a, f); } catch { }
  }
  bar(); markPlaying();
}
function usePreview(t, go, why) {
  P.audio = P.html; vidCard.hidden = true;
  if (!t.preview) { cbToast(why || "That song couldn't be played right now."); return bar(); }
  t.isPreview = true; P.html.src = t.preview; if (go) P.html.play().catch(() => 0);
  cbToast("Playing a 30-second preview. The full song couldn't be reached right now.");
}
P.yt.addEventListener("found", () => P.yt.onfound?.());
P.yt.addEventListener("error", () => { const t = P.queue[P.i]; if (t && P.audio === P.yt) usePreview(t, true); });
function next() {
  if (!P.queue.length) return;
  if (P.repeat === "one") { P.audio.currentTime = 0; return P.audio.play(); }
  if (P.shuffle && P.queue.length > 1) { let j; do j = Math.floor(Math.random() * P.queue.length); while (j === P.i); P.i = j; }
  else if (P.i + 1 < P.queue.length) P.i++;
  else if (P.repeat === "all") P.i = 0;
  else { P.audio.pause(); P.audio.currentTime = 0; return bar(); }
  load(true);
}
function prev() { if (P.audio.currentTime > 3 || P.i <= 0) { P.audio.currentTime = 0; return; } P.i--; load(true); }
onBoth("ended", next);
const pBar = cbEl("div", { class: "ea-bar", hidden: true });
function bar() {
  const t = P.queue[P.i]; pBar.hidden = !t; if (!t) return;
  const playing = !P.audio.paused;
  const seek = cbEl("input", { type: "range", class: "ea-seek", min: 0, max: 1000, value: P.audio.duration ? P.audio.currentTime / P.audio.duration * 1000 : 0, oninput: e => { if (P.audio.duration) P.audio.currentTime = e.target.value / 1000 * P.audio.duration; } });
  const cur = cbEl("span", { class: "muted small ea-t", text: mcTime(P.audio.currentTime) }), dur = cbEl("span", { class: "muted small ea-t", text: mcTime(P.audio.duration || t.duration) });
  pBar.ontime = () => { if (document.activeElement !== seek && P.audio.duration) seek.value = P.audio.currentTime / P.audio.duration * 1000; cur.textContent = mcTime(P.audio.currentTime); dur.textContent = mcTime(P.audio.duration || t.duration); };
    const btn = (icon, title, f, on) => cbEl("button", { class: "icon-btn" + (on ? " on" : ""), title, "aria-label": title, html: cbIcon(icon), onclick: f });
  pBar.replaceChildren(
    cbEl("div", { class: "ea-now" }, cbEl("div", { class: "mc-art", style: coverStyle(t) }), cbEl("div", { class: "ea-nt" }, cbEl("b", { text: t.title }, t.isPreview ? cbEl("span", { class: "ea-badge", text: "Preview" }) : null, P.loading ? cbEl("span", { class: "ea-badge", text: "Loading" }) : null), cbEl("a", { class: "muted small", href: artistHref(t), text: artistOf(t) })),
      btn("heart", isLiked(t) ? "Remove from Liked songs" : "Add to Liked songs", () => like(t), isLiked(t))),
    cbEl("div", { class: "ea-mid" }, cbEl("div", { class: "ea-btns" },
      btn("shuffle", P.shuffle ? "Shuffle is on" : "Shuffle", () => { P.shuffle = !P.shuffle; bar(); }, P.shuffle), btn("prev", "Previous", prev),
      cbEl("button", { class: "ea-play", title: playing ? "Pause" : "Play", "aria-label": playing ? "Pause" : "Play", html: cbIcon(playing ? "pause" : "play"), onclick: () => P.audio.paused ? P.audio.play() : P.audio.pause() }),
      btn("next", "Next", next), btn("repeat", { off: "Repeat", all: "Repeating all", one: "Repeating this song" }[P.repeat], () => { P.repeat = { off: "all", all: "one", one: "off" }[P.repeat]; bar(); }, P.repeat !== "off")),
      P.repeat === "one" ? cbEl("span", { class: "ea-one", text: "1" }) : null,
      cbEl("div", { class: "ea-prog" }, cur, seek, dur)),
    cbEl("div", { class: "ea-right" }, btn("queue", "Queue", showQueue), btn("volume", "Mute", () => { P.html.muted = P.yt.muted = !P.audio.muted; bar(); }, P.audio.muted),
      cbEl("input", { type: "range", class: "ea-vol", min: 0, max: 100, value: Math.round(P.audio.volume * 100), title: "Volume", oninput: e => { P.html.volume = P.yt.volume = e.target.value / 100; try { localStorage.setItem("ea-vol", P.audio.volume); } catch { } } })));
}
for (const ev of ["play", "pause"]) onBoth(ev, () => { bar(); markPlaying(); });
onBoth("timeupdate", () => pBar.ontime?.());
onBoth("loadedmetadata", () => pBar.ontime?.());
P.html.addEventListener("error", () => { if (P.audio === P.html && P.html.src) cbToast("That song couldn't be played."); });
function markPlaying() { const id = P.queue[P.i]?.id; document.querySelectorAll(".ea-row").forEach(r => r.classList.toggle("playing", r.dataset.id === id && !P.audio.paused)); }
function showQueue() {
  const list = cbEl("div", { class: "ea-queue" }, ...P.queue.map((t, i) => cbEl("button", { class: "ea-qrow" + (i === P.i ? " on" : ""), onclick: () => { P.i = i; load(true); document.querySelector(".scrim")?.dispatchEvent(new MouseEvent("mousedown")); } },
    cbEl("div", { class: "mc-art sm", style: coverStyle(t) }), cbEl("span", { class: "grow", text: t.title }), cbEl("span", { class: "muted small", text: artistOf(t) }))));
  cbDialog("Queue", P.queue.length ? list : cbEl("p", { class: "muted", text: "Nothing queued." }), [{ label: "Clear", result: "clear" }, { label: "Close", cls: "primary", result: true }]).then(v => { if (v === "clear") { P.queue = P.queue.slice(P.i, P.i + 1); P.i = 0; bar(); } });
}
async function like(t) {
  if (t.dz) {
    try {
      if (SAVED.has(t.dz)) { await mcQ(sb.from("ea_saved").delete().eq("owner", CB_USER.id).eq("dz", t.dz)); SAVED.delete(t.dz); }
      else { const song = { ...t }; delete song.isPreview; await mcQ(sb.from("ea_saved").insert({ dz: t.dz, song })); SAVED.set(t.dz, song); }
      cbToast(SAVED.has(t.dz) ? "Added to Liked songs" : "Removed from Liked songs"); bar();
      document.querySelectorAll(`.ea-row[data-id="${t.id}"] .ea-like`).forEach(b => b.classList.toggle("on", SAVED.has(t.dz)));
    } catch (e) { hubErr(e); }
    return;
  }
  const st = STATS[t.id] ||= { likes: 0, mine: null };
  try { await mcVote(t.id, st.mine, 1); st.mine = st.mine === 1 ? null : 1; cbToast(st.mine === 1 ? "Added to Liked songs" : "Removed from Liked songs"); bar(); document.querySelectorAll(`.ea-row[data-id="${t.id}"] .ea-like`).forEach(b => b.classList.toggle("on", st.mine === 1)); } catch (e) { hubErr(e); }
}
const artistHref = t => t.dz ? "#ar=" + t.artistId : t.artist ? "#a=" + encodeURIComponent(t.artist) : "#ch=" + t.owner;

/* ── views ── */
function table(list, opts = {}) {
  if (!list.length) return opts.empty || cbEl("div", { class: "muted small", text: "No songs here yet." });
  const rows = list.map((t, i) => {
    const r = cbEl("div", { class: "ea-row", "data-id": t.id, role: "button", tabindex: 0, ondblclick: () => play(list, i), onkeydown: e => { if (e.key === "Enter") play(list, i); } },
      cbEl("span", { class: "ea-n" }, cbEl("span", { class: "num", text: i + 1 }), cbEl("button", { class: "icon-btn ea-rp", title: "Play", html: cbIcon("play"), onclick: () => play(list, i) })),
      cbEl("div", { class: "ea-tt" }, cbEl("div", { class: "mc-art sm", style: coverStyle(t) }), cbEl("div", {}, cbEl("b", { text: t.title }), cbEl("a", { class: "muted small", href: artistHref(t), text: artistOf(t) }))),
      t.dz && t.albumId ? cbEl("a", { class: "muted small ea-al", href: "#al=" + t.albumId, text: t.album }) : cbEl("span", { class: "muted small ea-al", text: t.album || "" }),
      cbEl("span", { class: "muted small ea-pl", text: t.dz ? (t.explicit ? "Explicit" : "") : mcCount(t.views) + " plays" }),
      cbEl("button", { class: "icon-btn ea-like" + (isLiked(t) ? " on" : ""), title: "Like", html: cbIcon("heart"), onclick: () => like(t) }),
      cbEl("span", { class: "muted small", text: mcTime(t.duration) }),
      cbEl("button", { class: "icon-btn", title: "More", html: cbIcon("more"), onclick: e => menu(e.currentTarget, t, opts.playlist) }));
    return r;
  });
  return cbEl("div", { class: "ea-table" }, cbEl("div", { class: "ea-row head" }, cbEl("span", { text: "#" }), cbEl("span", { text: "Title" }), cbEl("span", { class: "ea-al", text: "Album" }), cbEl("span", { class: "ea-pl", text: "" }), cbEl("span"), cbEl("span", { html: cbIcon("clock") }), cbEl("span")), ...rows);
}
async function menu(anchor, t, pl) {
  const mine = t.owner === CB_USER.id;
  const items = [{ label: "Play next", icon: "play", run: () => { if (!P.queue.length) return play([t], 0); P.queue.splice(P.i + 1, 0, t); cbToast("Plays next"); } },
    { label: "Add to queue", icon: "queue", run: () => { if (!P.queue.length) return play([t], 0); P.queue.push(t); cbToast("Added to the queue"); } },
    { label: "Add to playlist", icon: "list", run: async () => cbMenuAt(anchor, t.dz ? await saveSong(t) : await mcSaveTo(t)) }];
  if (t.dz) {
    items.push({ label: "Go to artist", icon: "people", run: () => { location.hash = "ar=" + t.artistId; } }, { label: "Go to album", icon: "music", run: () => { location.hash = "al=" + t.albumId; } });
    if (pl && pl.owner === CB_USER.id) items.push({ label: "Remove from this playlist", icon: "close", run: async () => { await mcQ(sb.from("mc_playlists").update({ songs: pl.songs.filter(x => x.dz !== t.dz), updated_at: new Date().toISOString() }).eq("id", pl.id)).catch(hubErr); render(); } });
    return cbMenuAt(anchor, items);
  }
  items.push({ label: "Copy link", icon: "link", run: () => mcShare(t, "earcandy.html") });
  if (pl && pl.owner === CB_USER.id) items.push({ label: "Remove from this playlist", icon: "close", run: async () => { await mcQ(sb.from("mc_playlists").update({ items: pl.items.filter(x => x !== t.id), updated_at: new Date().toISOString() }).eq("id", pl.id)).catch(hubErr); render(); } });
  if (mine) items.push({ label: "Edit details", icon: "edit", run: () => mcEdit(t).then(ok => ok && render(), hubErr) }, { label: "Delete", icon: "trash", run: () => mcDelete(t).then(ok => ok && render(), hubErr) });
  else items.push({ label: "Report", icon: "flag", run: () => mcReport(t) });
  cbMenuAt(anchor, items);
}
function tiles(list) {
  return cbEl("div", { class: "ea-tiles" }, ...list.map((t, i) => cbEl("div", { class: "ea-tile", onclick: () => play(list, i) },
    cbEl("div", { class: "mc-art lg", style: coverStyle(t) }, cbEl("span", { class: "ea-tplay", html: cbIcon("play") })), cbEl("b", { text: t.title }), cbEl("span", { class: "muted small", text: artistOf(t) }))));
}
async function withStats(list) { const own = list.filter(t => !t.dz); if (!own.length) return list; Object.assign(STATS, await mcStats(own.map(t => t.id))); await hubPeople(own.map(t => t.owner)); return list; }
function head(title, sub, list, extra) {
  return cbEl("div", { class: "ea-head" }, cbEl("div", { class: "mc-art xl", style: { background: mcArt(title) } }, cbEl("span", { html: cbIcon("music") })),
    cbEl("div", { class: "grow" }, cbEl("div", { class: "muted small", text: sub }), cbEl("h2", { text: title }),
      cbEl("div", { class: "ea-hbtns" }, list?.length ? cbEl("button", { class: "ea-play big", title: "Play", html: cbIcon("play"), onclick: () => play(list, 0) }) : null,
        list?.length > 1 ? cbEl("button", { class: "btn ghost", html: cbIcon("shuffle") + "<span>Shuffle</span>", onclick: () => { P.shuffle = true; play(list, Math.floor(Math.random() * list.length)); } }) : null, extra)));
}
async function saveSong(t) {
  const lists = await mcQ(sb.from("mc_playlists").select("*").eq("owner", CB_USER.id).eq("kind", "track").order("updated_at", { ascending: false })).catch(() => []);
  const song = { ...t }; delete song.isPreview;
  const add = async p => { const have = p.songs || []; if (have.some(x => x.dz === t.dz)) return cbToast(`Already in ${p.name}`); await mcQ(sb.from("mc_playlists").update({ songs: [...have, song], updated_at: new Date().toISOString() }).eq("id", p.id)); cbToast(`Saved to ${p.name}`); render(); };
  return [...lists.map(p => ({ label: p.name, icon: "list", run: () => add(p).catch(hubErr) })),
    { label: "New playlist…", icon: "plus", run: async () => { const n = await cbPrompt("New playlist", "", "Name"); if (!n) return; await mcQ(sb.from("mc_playlists").insert({ kind: "track", name: n.slice(0, 80), songs: [song] })).catch(hubErr); cbToast(`Saved to ${n}`); render(); } }];
}
const sect = (title, more) => cbEl("div", { class: "ea-sect" }, cbEl("h3", { class: "ec-h", text: title }), more ? cbEl("a", { class: "muted small", href: more, text: "Show all" }) : null);
function albums(list) {
  return cbEl("div", { class: "ea-tiles" }, ...list.map(a => cbEl("a", { class: "ea-tile", href: "#al=" + a.id },
    cbEl("div", { class: "mc-art lg", style: { background: `center/cover url("${a.cover}")` } }, cbEl("span", { class: "ea-tplay", html: cbIcon("play"), onclick: async e => { e.preventDefault(); e.stopPropagation(); const d = await Music.album(a.id).catch(hubErr); if (d?.tracks.length) play(d.tracks, 0); } })),
    cbEl("b", { text: a.title }), cbEl("span", { class: "muted small", text: [a.year, a.artist].filter(Boolean).join(" · ") }))));
}
function artists(list) {
  return cbEl("div", { class: "ea-artists" }, ...list.map(a => cbEl("a", { class: "ea-artist", href: "#ar=" + a.id },
    cbEl("div", { class: "ea-face", style: { background: `center/cover url("${a.picture}")` } }), cbEl("b", { text: a.name }), cbEl("span", { class: "muted small", text: "Artist" }))));
}
function banner(kind, title, sub, img, list, round) {
  return cbEl("div", { class: "ea-head ea-banner" }, cbEl("div", { class: "mc-art xl" + (round ? " round" : ""), style: { background: `center/cover url("${img}")` } }),
    cbEl("div", { class: "grow" }, cbEl("div", { class: "muted small", text: kind }), cbEl("h2", { text: title }), cbEl("div", { class: "muted small", text: sub }),
      cbEl("div", { class: "ea-hbtns" }, list?.length ? cbEl("button", { class: "ea-play big", title: "Play", html: cbIcon("play"), onclick: () => play(list, 0) }) : null,
        list?.length > 1 ? cbEl("button", { class: "btn ghost", html: cbIcon("shuffle") + "<span>Shuffle</span>", onclick: () => { P.shuffle = true; play(list, Math.floor(Math.random() * list.length)); } }) : null)));
}
const fans = n => n ? mcCount(n) + " fans" : "";
async function render() {
  const r = route(), v = UI.view = hubView(UI.view);
  const k = r.v || (Object.keys(r).length ? "" : "home");
  const lists = await mcQ(sb.from("mc_playlists").select("*").eq("owner", CB_USER.id).eq("kind", "track").order("updated_at", { ascending: false })).catch(() => []);
  const nav = cbEl("div", { class: "ml-side ea-nav" }, ...[["home", "Home", "home"], ["liked", "Liked songs", "heart"], ["mine", "Your uploads", "upload"]]
    .map(([key, n, i]) => cbEl("button", { class: "ml-f" + (k === key ? " on" : ""), onclick: () => { location.hash = "v=" + key; } }, cbIconEl(i), cbEl("span", { text: n }))),
    cbEl("div", { class: "cap", text: "Playlists" }), ...lists.map(p => cbEl("button", { class: "ml-f" + (r.p === p.id ? " on" : ""), onclick: () => { location.hash = "p=" + p.id; } }, cbIconEl("list"), cbEl("span", { text: p.name }))),
    cbEl("button", { class: "ml-f", onclick: async () => { const n = await cbPrompt("New playlist", "", "Name"); if (!n) return; const [p] = await mcQ(sb.from("mc_playlists").insert({ kind: "track", name: n.slice(0, 80) }).select()).catch(e => (hubErr(e), [])); if (p) location.hash = "p=" + p.id; } }, cbIconEl("plus"), cbEl("span", { text: "New playlist" })),
    cbEl("div", { class: "grow" }), cbEl("button", { class: "btn primary", html: cbIcon("upload") + "<span>Upload a song</span>", onclick: upload }));
  const main = cbEl("div", { class: "ea-main" });
  const put = main.append.bind(main); main.append = (...k) => put(...k.filter(x => x != null));
  v.append(cbEl("div", { class: "ml-wrap ea-wrap" }, nav, main));
  try {
    if (r.t) {   // shared link to one song
      const [t] = await mcQ(tracks().eq("id", r.t)); if (!t) return main.append(hubEmpty("music", "This song isn't available", "It may be private, or it was deleted."));
      await withStats([t]); UI.title.textContent = t.title;
      main.append(head(t.title, artistOf(t) + (t.album ? " · " + t.album : ""), [t]), t.body ? cbEl("p", { class: "ea-notes", text: t.body }) : null, table([t]));
      const box = mcComments(t); main.append(cbEl("h3", { class: "ec-h", text: "Comments" }), box);
      return;
    }
    if (r.ar) {
      const d = await Music.artist(r.ar); UI.title.textContent = d.artist.name;
      return main.append(banner("Artist", d.artist.name, fans(d.artist.fans), d.artist.picture, d.tracks, true), sect("Popular"), table(d.tracks.slice(0, 10)),
        d.albums.length ? sect("Discography") : null, d.albums.length ? albums(d.albums) : null, d.related.length ? sect("Fans also like") : null, d.related.length ? artists(d.related) : null);
    }
    if (r.al) {
      const d = await Music.album(r.al); UI.title.textContent = d.album.title;
      const len = d.tracks.reduce((n, t) => n + (t.duration || 0), 0);
      return main.append(banner(d.album.type === "single" ? "Single" : "Album", d.album.title, [d.album.artist, d.album.year, `${d.tracks.length} songs, ${Math.round(len / 60)} min`].filter(Boolean).join(" · "), d.album.cover, d.tracks),
        table(d.tracks), d.album.label ? cbEl("div", { class: "muted small ea-label", text: "℗ " + d.album.label }) : null);
    }
    if (r.g) {
      const l = await Music.genre(r.g); UI.title.textContent = r.n || "Genre";
      return main.append(banner("Genre", r.n || "Genre", "Top songs right now", l[0]?.cover || "", l), table(l));
    }
    if (r.q) {
      UI.title.textContent = `Results for “${r.q}”`; const term = r.q.replace(/[%_,()]/g, " ").trim();
      const [cat, own] = await Promise.all([Music.search(r.q).catch(e => (hubErr(e), { tracks: [], artists: [], albums: [] })),
        mcQ(tracks().eq("visibility", "public").or(`title.ilike.%${term}%,artist.ilike.%${term}%,album.ilike.%${term}%,genre.ilike.%${term}%`).order("views", { ascending: false }).limit(50)).then(withStats).catch(() => [])]);
      if (!cat.tracks.length && !own.length && !cat.artists.length) return main.append(hubEmpty("search", "Nothing found", "Try a song, artist or album."));
      if (cat.artists[0]) main.append(sect("Top result"), cbEl("a", { class: "ea-top", href: "#ar=" + cat.artists[0].id }, cbEl("div", { class: "ea-face lg", style: { background: `center/cover url("${cat.artists[0].picture}")` } }), cbEl("div", {}, cbEl("h2", { text: cat.artists[0].name }), cbEl("span", { class: "chip", text: "Artist" }))));
      if (cat.tracks.length) main.append(sect("Songs"), table(cat.tracks));
      if (cat.artists.length > 1) main.append(sect("Artists"), artists(cat.artists));
      if (cat.albums.length) main.append(sect("Albums"), albums(cat.albums));
      if (own.length) main.append(sect("Uploaded to Cinnabar"), table(own));
      return;
    }
    if (r.a) {
      const l = await withStats(await mcQ(tracks().eq("artist", r.a).neq("visibility", "private").order("created_at", { ascending: false }).limit(200)));
      UI.title.textContent = r.a; return main.append(head(r.a, "Artist", l), table(l));
    }
    if (r.ch) {
      const l = await withStats(await mcQ(tracks().eq("owner", r.ch).order("created_at", { ascending: false }).limit(200)));
      await hubPeople([r.ch]); UI.title.textContent = hubWho(r.ch); return main.append(head(hubWho(r.ch), "Uploads by", l), table(l));
    }
    if (r.p) {
      const [p] = await mcQ(sb.from("mc_playlists").select("*").eq("id", r.p));
      if (!p) return main.append(hubEmpty("list", "Playlist not found", "It may be private."));
      const got = p.items.length ? await mcQ(tracks().in("id", p.items)) : [];
      const l = [...await withStats(p.items.map(i => got.find(t => t.id === i)).filter(Boolean)), ...(p.songs || [])];
      UI.title.textContent = p.name;
      const mine = p.owner === CB_USER.id;
      const extra = mine ? cbEl("button", { class: "icon-btn", title: "Playlist options", html: cbIcon("more"), onclick: e => cbMenuAt(e.currentTarget, [
        { label: "Rename", icon: "edit", run: async () => { const n = await cbPrompt("Rename playlist", p.name); if (n) { await mcQ(sb.from("mc_playlists").update({ name: n.slice(0, 80) }).eq("id", p.id)).catch(hubErr); render(); } } },
        { label: p.public ? "Make private" : "Make public", icon: "lock", run: async () => { await mcQ(sb.from("mc_playlists").update({ public: !p.public }).eq("id", p.id)).catch(hubErr); render(); } },
        { label: "Copy link", icon: "link", run: () => navigator.clipboard?.writeText(new URL("earcandy.html#p=" + p.id, location.href).href).then(() => cbToast("Link copied")) },
        { label: "Delete playlist", icon: "trash", run: async () => { if (await cbConfirm("Delete this playlist?", "The songs stay; only the list goes.", "Delete", true)) { await mcQ(sb.from("mc_playlists").delete().eq("id", p.id)).catch(hubErr); location.hash = "v=home"; } } }]) }) : null;
      return main.append(head(p.name, `Playlist · ${l.length} songs${p.public ? " · public" : ""}`, l, extra), table(l, { playlist: p, empty: hubEmpty("list", "Nothing here yet", "Add songs with ⋯ → Add to playlist.") }));
    }
    if (k === "liked") {
      UI.title.textContent = "Liked songs";
      const ids = (await mcQ(sb.from("mc_votes").select("media_id").eq("user_id", CB_USER.id).eq("v", 1))).map(x => x.media_id);
      const l = [...[...SAVED.values()].reverse(), ...await withStats(ids.length ? await mcQ(tracks().in("id", ids)) : [])];
      return main.append(head("Liked songs", "Playlist", l), table(l, { empty: hubEmpty("heart", "Songs you like show up here", "Tap the heart on any song.") }));
    }
    if (k === "mine") {
      UI.title.textContent = "Your uploads";
      const l = await withStats(await mcQ(tracks().eq("owner", CB_USER.id).order("created_at", { ascending: false })));
      return main.append(cbEl("div", { class: "muted small ec-quota", text: "Each account can keep up to 250 MB of songs and videos (50 MB per file). MP3, M4A, OGG, FLAC and WAV work." }),
        table(l, { empty: hubEmpty("upload", "You haven't uploaded any songs", "Upload your own music, up to 50 MB a song.", cbEl("button", { class: "btn primary", text: "Upload a song", onclick: upload })) }));
    }
    UI.title.textContent = "Home";
    const [chart, gen, fresh] = await Promise.all([Music.chart(), Music.genres().catch(() => []), mcQ(tracks().eq("visibility", "public").order("created_at", { ascending: false }).limit(12)).then(withStats).catch(() => [])]);
    const hour = new Date().getHours();
    main.append(cbEl("h2", { class: "ea-hello", text: hour < 5 ? "Up late?" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening" }),
      gen.length ? cbEl("div", { class: "ec-chips" }, ...gen.slice(0, 14).map(g => cbEl("a", { class: "chip", href: `#g=${g.id}&n=${encodeURIComponent(g.name)}`, text: g.name }))) : null,
      SAVED.size ? sect("Your liked songs", "#v=liked") : null, SAVED.size ? tiles([...SAVED.values()].reverse().slice(0, 6)) : null,
      sect("Top songs right now"), table(chart.tracks.slice(0, 10)),
      sect("Popular albums"), albums(chart.albums.slice(0, 12)),
      sect("Popular artists"), artists(chart.artists.slice(0, 12)),
      fresh.length ? sect("New on Cinnabar") : null, fresh.length ? tiles(fresh) : null);
  } catch (e) { hubErr(e); main.append(hubEmpty("music", "Couldn't load music", e.message)); }
  markPlaying();
}
async function upload() { const t = await mcUploadDialog("track"); if (t) { location.hash = "v=mine"; render(); } }

(async () => {
  UI = await hubBoot("EarCandy");
  for (const x of await mcQ(sb.from("ea_saved").select("dz,song").eq("owner", CB_USER.id).order("created_at")).catch(() => [])) SAVED.set(x.dz, x.song);
  UI.search = cbEl("input", { class: "field ec-search", type: "search", placeholder: "Songs, artists, albums", onkeydown: e => { if (e.key === "Enter" && e.target.value.trim()) location.hash = "q=" + encodeURIComponent(e.target.value.trim()); } });
  UI.actions.append(UI.search);
  document.querySelector(".hub-main").append(vidCard, pBar);
  addEventListener("keydown", e => { if (e.key === " " && !e.target.closest("input,textarea,select,button,[contenteditable]") && P.queue.length) { e.preventDefault(); P.audio.paused ? P.audio.play() : P.audio.pause(); } });
  addEventListener("hashchange", render);
  render();
})();
