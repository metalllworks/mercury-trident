/* EarCandy's catalog and full-song playback.
   Catalog: Deezer's public API (charts, search, artists, albums), read through JSONP because it sends no CORS headers.
   Playback: the song's YouTube Music upload, found through Piped and played in YouTube's own embedded player.
   Matches are shared in ea_yt so each song is looked up once. Deezer's 30-second preview is the fallback. */
"use strict";
const DZ = (path, params = {}) => new Promise((ok, bad) => {
  const cb = "dz" + Math.random().toString(36).slice(2), s = document.createElement("script"), u = new URL("https://api.deezer.com/" + path);
  for (const [k, v] of Object.entries(params)) u.searchParams.set(k, v);
  u.searchParams.set("output", "jsonp"); u.searchParams.set("callback", cb);
  const done = () => { delete window[cb]; s.remove(); clearTimeout(t); };
  const t = setTimeout(() => { done(); bad(new Error("The music catalog didn't answer.")); }, 12000);
  window[cb] = d => { done(); d?.error ? bad(new Error(d.error.message || "The music catalog returned an error.")) : ok(d); };
  s.onerror = () => { done(); bad(new Error("The music catalog couldn't be reached.")); };
  s.src = u.href; document.head.append(s);
});
const dzTrack = (d, al) => {
  const a = d.album || al || {};
  return { id: "dz" + d.id, dz: d.id, kind: "track", title: d.title_short || d.title, artist: d.artist?.name || "", artistId: d.artist?.id,
    album: a.title || "", albumId: a.id, cover: a.cover_xl || a.cover_big || a.cover_medium || "", duration: d.duration, preview: d.preview || "", explicit: !!d.explicit_lyrics, rank: d.rank };
};
const dzAlbum = a => ({ id: a.id, title: a.title, artist: a.artist?.name || "", artistId: a.artist?.id, cover: a.cover_xl || a.cover_big || a.cover_medium, year: (a.release_date || "").slice(0, 4), type: a.record_type });
const dzArtist = a => ({ id: a.id, name: a.name, picture: a.picture_xl || a.picture_big || a.picture_medium, fans: a.nb_fan });
const Music = {
  chart: () => DZ("chart/0", { limit: 50 }).then(d => ({ tracks: d.tracks.data.map(t => dzTrack(t)), albums: d.albums.data.map(dzAlbum), artists: d.artists.data.map(dzArtist) })),
  search: q => Promise.all([DZ("search", { q, limit: 40 }), DZ("search/artist", { q, limit: 8 }), DZ("search/album", { q, limit: 12 })])
    .then(([t, a, al]) => ({ tracks: t.data.map(x => dzTrack(x)), artists: a.data.map(dzArtist), albums: al.data.map(dzAlbum) })),
  artist: id => Promise.all([DZ("artist/" + id), DZ(`artist/${id}/top`, { limit: 20 }), DZ(`artist/${id}/albums`, { limit: 50 }), DZ(`artist/${id}/related`, { limit: 10 })])
    .then(([a, top, al, rel]) => ({ artist: dzArtist(a), tracks: top.data.map(x => dzTrack(x)), albums: al.data.map(x => dzAlbum({ ...x, artist: a })), related: rel.data.map(dzArtist) })),
  album: id => DZ("album/" + id).then(a => ({ album: { ...dzAlbum(a), label: a.label, genres: (a.genres?.data || []).map(g => g.name) }, tracks: a.tracks.data.map(t => dzTrack(t, a)) })),
  genres: () => DZ("genre").then(d => d.data.filter(g => g.id)),
  genre: id => DZ(`chart/${id}/tracks`, { limit: 50 }).then(d => d.data.map(t => dzTrack(t))),
};

/* Finding the full song */
const PIPED = ["https://api.piped.private.coffee", "https://pipedapi.kavin.rocks", "https://pipedapi.adminforge.de", "https://pipedapi.leptons.xyz"];
const norm = s => (s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/\(.*?\)|\[.*?\]|feat\..*$/g, "").replace(/[^a-z0-9]+/g, " ").trim();
async function ytCandidates(t) {
  const hit = await sb.from("ea_yt").select("yt").eq("dz", t.dz).maybeSingle().then(r => r.data?.yt, () => null);
  if (hit) return { ids: [hit], cached: true };
  const q = `${t.artist} ${t.title}`, want = norm(t.title);
  for (const base of PIPED) {
    try {
      const r = await fetch(`${base}/search?q=${encodeURIComponent(q)}&filter=music_songs`, { signal: AbortSignal.timeout(7000) });
      if (!r.ok) continue;
      const items = ((await r.json()).items || []).filter(i => /^\/watch\?v=[\w-]{11}/.test(i.url || ""));
      const scored = items.map(i => {
        let s = 0; const nt = norm(i.title);
        if (nt === want) s += 3; else if (nt.includes(want) || want.includes(nt)) s += 2;
        if (norm(i.uploaderName).includes(norm(t.artist).split(" ")[0])) s += 2;
        if (t.duration && i.duration > 0) s += Math.abs(i.duration - t.duration) <= 6 ? 3 : Math.abs(i.duration - t.duration) <= 20 ? 1 : -3;
        return { id: i.url.slice(9, 20), s };
      }).filter(x => x.s > 0).sort((a, b) => b.s - a.s);
      if (scored.length) return { ids: scored.slice(0, 4).map(x => x.id), cached: false };
    } catch { }
  }
  return { ids: [], cached: false };
}

/* YouTube's player behind the same small interface as an <audio> element */
let ytReady;
const ytApi = () => ytReady ||= new Promise((ok, bad) => {
  if (window.YT?.Player) return ok();
  window.onYouTubeIframeAPIReady = ok;
  const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api"; s.onerror = () => { ytReady = null; bad(new Error("YouTube couldn't be reached.")); }; document.head.append(s);
});
class YTAudio extends EventTarget {
  constructor(host) { super(); this.host = host; this.player = null; this.ids = []; this.paused = true; this._vol = 1; this._muted = false; this.src = ""; this.timer = 0; this.track = null; }
  fire(n) { this.dispatchEvent(new Event(n)); }
  async load(track, ids, go) {
    this.track = track; this.ids = ids.slice(); this.src = ids[0]; this.go = go; this.playedOk = false;
    await ytApi();
    if (!this.player) {
      const el = document.createElement("div"); this.host.append(el);
      await new Promise(ok => {
        this.player = new YT.Player(el, { width: "100%", height: "100%", videoId: this.ids[0],
          playerVars: { autoplay: go ? 1 : 0, playsinline: 1, rel: 0, modestbranding: 1, controls: 0, disablekb: 1, iv_load_policy: 3 },
          events: { onReady: ok, onStateChange: e => this.state(e.data), onError: e => this.err(e.data) } });
      });
      this.player.setVolume(Math.round(this._vol * 100)); if (this._muted) this.player.mute();
      if (go) this.player.playVideo();
    } else go ? this.player.loadVideoById(this.ids[0]) : this.player.cueVideoById(this.ids[0]);
  }
  state(s) {
    if (s === YT.PlayerState.PLAYING) {
      this.paused = false; this.fire("play"); this.fire("loadedmetadata");
      if (!this.playedOk) { this.playedOk = true; this.fire("found"); }
      clearInterval(this.timer); this.timer = setInterval(() => this.fire("timeupdate"), 400);
    } else if (s === YT.PlayerState.PAUSED || s === YT.PlayerState.CUED) { this.paused = true; clearInterval(this.timer); this.fire("pause"); }
    else if (s === YT.PlayerState.ENDED) { this.paused = true; clearInterval(this.timer); this.fire("pause"); this.fire("ended"); }
  }
  err(code) {
    this.ids.shift();
    if (this.ids.length) { this.src = this.ids[0]; this.player.loadVideoById(this.ids[0]); return; }
    this.paused = true; this.fire("error");
  }
  get currentTime() { return this.player?.getCurrentTime?.() || 0; }
  set currentTime(v) { this.player?.seekTo(v, true); this.fire("timeupdate"); }
  get duration() { return this.player?.getDuration?.() || 0; }
  get volume() { return this._vol; }
  set volume(v) { this._vol = v; this.player?.setVolume(Math.round(v * 100)); }
  get muted() { return this._muted; }
  set muted(v) { this._muted = v; this.player && (v ? this.player.mute() : this.player.unMute()); }
  play() { this.player?.playVideo(); return Promise.resolve(); }
  pause() { this.player?.pauseVideo(); }
  stop() { clearInterval(this.timer); if (this.player && !this.paused) this.player.stopVideo(); this.paused = true; this.src = ""; }
}
