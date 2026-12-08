/* Shared by EyeCandy and EarCandy: uploads to the "media" bucket, likes, comments, subscriptions and playlists (db/media.sql). */
"use strict";
const MC_MAX = 50 * 1024 * 1024;
const mcQ = async p => { const { data, error } = await p; if (error) throw new Error(error.message); return data; };
const mcURL = path => path ? sb.storage.from("media").getPublicUrl(path).data.publicUrl : null;
const mcAgo = iso => { const s = (Date.now() - new Date(iso)) / 1000; for (const [n, u] of [[31536000, "year"], [2592000, "month"], [604800, "week"], [86400, "day"], [3600, "hour"], [60, "minute"]]) if (s >= n) { const k = Math.floor(s / n); return `${k} ${u}${k > 1 ? "s" : ""} ago`; } return "just now"; };
const mcTime = s => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const mcCount = n => n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "K" : String(n || 0);
/* A gradient picked from the title, for tracks and videos without a picture */
function mcArt(seed) { let h = 0; for (const c of String(seed)) h = (h * 31 + c.charCodeAt(0)) >>> 0; const a = h % 360; return `linear-gradient(135deg, hsl(${a} 70% 45%), hsl(${(a + 50) % 360} 75% 25%))`; }

async function mcUpload(file, kinds) {
  if (!file) throw new Error("No file chosen.");
  if (!kinds.some(k => file.type.startsWith(k))) throw new Error("That kind of file isn't supported here.");
  if (file.size > MC_MAX) throw new Error(`Files must be under 50 MB (this one is ${(file.size / 1048576).toFixed(0)} MB).`);
  const ext = (file.name.split(".").pop() || "bin").toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 5) || "bin";
  const path = `${CB_USER.id}/${crypto.randomUUID()}.${ext}`;
  const { error } = await sb.storage.from("media").upload(path, file, { contentType: file.type, upsert: false });
  if (error) throw new Error(/row-level security/.test(error.message) ? "Your upload space is full (250 MB). Delete something first." : error.message);
  return path;
}
const mcRemoveFiles = paths => sb.storage.from("media").remove(paths.filter(Boolean)).catch(() => 0);
/* Duration (and, for video, a still from 10% in) of a local file, without uploading it */
function mcProbe(file, video) {
  return new Promise(res => {
    const el = document.createElement(video ? "video" : "audio"), url = URL.createObjectURL(file); let done = false;
    const end = v => { if (!done) { done = true; URL.revokeObjectURL(url); res(v); } };
    el.preload = "metadata"; el.muted = true; el.src = url;
    el.onerror = () => end({ duration: null, still: null });
    el.onloadedmetadata = () => { if (!video) return end({ duration: el.duration, still: null }); el.currentTime = Math.min(el.duration * .1, 5) || 0.1; };
    el.onseeked = () => {
      const c = document.createElement("canvas"), w = 640, h = Math.round(640 * (el.videoHeight || 360) / (el.videoWidth || 640));
      c.width = w; c.height = Math.min(h, 640); c.getContext("2d").drawImage(el, 0, 0, c.width, c.height);
      c.toBlob(b => end({ duration: el.duration, still: b && new File([b], "still.jpg", { type: "image/jpeg" }) }), "image/jpeg", .82);
    };
    setTimeout(() => end({ duration: el.duration || null, still: null }), 15000);
  });
}
async function mcStats(ids) {
  if (!ids.length) return {};
  const rows = await mcQ(sb.rpc("mc_stats", { p_ids: ids })).catch(() => []);
  return Object.fromEntries(rows.map(r => [r.id, r]));
}
async function mcVote(id, cur, v) {
  if (cur === v) await mcQ(sb.from("mc_votes").delete().eq("media_id", id).eq("user_id", CB_USER.id));
  else await mcQ(sb.from("mc_votes").upsert({ media_id: id, user_id: CB_USER.id, v }));
}
async function mcSubscribe(channel, on) {
  if (on) await mcQ(sb.from("mc_subs").insert({ channel }));
  else await mcQ(sb.from("mc_subs").delete().eq("channel", channel).eq("subscriber", CB_USER.id));
}
async function mcReport(m) {
  const why = await cbPrompt("Report “" + m.title + "”", "", "What's wrong with it? A Cinnabar admin will look.");
  if (why == null) return;
  await mcQ(sb.from("mc_reports").insert({ media_id: m.id, reason: why.slice(0, 500) })).then(() => cbToast("Reported. Thanks."), e => cbToast(/duplicate/.test(e.message) ? "You already reported it." : e.message));
}
/* Add to a playlist of the same kind, or make a new one */
async function mcSaveTo(m) {
  const lists = await mcQ(sb.from("mc_playlists").select("*").eq("owner", CB_USER.id).eq("kind", m.kind).order("updated_at", { ascending: false })).catch(() => []);
  const add = async p => { if (p.items.includes(m.id)) return cbToast(`Already in ${p.name}`); await mcQ(sb.from("mc_playlists").update({ items: [...p.items, m.id], updated_at: new Date().toISOString() }).eq("id", p.id)); cbToast(`Saved to ${p.name}`); };
  const items = lists.map(p => ({ label: p.name, icon: "list", run: () => add(p).catch(hubErr) }));
  items.push({ label: "New playlist…", icon: "plus", run: async () => { const n = await cbPrompt("New playlist", "", "Name"); if (!n) return; const [p] = await mcQ(sb.from("mc_playlists").insert({ kind: m.kind, name: n.slice(0, 80), items: [m.id] }).select()).catch(e => (hubErr(e), [])); if (p) cbToast(`Saved to ${p.name}`); } });
  return items;
}
/* Comment list with a box to add one; live when Realtime is there */
function mcComments(m, onCount) {
  const box = cbEl("div", { class: "mc-comments" }), list = cbEl("div");
  const inp = cbEl("textarea", { class: "field", rows: 1, placeholder: "Add a comment…", maxlength: 2000 });
  const send = cbEl("button", { class: "btn primary", text: "Comment", onclick: async () => { const b = inp.value.trim(); if (!b) return; send.disabled = true; await mcQ(sb.from("mc_comments").insert({ media_id: m.id, body: b })).then(() => { inp.value = ""; load(); }, hubErr); send.disabled = false; } });
  inp.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send.click(); });
  const load = async () => {
    const cs = await mcQ(sb.from("mc_comments").select("*").eq("media_id", m.id).order("created_at", { ascending: false }).limit(200)).catch(() => []);
    await hubPeople([CB_USER.id, ...cs.map(c => c.author)]); onCount?.(cs.length);
    const me = box.querySelector(".mc-cadd > .avatar"); if (me) me.replaceWith(hubAvatar(CB_USER.id, 32));
    list.replaceChildren(...cs.map(c => cbEl("div", { class: "mc-comment" }, hubAvatar(c.author, 32),
      cbEl("div", { class: "grow" }, cbEl("div", {}, cbEl("b", { text: hubWho(c.author) }), cbEl("span", { class: "muted small", text: "  " + mcAgo(c.created_at) })), cbEl("div", { class: "mc-ctext", text: c.body })),
      c.author === CB_USER.id || m.owner === CB_USER.id ? cbEl("button", { class: "icon-btn", title: "Delete comment", html: cbIcon("trash"), onclick: async () => { await mcQ(sb.from("mc_comments").delete().eq("id", c.id)).catch(hubErr); load(); } }) : null)));
    if (!cs.length) list.append(cbEl("div", { class: "muted small", text: "No comments yet." }));
  };
  box.append(cbEl("div", { class: "mc-cadd" }, hubAvatar(CB_USER.id, 32), inp, send), list);
  load();
  try { const ch = sb.channel("mc-c-" + m.id).on("postgres_changes", { event: "*", schema: "public", table: "mc_comments", filter: "media_id=eq." + m.id }, load).subscribe(); box.cleanup = () => sb.removeChannel(ch); } catch { }
  return box;
}
/* The upload dialog both apps use. fields: extra hubForm-style inputs; returns the inserted row or null */
async function mcUploadDialog(kind) {
  const video = kind === "video";
  const file = await cbPickFile(video ? "video/mp4,video/webm,video/ogg,video/quicktime" : "audio/*");
  if (!file) return null;
  if (file.size > MC_MAX) { cbToast(`Files must be under 50 MB (this one is ${(file.size / 1048576).toFixed(0)} MB).`, 5000); return null; }
  const base = file.name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").slice(0, 120);
  let cover = null;
  const title = cbEl("input", { class: "field", value: base, maxlength: 120 });
  const body = cbEl("textarea", { class: "field", rows: 3, maxlength: 5000, placeholder: video ? "Tell viewers about your video" : "Notes, lyrics or credits" });
  const vis = cbEl("select", { class: "field" }, cbEl("option", { value: "public", text: "Public: anyone on Cinnabar" }), cbEl("option", { value: "unlisted", text: "Unlisted: only people with the link" }), cbEl("option", { value: "private", text: "Private: only you" }));
  const artist = cbEl("input", { class: "field", value: cbName(), maxlength: 80 }), album = cbEl("input", { class: "field", maxlength: 80 }), genre = cbEl("input", { class: "field", maxlength: 40, placeholder: "Pop, Lo-fi, Rock…" });
  const art = cbEl("div", { class: "mc-art lg", style: { background: mcArt(base) } });
  const pickCover = cbEl("button", { class: "btn ghost", html: cbIcon("image") + "<span>" + (video ? "Custom thumbnail" : "Cover art") + "</span>", type: "button", onclick: async () => { const f = await cbPickFile("image/png,image/jpeg,image/webp"); if (!f) return; if (f.size > 5 << 20) return cbToast("Pictures must be under 5 MB."); cover = f; art.style.background = `center/cover url(${URL.createObjectURL(f)})`; } });
  const L = (t, el) => cbEl("label", { class: "lbl" }, cbEl("span", { text: t }), el);
  const form = cbEl("div", { class: "mc-upform" }, cbEl("div", { class: "mc-upside" }, art, pickCover, cbEl("div", { class: "muted small", text: `${file.name} · ${file.size < 1048576 ? Math.ceil(file.size / 1024) + " KB" : (file.size / 1048576).toFixed(1) + " MB"}` })),
    cbEl("div", { class: "grow" }, L("Title", title), video ? null : L("Artist", artist), video ? null : L("Album", album), video ? null : L("Genre", genre), L(video ? "Description" : "Notes", body), L("Who can see it", vis)));
  const ok = await cbDialog(video ? "Upload a video" : "Upload a song", form, [{ label: "Cancel", result: false }, { label: "Upload", cls: "primary", value: () => title.value.trim() ? true : (cbToast("Give it a title."), undefined) }]);
  if (!ok) return null;
  cbToast("Uploading… keep this page open.", 120000);
  const paths = [];
  try {
    const probe = await mcProbe(file, video);
    const fp = await mcUpload(file, video ? ["video/"] : ["audio/"]); paths.push(fp);
    const still = cover || probe.still; let cp = null;
    if (still) { cp = await mcUpload(still, ["image/"]); paths.push(cp); }
    const row = { kind, title: title.value.trim(), body: body.value.trim(), file: fp, cover: cp, duration: probe.duration && isFinite(probe.duration) ? probe.duration : null, visibility: vis.value };
    if (!video) Object.assign(row, { artist: artist.value.trim(), album: album.value.trim(), genre: genre.value.trim() });
    const [m] = await mcQ(sb.from("mc_media").insert(row).select());
    cbToast(video ? "Your video is up." : "Your song is up.");
    return m;
  } catch (e) { mcRemoveFiles(paths); cbToast(e.message, 6000); return null; }
}
async function mcEdit(m) {
  const fields = [{ key: "title", label: "Title", value: m.title, required: true }, { key: "body", label: m.kind === "video" ? "Description" : "Notes", type: "textarea", value: m.body },
    ...(m.kind === "track" ? [{ key: "artist", label: "Artist", value: m.artist }, { key: "album", label: "Album", value: m.album }, { key: "genre", label: "Genre", value: m.genre }] : []),
    { key: "visibility", label: "Who can see it", type: "select", value: m.visibility, options: [["public", "Public"], ["unlisted", "Unlisted"], ["private", "Private"]] }];
  const v = await hubForm("Edit details", fields); if (!v) return false;
  for (const k in v) v[k] ??= "";
  await mcQ(sb.from("mc_media").update(v).eq("id", m.id)); Object.assign(m, v); cbToast("Saved"); return true;
}
async function mcDelete(m) {
  if (!(await cbConfirm(`Delete “${m.title}”?`, "It's removed for everyone, with its likes and comments.", "Delete", true))) return false;
  await mcQ(sb.from("mc_media").delete().eq("id", m.id)); mcRemoveFiles([m.file, m.cover]); cbToast("Deleted"); return true;
}
function mcShare(m, page) {
  const url = new URL(`${page}#${m.kind === "video" ? "w" : "t"}=${m.id}`, location.href).href;
  navigator.clipboard?.writeText(url).then(() => cbToast("Link copied"), () => cbPrompt("Link", url));
}
