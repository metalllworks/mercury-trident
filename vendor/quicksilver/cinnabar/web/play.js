/* Play: class games in the Cinnabar shell. games/play/index.html is a build of the games app. */
"use strict";
const CE_SKIN = `@font-face { font-family: "Mercury Sans"; src: url("../../fonts/mercurysans.otf") format("opentype"); font-weight: 100 900; font-display: swap; }
aside[class*="w-[240px]"], div.sticky.top-0[class*="lg:hidden"], div.fixed.inset-0.bg-black[aria-hidden] { display: none !important; }
:root { --color-ink: transparent; --color-panel: rgba(34, 22, 19, .72); --color-panel-2: rgba(46, 30, 26, .8); --color-line: #cdb3aa; --color-muted: #a99893;
  --color-cs: #e2361f; --color-cs-bright: #f0502f; --color-cs-soft: #ff9b7e; --color-cs-deep: #8e1407; }
html, body, #root { background: transparent !important; }`;
/* The games app still has its own home, class, chat, profile and question-set pages. Cinnabar has its own versions
   (Classroom, Chat, Settings, Forms quizzes, which db/play.sql turns into question sets), so those routes go there. */
async function playElsewhere(hash) {
  const p = hash.replace(/^#/, "").split("?")[0] || "/";
  if (p === "/" || p === "/classes" || p === "/classwork" || p === "/scheduled") return "classroom.html";
  let m = p.match(/^\/classes\/([\w-]+)/);
  if (m) { const c = (await sb.from("cr_classes").select("id").eq("play_class", m[1]).maybeSingle()).data; return c ? `classroom.html#c=${c.id}&t=games` : "classroom.html"; }
  if ((m = p.match(/^\/sets\/([\w-]+)/))) { const s = (await sb.from("ce_question_sets").select("form_id").eq("id", m[1]).maybeSingle()).data; return s?.form_id ? `forms.html#edit=${s.form_id}` : "forms.html"; }
  if (p === "/sets") return "forms.html";
  if (p.startsWith("/chat")) return "chat.html";
  if (/^\/(login|signup|forgot-password|reset-password)$/.test(p)) return "index.html";
  if (/^\/(assignments\/|settings$|profile$|help$)/.test(p)) return "classroom.html";
  return null;
}
(async () => {
  { const to = await playElsewhere(location.hash).catch(() => null); if (to) return location.replace(to); }
  const UI = await hubBoot("Play");
  UI.main.classList.add("full");
  const path = /^#\/[\w/?=&.-]*$/.test(location.hash) ? location.hash : "#/";   // deep links: play.html#/classes/<id>
  const f = cbEl("iframe", { class: "play-frame", src: "games/play/index.html" + path, title: "Play", allow: "fullscreen; clipboard-write; autoplay" });
  UI.view.replaceWith(f);
  const name = () => { UI.title.textContent = document.querySelector(".hub-side a.on span")?.textContent || "Play"; };
  name();
  // keep the address in step, so a reload lands on the same game page
  f.addEventListener("load", () => {
    try {
      // the Cinnabar sidebar replaces the games app navigation
      f.contentDocument.head.append(Object.assign(f.contentDocument.createElement("style"), { textContent: CE_SKIN }));
      f.contentWindow.addEventListener("hashchange", async () => {
        const h = f.contentWindow.location.hash, to = await playElsewhere(h).catch(() => null);
        if (to) return location.assign(to);   // e.g. ending a live game lands on the class page: open the class in Classroom
        history.replaceState(null, "", "#" + h.slice(1)); hubMark(); name(); });
    } catch {}
  });
  addEventListener("hashchange", () => { try { if (f.contentWindow.location.hash !== location.hash) f.contentWindow.location.hash = location.hash; } catch {} hubMark(); name(); });
})();
