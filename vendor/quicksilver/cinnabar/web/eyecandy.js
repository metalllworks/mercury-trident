/* EyeCandy: videos on Cinnabar. Home, subscriptions, library, channels, watch page with likes, comments and up next (media.js, db/media.sql). */
"use strict";
let UI, cleanup = [];
const COLS = "id,owner,kind,title,body,file,cover,duration,visibility,views,created_at";
const route = () => Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
const feed = (q = sb.from("mc_media").select(COLS).eq("kind", "video")) => q;

function card(m, wide) {
  const thumb = cbEl("div", { class: "ec-thumb", style: { background: m.cover ? `center/cover url(${mcURL(m.cover)})` : mcArt(m.title) } },
    m.duration ? cbEl("span", { class: "ec-dur", text: mcTime(m.duration) }) : null, m.visibility !== "public" ? cbEl("span", { class: "ec-vis", text: m.visibility === "private" ? "Private" : "Unlisted" }) : null);
  const meta = cbEl("div", { class: "ec-meta" },
    wide ? null : hubAvatar(m.owner, 34),
    cbEl("div", { class: "grow" }, cbEl("b", { class: "ec-title", text: m.title }),
      cbEl("a", { class: "muted small ec-ch", href: "#ch=" + m.owner, text: hubWho(m.owner), onclick: e => e.stopPropagation() }),
      cbEl("div", { class: "muted small", text: `${mcCount(m.views)} view${m.views == 1 ? "" : "s"} · ${mcAgo(m.created_at)}` })),
    cbEl("button", { class: "icon-btn ec-more", title: "More", html: cbIcon("more"), onclick: e => { e.stopPropagation(); menu(e.currentTarget, m); } }));
  return cbEl("a", { class: "ec-card" + (wide ? " wide" : ""), href: "#w=" + m.id }, thumb, meta);
}
async function menu(anchor, m) {
  const mine = m.owner === CB_USER.id;
  const items = [{ label: "Save to playlist", icon: "list", run: async () => cbMenuAt(anchor, await mcSaveTo(m)) }, { label: "Copy link", icon: "link", run: () => mcShare(m, "eyecandy.html") }];
  if (mine) items.push({ label: "Edit details", icon: "edit", run: () => mcEdit(m).then(ok => ok && render(), hubErr) }, { label: "Delete", icon: "trash", run: () => mcDelete(m).then(ok => ok && (location.hash = "v=mine"), hubErr) });
  else items.push({ label: "Report", icon: "flag", run: () => mcReport(m) });
  cbMenuAt(anchor, items);
}
function grid(list, empty) {
  if (!list.length) return empty;
  return cbEl("div", { class: "ec-grid" }, ...list.map(m => card(m)));
}
async function render() {
  cleanup.forEach(f => f()); cleanup = [];
  const r = route(), v = UI.view = hubView(UI.view);
  const nav = cbEl("div", { class: "ml-side ec-nav" }, ...[["home", "Home", "home"], ["subs", "Subscriptions", "people"], ["library", "Library", "folder"], ["mine", "Your videos", "video"]]
    .map(([k, n, i]) => cbEl("button", { class: "ml-f" + ((r.v || (r.w || r.ch || r.q || r.p ? "" : "home")) === k ? " on" : ""), onclick: () => { location.hash = "v=" + k; } }, cbIconEl(i), cbEl("span", { text: n }))),
    cbEl("div", { class: "grow" }), cbEl("button", { class: "btn primary ec-up", html: cbIcon("upload") + "<span>Upload</span>", onclick: upload }));
  const main = cbEl("div", { class: "ec-main" });
  v.append(cbEl("div", { class: "ml-wrap ec-wrap" }, nav, main));
  try {
    if (r.w) return await watch(main, r.w);
    if (r.ch) return await channel(main, r.ch);
    if (r.p) return await playlist(main, r.p);
    if (r.q) { UI.title.textContent = `Results for “${r.q}”`; const term = r.q.replace(/[%_,()]/g, " ").trim(); const l = await mcQ(feed().eq("visibility", "public").or(`title.ilike.%${term}%,body.ilike.%${term}%`).order("views", { ascending: false }).limit(60)); await hubPeople(l.map(m => m.owner)); return main.append(grid(l, hubEmpty("search", "Nothing found", "Try other words."))); }
    const k = r.v || "home";
    UI.title.textContent = { home: "Home", subs: "Subscriptions", library: "Library", mine: "Your videos" }[k] || "EyeCandy";
    if (k === "home") {
      const [fresh, top] = await Promise.all([mcQ(feed().eq("visibility", "public").order("created_at", { ascending: false }).limit(24)), mcQ(feed().eq("visibility", "public").order("views", { ascending: false }).limit(12))]);
      await hubPeople([...fresh, ...top].map(m => m.owner));
      if (!fresh.length) return main.append(hubEmpty("video", "No videos yet", "Be the first: upload a video up to 50 MB.", cbEl("button", { class: "btn primary", text: "Upload a video", onclick: upload })));
      main.append(cbEl("h2", { class: "ec-h", text: "Popular" }), grid(top), cbEl("h2", { class: "ec-h", text: "New" }), grid(fresh));
    } else if (k === "subs") {
      const subs = await mcQ(sb.from("mc_subs").select("channel").eq("subscriber", CB_USER.id));
      if (!subs.length) return main.append(hubEmpty("people", "No subscriptions", "Subscribe to a channel and its new videos show up here."));
      const l = await mcQ(feed().in("owner", subs.map(s => s.channel)).order("created_at", { ascending: false }).limit(60));
      await hubPeople([...l.map(m => m.owner), ...subs.map(s => s.channel)]);
      main.append(cbEl("div", { class: "ec-chips" }, ...subs.map(s => cbEl("a", { class: "chip ec-subchip", href: "#ch=" + s.channel }, hubAvatar(s.channel, 22), cbEl("span", { text: hubWho(s.channel) })))), grid(l, hubEmpty("video", "Nothing new", "Your channels haven't posted yet.")));
    } else if (k === "library") {
      const [liked, lists] = await Promise.all([mcQ(sb.from("mc_votes").select("media_id").eq("user_id", CB_USER.id).eq("v", 1)), mcQ(sb.from("mc_playlists").select("*").eq("owner", CB_USER.id).eq("kind", "video").order("updated_at", { ascending: false }))]);
      const lv = liked.length ? await mcQ(feed().in("id", liked.map(x => x.media_id))) : [];
      await hubPeople(lv.map(m => m.owner));
      main.append(cbEl("h2", { class: "ec-h", text: "Playlists" }), lists.length ? cbEl("div", { class: "ec-chips" }, ...lists.map(p => cbEl("a", { class: "chip", href: "#p=" + p.id, text: `${p.name} · ${p.items.length}` }))) : cbEl("div", { class: "muted small", text: "Save a video to a playlist from its ⋯ menu." }),
        cbEl("h2", { class: "ec-h", text: "Liked videos" }), grid(lv, cbEl("div", { class: "muted small", text: "Videos you like show up here." })));
    } else if (k === "mine") {
      const l = await mcQ(feed().eq("owner", CB_USER.id).order("created_at", { ascending: false }));
      await hubPeople([CB_USER.id]);
      main.append(cbEl("div", { class: "muted small ec-quota", text: `Each account can keep up to 250 MB of videos and songs (50 MB per file).` }), grid(l, hubEmpty("upload", "You haven't uploaded anything", "Videos up to 50 MB: MP4 or WebM work everywhere.", cbEl("button", { class: "btn primary", text: "Upload a video", onclick: upload }))));
    }
  } catch (e) { hubErr(e); main.append(hubEmpty("video", "Couldn't load videos", e.message)); }
}
async function watch(main, id) {
  const [m] = await mcQ(sb.from("mc_media").select(COLS).eq("id", id));
  if (!m) { UI.title.textContent = "EyeCandy"; return main.append(hubEmpty("video", "This video isn't available", "It may be private, or it was deleted.")); }
  UI.title.textContent = m.title; document.title = m.title + " — EyeCandy";
  await hubPeople([m.owner]);
  const vid = cbEl("video", { class: "ec-video", controls: true, autoplay: true, playsinline: true, preload: "auto", src: mcURL(m.file), poster: mcURL(m.cover) || "" });
  vid.addEventListener("play", () => sb.rpc("mc_view", { p: m.id }).then(() => 0, () => 0), { once: true });
  const key = e => {
    if (e.target.closest("input,textarea,select,[contenteditable]")) return;
    const k = e.key.toLowerCase();
    if (k === "k" || k === " ") { e.preventDefault(); vid.paused ? vid.play() : vid.pause(); }
    else if (k === "j" || k === "arrowleft") vid.currentTime -= k === "j" ? 10 : 5;
    else if (k === "l" || k === "arrowright") vid.currentTime += k === "l" ? 10 : 5;
    else if (k === "f") document.fullscreenElement ? document.exitFullscreen() : vid.requestFullscreen?.();
    else if (k === "m") vid.muted = !vid.muted;
  };
  addEventListener("keydown", key); cleanup.push(() => { removeEventListener("keydown", key); vid.pause(); vid.removeAttribute("src"); vid.load(); });
  const st = (await mcStats([m.id]))[m.id] || { likes: 0, dislikes: 0, comments: 0, mine: null };
  const ch = await mcQ(sb.rpc("mc_channel", { p: m.owner })).catch(() => ({ subs: 0, mine: false }));
  const likeB = cbEl("button", { class: "btn ghost ec-vote" }), disB = cbEl("button", { class: "btn ghost ec-vote dis" });
  const paint = () => { likeB.innerHTML = cbIcon("thumb") + `<span>${mcCount(st.likes)}</span>`; disB.innerHTML = cbIcon("thumb") + `<span>${mcCount(st.dislikes)}</span>`; likeB.classList.toggle("on", st.mine === 1); disB.classList.toggle("on", st.mine === -1); };
  const vote = v => async () => { const was = st.mine; try { await mcVote(m.id, was, v); if (was === 1) st.likes--; if (was === -1) st.dislikes--; st.mine = was === v ? null : v; if (st.mine === 1) st.likes++; if (st.mine === -1) st.dislikes++; paint(); } catch (e) { hubErr(e); } };
  likeB.onclick = vote(1); disB.onclick = vote(-1); likeB.title = "I like this"; disB.title = "I dislike this"; paint();
  const subB = cbEl("button", { class: "btn" });
  const subPaint = () => { subB.textContent = ch.mine ? "Subscribed" : "Subscribe"; subB.className = "btn " + (ch.mine ? "ghost" : "primary"); subs.textContent = `${mcCount(ch.subs)} subscriber${ch.subs === 1 ? "" : "s"}`; };
  const subs = cbEl("div", { class: "muted small" });
  subB.onclick = async () => { try { await mcSubscribe(m.owner, !ch.mine); ch.mine = !ch.mine; ch.subs += ch.mine ? 1 : -1; subPaint(); } catch (e) { hubErr(e); } };
  subPaint();
  const desc = cbEl("div", { class: "ec-desc" }, cbEl("b", { text: `${mcCount(m.views)} view${m.views == 1 ? "" : "s"} · ${new Date(m.created_at).toLocaleDateString([], { year: "numeric", month: "short", day: "numeric" })}` }), cbEl("div", { class: "ec-body", text: m.body || "No description." }));
  if (m.body.length > 240 || m.body.split("\n").length > 3) { desc.classList.add("short"); desc.append(cbEl("button", { class: "linklike", text: "Show more", onclick: e => { desc.classList.toggle("short"); e.target.textContent = desc.classList.contains("short") ? "Show more" : "Show less"; } })); }
  const ccount = cbEl("h3", { class: "ec-h", text: "Comments" });
  const comments = mcComments(m, n => { ccount.textContent = `${n} comment${n === 1 ? "" : "s"}`; }); cleanup.push(() => comments.cleanup?.());
  const left = cbEl("div", { class: "ec-watch" }, cbEl("div", { class: "ec-player" }, vid), cbEl("h1", { class: "ec-wtitle", text: m.title }),
    cbEl("div", { class: "ec-row" }, cbEl("a", { class: "ec-owner", href: "#ch=" + m.owner }, hubAvatar(m.owner, 40), cbEl("div", {}, cbEl("b", { text: hubWho(m.owner) }), subs)), m.owner === CB_USER.id ? null : subB, cbEl("div", { class: "grow" }),
      cbEl("div", { class: "ec-pill" }, likeB, disB), cbEl("button", { class: "btn ghost", html: cbIcon("share") + "<span>Share</span>", onclick: () => mcShare(m, "eyecandy.html") }),
      cbEl("button", { class: "btn ghost", html: cbIcon("plus") + "<span>Save</span>", onclick: async e => cbMenuAt(e.currentTarget, await mcSaveTo(m)) }),
      cbEl("button", { class: "icon-btn", title: "More", html: cbIcon("more"), onclick: e => menu(e.currentTarget, m) })),
    desc, ccount, comments);
  const next = await mcQ(feed().eq("visibility", "public").neq("id", m.id).order("created_at", { ascending: false }).limit(20)).catch(() => []);
  const same = next.filter(x => x.owner === m.owner), rest = next.filter(x => x.owner !== m.owner);
  await hubPeople(next.map(x => x.owner));
  const upnext = [...same, ...rest].slice(0, 14);
  const side = cbEl("div", { class: "ec-next" }, cbEl("div", { class: "ec-autoplay" }, cbEl("b", { text: "Up next" }), cbEl("div", { class: "grow" }), cbEl("label", { class: "muted small" }, cbEl("input", { type: "checkbox", checked: localStorage.getItem("ec-auto") !== "off", onchange: e => { try { localStorage.setItem("ec-auto", e.target.checked ? "on" : "off"); } catch { } } }), " Autoplay")),
    ...upnext.map(x => card(x, true)));
  vid.addEventListener("ended", () => { let on = true; try { on = localStorage.getItem("ec-auto") !== "off"; } catch { } if (on && upnext[0]) location.hash = "w=" + upnext[0].id; });
  main.classList.add("watching"); main.append(cbEl("div", { class: "ec-watchwrap" }, left, side));
}
async function channel(main, uid) {
  await hubPeople([uid]);
  UI.title.textContent = hubWho(uid);
  const [l, ch] = await Promise.all([mcQ(feed().eq("owner", uid).order("created_at", { ascending: false }).limit(100)), mcQ(sb.rpc("mc_channel", { p: uid })).catch(() => ({ subs: 0, mine: false }))]);
  const views = l.reduce((a, m) => a + Number(m.views), 0);
  const b = cbEl("button", { class: "btn " + (ch.mine ? "ghost" : "primary"), text: ch.mine ? "Subscribed" : "Subscribe", onclick: async () => { await mcSubscribe(uid, !ch.mine).then(render, hubErr); } });
  main.append(cbEl("div", { class: "ec-banner", style: { background: mcArt(uid) } }),
    cbEl("div", { class: "ec-chead" }, hubAvatar(uid, 72), cbEl("div", { class: "grow" }, cbEl("h2", { text: hubWho(uid) }), cbEl("div", { class: "muted small", text: `${mcCount(ch.subs)} subscribers · ${l.length} videos · ${mcCount(views)} views` })), uid === CB_USER.id ? cbEl("button", { class: "btn primary", text: "Upload", onclick: upload }) : b),
    grid(l, hubEmpty("video", "No videos", "This channel hasn't posted anything.")));
}
async function playlist(main, id) {
  const [p] = await mcQ(sb.from("mc_playlists").select("*").eq("id", id));
  if (!p) return main.append(hubEmpty("list", "Playlist not found", "It may be private."));
  UI.title.textContent = p.name;
  const l = p.items.length ? await mcQ(feed().in("id", p.items)) : [];
  const ordered = p.items.map(i => l.find(m => m.id === i)).filter(Boolean);
  await hubPeople(ordered.map(m => m.owner));
  const mine = p.owner === CB_USER.id;
  main.append(cbEl("div", { class: "ec-chead" }, cbEl("div", { class: "grow" }, cbEl("h2", { text: p.name }), cbEl("div", { class: "muted small", text: `${ordered.length} videos${p.public ? " · public" : ""}` })),
    ordered[0] ? cbEl("a", { class: "btn primary", href: "#w=" + ordered[0].id, html: cbIcon("play") + "<span>Play all</span>" }) : null,
    mine ? cbEl("button", { class: "btn ghost", text: "Delete playlist", onclick: async () => { if (await cbConfirm("Delete this playlist?", "The videos stay; only the list goes.", "Delete", true)) { await mcQ(sb.from("mc_playlists").delete().eq("id", p.id)).catch(hubErr); location.hash = "v=library"; } } }) : null),
    grid(ordered, hubEmpty("list", "Empty playlist", "Save videos here from their ⋯ menu.")));
}
async function upload() { const m = await mcUploadDialog("video"); if (m) location.hash = "w=" + m.id; }

(async () => {
  UI = await hubBoot("EyeCandy");
  UI.search = cbEl("input", { class: "field ec-search", type: "search", placeholder: "Search EyeCandy", onkeydown: e => { if (e.key === "Enter" && e.target.value.trim()) location.hash = "q=" + encodeURIComponent(e.target.value.trim()); } });
  UI.actions.append(UI.search, cbEl("button", { class: "btn primary", html: cbIcon("upload") + "<span>Upload</span>", onclick: upload }));
  addEventListener("hashchange", () => { document.title = "EyeCandy"; UI.view.parentElement?.scrollTo?.(0, 0); render(); });
  render();
})();
