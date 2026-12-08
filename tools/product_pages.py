#!/usr/bin/env python3
"""Writes one info page per product into the MercProjects.github.io checkout: <site>/<slug>/index.html.
product_pages.py [site dir]"""
import html, os, sys
SITE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "../../gh/MercProjects.github.io")
GH = "https://github.com"; QSR = f"{GH}/MercProjects/Quicksilver/releases/latest/download"; CBR = f"{GH}/cinnabr/cinnabr.github.io/releases/latest/download"
APR = f"{GH}/MercProjects/Mercury/releases/download/apps-1.0"; MR = f"{GH}/MercProjects/Mercury/releases/download/v1.0-beta"; MOB = f"{GH}/MercProjects/Mobile/releases/latest/download"
CB_APPS = ["docs", "sheets", "slides", "forms", "mail", "chat", "meet", "calendar", "contacts", "keep", "tasks", "classroom", "forums", "games", "play", "earcandy", "eyecandy"]
def pk(base, name, ver):
    return [(".deb (Debian, Ubuntu, Mint)", f"{base}/{name}_{ver}_all.deb"), ("Arch (.pkg.tar.zst)", f"{base}/{name}-{ver}-1-any.pkg.tar.zst")]

P = {}
P["mercury"] = dict(name="Mercury 1", icon="../assets/mercury-256.png", tag='"Trident", a desktop operating system',
  intro="Mercury is a whole operating system: its own shell (Trident), setup, installer, boot menu (Merloader) and kernel build (Hermes). It installs next to Windows or on a drive of its own, and it comes with Quicksilver, Cinnabar, Final Edit Ultimate, Metallitor and Mercury Assistant.",
  buttons=[("Download free", "#download", True), ("Buy a key", "../shop.html", False), ("Source", f"{GH}/MercProjects/Mercury", False)],
  features=[("Mercury Setup", "Puts Mercury on the drive you pick and nothing else. If an install fails it starts again on its own and says why."),
            ("Merloader", "The boot menu. Finds every system on the PC, works with keyboard and mouse, and falls back to Recovery after three failed boots."),
            ("Trident desktop", "Dock, notification center with action buttons, up to 9 virtual desktops, light and dark."),
            ("Mercury Assistant", "Answers questions about Mercury from its built-in guide, opens the right Settings page, and runs a local model when you have one."),
            ("Update notifications", "Mercury checks every 6 hours. Update now, or Later to hide the same updates for 3 days."),
            ("Bring your stuff over", "Moves files and apps from the old system; apps come from their real sources."),
            ("Windows apps", "Runs Windows programs in their own windows, without a virtual machine."),
            ("Excursion", "More memory than you have: \u00d72 your RAM on Home, \u00d75 on Pro, \u00d710 on Ultimate.")],
  guide=["Download Mercury below and join the two parts. Home is free; get a key from the shop if you want Pro or Ultimate.", "Run Mercury Setup and pick the drive Mercury goes on. Other drives aren't touched.",
         "Reboot. Merloader shows Mercury (Full OS), Mercury (text only) and any other system it found.", "Go through setup: language, Wi-Fi, account, key, and what to bring over.",
         "Stuck? Ask Mercury Assistant, or email main.doubleplay@gmail.com."],
  advanced=[("Editions and what each key gets", "EDITIONS"),
            ("Education editions", "<p>Pro. and Ult. For Education need a real US school district at checkout. On those PCs an APT hook refuses packages in the games section and known game launchers, Flathub's Game category is filtered out, and the Application Store says no to games and Steam.</p>"),
            ("Boot and recovery", "<p>Merloader is a UEFI program that draws its own menu on the GOP framebuffer and starts Hermes through its EFI stub. Before each boot it counts up a UEFI variable; Mercury clears it once it's up. Three unfinished boots in a row default to Recovery. Ctrl+R rotates the screen.</p>"),
            ("Herminical and Metal", '<p>The terminal speaks <a href="../herminical/">Herminical</a>, plain-words commands with <code>linux:</code> in front for Linux ones. Programs are written in <a href="../metal/">Metal</a>.</p>')],
  downloads=[("Mercury Setup for Windows", f"{MR}/MercurySetup-Windows.exe"), ("Mercury Setup for Mac", f"{MR}/MercurySetup-macOS.dmg"), ("Mercury Setup for Linux (.deb)", f"{MR}/MercurySetup-Linux.deb"),
             ("Image only, part 1 of 2", f"{MR}/mercury-1-trident-amd64.iso.part1"), ("Image only, part 2 of 2", f"{MR}/mercury-1-trident-amd64.iso.part2"), ("Checksum (SHA-256)", f"{MR}/mercury-1-trident-amd64.iso.sha256")],
  html_note='<p>Mercury is free: Home needs no key. Download Mercury Setup and open it. It downloads the 3.9 GB Mercury image for you, checks it against the published SHA-256, and puts Mercury on the drive you pick. Turn off Secure Boot in your firmware settings first: Mercury&#x27;s boot loader isn&#x27;t signed by Microsoft yet. Mercury is a public beta: back up anything important first.</p>'
            '<p>Want the image yourself? GitHub only allows 2 GB per file, so it comes in two parts. Download both into one folder and join them: on Windows, <code>copy /b mercury-1-trident-amd64.iso.part1 + mercury-1-trident-amd64.iso.part2 mercury-1-trident-amd64.iso</code>; on Mac or Linux, <code>cat mercury-1-trident-amd64.iso.part1 mercury-1-trident-amd64.iso.part2 &gt; mercury-1-trident-amd64.iso</code>. Mercury Setup finds an image in the same folder or in Downloads.</p>')
P["quicksilver"] = dict(name="Quicksilver 2.3", icon="../assets/quicksilver-256.png", tag="A fast, private web browser. In development since 2022.",
  intro="Quicksilver blocks ad and tracking hosts before they load, keeps tabs down the side where they fit, and opens web apps in windows of their own.",
  buttons=[("Windows", f"{QSR}/Quicksilver-Setup.exe", True), ("Mac", f"{QSR}/Quicksilver-macOS-AppleSilicon.dmg", False), ("Source", f"{GH}/MercProjects/Quicksilver", False)],
  features=[("Vertical tabs", "A sidebar of tabs you can hide."), ("Blocking built in", "Ad and tracking hosts never load. Nothing to install."),
            ("Private windows", "Their own storage, gone when the window closes."), ("Search your way", "Google, Bing, DuckDuckGo, Brave Search or Ecosia."),
            ("App windows", "Any site as its own window, without tabs or an address bar. Cinnabar's apps use this."),
            ("App links", "Links like roblox-studio-auth: ask before opening the app, and can remember your answer per site."),
            ("Chrome extensions", "Add extensions from the Chrome Web Store, or load your own, on every system. The puzzle button turns each one on or off."),
            ("Works with Claude", '<a href="https://github.com/MercProjects/Quicksilver-with-Claude">Quicksilver with Claude</a> lets Claude Code read pages, click and type in your tabs.'),
            ("Sync", "Bookmarks, settings, extensions and open tabs synced through your Cinnabar account."), ("Profiles", "Separate profiles with their own data.")],
  guide=["Download for your system below and install it.", "Pick a search engine on the welcome page.", "The + button opens a tab; private windows are in the menu.", "Sign in with Cinnabar to sync bookmarks, extensions, settings and open tabs."],
  advanced=[("Command line (Linux)", "<p><code>quicksilver URL</code> opens a tab, <code>--new-window</code>, <code>--private-window</code>, <code>--app NAME URL</code> opens a site as its own app window, <code>--profile NAME</code> uses a separate profile, <code>--version</code>.</p>"),
            ("Engine", "<p>On Linux and Mercury, Quicksilver runs on WebKitGTK 4.1 with GStreamer for media. On Windows and Mac it uses Chromium through Electron.</p>")],
  downloads=[("Windows installer", f"{QSR}/Quicksilver-Setup.exe"), ("Windows portable", f"{QSR}/Quicksilver-Windows-portable.zip"), ("Mac (Apple silicon)", f"{QSR}/Quicksilver-macOS-AppleSilicon.dmg"),
             ("Mac (Intel)", f"{QSR}/Quicksilver-macOS-Intel.dmg"), ("Linux (.tar.gz)", f"{QSR}/Quicksilver-Linux-x64.tar.gz")] + pk(QSR, "quicksilver", "2.3.0") +
            [("iPhone and iPad (.ipa)", f"{MOB}/Quicksilver-iOS.ipa"), ("Android (.apk)", f"{MOB}/Quicksilver-Android.apk")])
P["cinnabar"] = dict(name="Cinnabar", icon="../assets/mark.png", tag="The office suite, the classroom and the music, in the browser",
  intro="Docs, Sheets, Slides, Forms, Drive, Mail, Chat, Meet, Calendar, Contacts, Keep, Tasks, Classroom and Forums, signed in once. EarCandy and EyeCandy cover music and video.",
  buttons=[("Open Cinnabar", "https://cinnabr.github.io/", True), ("Windows", f"{CBR}/Cinnabar.exe", False), ("Mac", f"{CBR}/Cinnabar.dmg", False)],
  features=[("Docs, Sheets, Slides", "Write, calculate and present, with sharing."), ("Forms", "Surveys and quizzes with responses in one place."),
            ("Mail, Chat, Meet", "Email, messages and video calls."), ("Calendar, Contacts", "Your schedule and the people in it."),
            ("Keep, Tasks", "Notes and to-dos."), ("Classroom, Forums", "Classes, assignments and discussions."),
            ("EarCandy", 'Music. <a href="../earcandy/">More</a>'), ("EyeCandy", 'Videos. <a href="../eyecandy/">More</a>')],
  guide=["Open cinnabr.github.io and make an account.", "Pick an app from the hub.", "On Linux, install the cinnabar package for every app, or one cinnabar-<app> package for just that one.",
         "On phones, use the iPhone or Android app below."],
  advanced=[("Linux packages", "<p>Each app is its own package (<code>cinnabar-docs</code>, <code>cinnabar-mail</code> and so on) that opens the app in a Quicksilver app window. The <code>cinnabar</code> package installs all of them. They need <code>quicksilver</code>, which the package manager pulls in.</p>"),
            ("Every app, one by one", "CBAPPS")],
  downloads=[("Windows", f"{CBR}/Cinnabar.exe"), ("Mac", f"{CBR}/Cinnabar.dmg")] + pk(CBR, "cinnabar", "1.3.1") + [("iPhone (.ipa)", f"{MOB}/Cinnabar-iOS.ipa"), ("Android (.apk)", f"{MOB}/Cinnabar-Android.apk")])
for slug, nm, what in (("earcandy", "EarCandy", "Music: liked songs, playlists, artists."), ("eyecandy", "EyeCandy", "Videos: subscriptions, channels, your library.")):
    P[slug] = dict(name=nm, icon=f"https://cinnabr.github.io/assets/{slug}-192.png", tag=what, intro=f"{nm} is part of Cinnabar. {what} Use it on the web, or as an app on Windows, Mac and Linux.",
      buttons=[("Open on the web", f"https://cinnabr.github.io/{slug}/", True), ("Windows", f"{CBR}/{nm}.exe", False), ("Mac", f"{CBR}/{nm}.dmg", False)],
      features=[("Your library", "Everything you liked or saved, in one place."), ("Signed in with Cinnabar", "One account for every Cinnabar app."), ("Own window", "On the desktop it runs as its own app.")],
      guide=[f"Open {nm} on the web or install it.", "Sign in with your Cinnabar account.", "Like or save what you want to keep."],
      advanced=[], downloads=[("Windows", f"{CBR}/{nm}.exe"), ("Mac", f"{CBR}/{nm}.dmg")] + pk(CBR, f"cinnabar-{slug}", "1.3.1"))
P["final-edit"] = dict(name="Final Edit Ultimate", icon="../assets/finaledit-256.png", tag="The video editor",
  intro="A timeline video editor on the MLT engine. Free in every Mercury edition. On Windows, Mac and other Linux systems it's $10.",
  buttons=[("Buy a key ($10)", "../shop.html", True)],
  features=[("Timeline", "Three video tracks and two audio tracks, with snapping, waveforms and zoom."), ("Photos, video and music", "Drag files straight in. Photos can pan and zoom (Ken Burns)."),
            ("Edit", "Move, trim and split clips, crossfade between them, fade in and out."), ("Titles and colour", "Text with a box behind it, plain colour clips, and looks for each clip."),
            ("Picture in picture", "Size, position, rotation, opacity and mirroring for each clip."), ("Any shape", "16:9, 9:16 for TikTok and Shorts, 1:1, 4:5; 720p to 4K; 24 to 60 fps."),
            ("Safe", "Undo anything, autosave every minute, and recovery after a crash."), ("Export", "MP4 (H.264), ProRes, WebM, GIF, MP3 or a still frame.")],
  guide=["On Mercury, open Final Edit Ultimate from the apps. Elsewhere, install it and paste your key when it asks.", "Drop your videos, photos and music into the media bin.",
         "Drag them onto the timeline, trim the ends, press S to split where you want a cut.", "Add a title, resize clips and set colour and volume in the Inspector.", "Export."],
  advanced=[("Licence", "<p>Outside Mercury, the key is checked once online and tied to that computer. On Mercury it never asks.</p>"),
            ("Linux packages", "<p>Needs Python 3, GTK 3 and MLT 7 with its Python bindings (<code>python3-mlt</code> on Debian and Ubuntu, <code>mlt</code> on Arch).</p>")],
  downloads=[("Windows (.zip)", f"{APR}/FinalEditUltimate-Windows.zip"), ("Mac (Apple silicon)", f"{APR}/FinalEditUltimate-macOS-AppleSilicon.dmg"), ("Mac (Intel)", f"{APR}/FinalEditUltimate-macOS-Intel.dmg")] + pk(APR, "final-edit-ultimate", "1.1.1"), note="Windows: unzip and run the .exe inside. Mac: open the .dmg and drag the app to Applications. The first time, macOS says it can't check the app: open System Settings > Privacy & Security, click Open Anyway, then open the app again.")
P["metallitor"] = dict(name="Metallitor", icon="../assets/mercury-256.png", tag="The code editor and IDE. Free.",
  intro="Metallitor opens a folder and gets out of the way: tabs, highlighting for most languages, search across the project, and Run (F5) into a real terminal.",
  buttons=[("Source", f"{GH}/MercProjects/Mercury", False)],
  features=[("Project folder", "Files on the left, tabs on the right."), ("Highlighting", "Most languages, Metal included."), ("Find", "Find and replace, find in project, quick open."),
            ("Run (F5)", "Runs the file in a real terminal."), ("Git", "Shows what changed."), ("Language servers", "Python, C and C++ hints when pylsp and clangd are installed.")],
  guide=["Install Metallitor (it comes with Mercury).", "metallitor FOLDER, or open a folder from the app.", "Ctrl+P to open a file by name, Ctrl+Shift+F to search the project.", "F5 to run."],
  advanced=[("Linux packages", "<p>Needs Python 3, GTK 3, GtkSourceView 4 and VTE 2.91. Install <code>python3-pylsp</code> and <code>clangd</code> for code hints.</p>")],
  downloads=[("Windows (.zip)", f"{APR}/Metallitor-Windows.zip"), ("Mac (Apple silicon)", f"{APR}/Metallitor-macOS-AppleSilicon.dmg"), ("Mac (Intel)", f"{APR}/Metallitor-macOS-Intel.dmg")] + pk(APR, "metallitor", "1.0.3"), note="Windows: unzip and run the .exe inside. Mac: open the .dmg and drag the app to Applications. The first time, macOS says it can't check the app: open System Settings > Privacy & Security, click Open Anyway, then open the app again.")
P["metal"] = dict(name="Metal", icon="../assets/mercury-256.png", tag="Mercury's programming language",
  intro="Metal reads like plain words: one statement per line, every block ends with end, and errors are written in plain English. It covers what people use HTML, JavaScript, Node.js, C, C#, and Java for.",
  buttons=[("Source", f"{GH}/MercProjects/Mercury", False)],
  features=[("Plain words", "let, if ... then ... end, for each x in list do ... end."), ("Types when you want them", "let age as number = 36"), ("Classes", "class Dog, has name, function speak()"),
            ("Errors in English", "try ... catch problem ... end, fail \"something went wrong\""), ("Modules", 'use "helpers.metal"'), ("Web pages", 'page "Hello" opens a page as an app window.')],
  guide=["Install the metal package (it comes with Mercury).", "Make hello.metal with: print \"Hello\"", "metal hello.metal runs it. metal check hello.metal finds mistakes without running.", "metal build hello.metal makes something you can share."],
  advanced=[("A longer example", '<pre>let name = "Ada"\nlet pet = {"name": "Rex"}\nfunction add(a, b) return a + b end\nclass Dog\n    has name, sound = "woof"\n    function speak() print my name + " says " + my sound end\nend\nlet rex = new Dog("Rex")\nrex.speak()</pre>')],
  downloads=pk(APR, "metal", "1.0.2"))
P["herminical"] = dict(name="Herminical", icon="../assets/mercury-256.png", tag="The language of Mercury's terminal",
  intro="Herminical is what you type in hCommander, Mercury's terminal. Commands are plain words, and anything that isn't a statement runs as a command. Linux commands still work with linux: in front.",
  buttons=[("Mercury", "../mercury/", True)],
  features=[("Plain commands", "show files, then use the result like any value."), ("Variables", 'set name to "Ada", let total = 2 + 3 * 4'), ("Blocks", "if ... then ... end, while ... do ... end"),
            ("tldr and help", "help, or tldr COMMAND for a short how-to."), ("Linux when you need it", "linux: ls -la")],
  guide=["Open hCommander on Mercury.", "Type help.", "Try: for each f in (show files) do print f end"], advanced=[], downloads=[], note="Herminical comes with Mercury.")

EDITIONS = open(os.path.join(SITE, "index.html")).read()
a = EDITIONS.index('<div class="sub">Tiers</div>'); b = EDITIONS.index('</details>', a); EDITIONS = EDITIONS[a:b]
NAV = [("mercury", "Mercury"), ("quicksilver", "Quicksilver"), ("cinnabar", "Cinnabar"), ("final-edit", "Final Edit"), ("metallitor", "Metallitor"), ("metal", "Metal"), ("herminical", "Herminical"), ("earcandy", "EarCandy"), ("eyecandy", "EyeCandy")]
e = html.escape

def page(slug, p):
    nav = "".join(f'<a href="../{s}/"{" aria-current=\"page\"" if s == slug else ""}>{n}</a>' for s, n in NAV)
    btns = "".join(f'<a class="btn{" solid" if solid else ""}" href="{u}">{e(t)}</a>' for t, u, solid in p["buttons"])
    feats = "".join(f'<div class="app"><b>{e(t)}</b><span>{d}</span></div>' for t, d in p["features"])
    guide = "".join(f"<li>{e(g)}</li>" for g in p["guide"])
    adv = ""
    for t, body in p["advanced"]:
        if body == "EDITIONS": body = EDITIONS.replace('href="shop.html"', 'href="../shop.html"')
        if body == "CBAPPS": body = "<ul>" + "".join(f"<li><code>cinnabar-{a}</code>: <a href=\"{pk(CBR, 'cinnabar-' + a, '1.3.1')[0][1]}\">.deb</a> · <a href=\"{pk(CBR, 'cinnabar-' + a, '1.3.1')[1][1]}\">Arch</a></li>" for a in CB_APPS) + "</ul>"
        adv += f'<details class="more"><summary>{e(t)}</summary>{body}</details>'
    dl = "".join(f'<a class="btn" href="{u}">{e(t)}</a>' for t, u in p["downloads"])
    note = (f'<p class="fine">{e(p["note"])}</p>' if p.get("note") else "") + p.get("html_note", "")
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(p["name"])} · Mercury Project</title>
<meta name="description" content="{e(p["tag"])}">
<link rel="icon" href="../assets/mercury-project-128.png?v=2">
<script src="../assets/site.js"></script>
<link rel="stylesheet" href="../assets/style.css?v=9">
<link rel="stylesheet" href="../assets/product.css?v=2">
</head>
<body class="product">
<header class="pbar glass"><a class="brand" href="../"><img src="../assets/mercury-project-128.png?v=2" alt="">Mercury Project</a><nav>{nav}</nav><a class="btn solid" href="../shop.html">Shop</a></header>
<main class="pmain">
  <section class="glass pcard hero">
    <div class="head"><img src="{p["icon"]}" alt=""><h1>{e(p["name"])}<span class="beta">Public beta</span><small>{e(p["tag"])}</small></h1></div>
    <p>{e(p["intro"])}</p>
    <div class="btns">{btns}</div>
  </section>
  <section class="glass pcard"><h2>Features</h2><div class="apps">{feats}</div></section>
  <section class="glass pcard"><h2>Start guide</h2><ol class="guide">{guide}</ol></section>
  {f'<section class="glass pcard"><h2>Advanced details</h2>{adv}</section>' if adv else ""}
  {f'<section class="glass pcard" id="download"><h2>Download</h2><div class="btns">{dl}</div>{note}</section>' if dl or note else ""}
</main>
<footer class="pfoot">Questions: <a href="mailto:main.doubleplay@gmail.com">main.doubleplay@gmail.com</a> · <a href="../">Mercury Project</a> · <a href="https://metallworks.github.io/">Metalworks</a></footer>
</body>
</html>
'''

for slug, p in P.items():
    os.makedirs(os.path.join(SITE, slug), exist_ok=True)
    open(os.path.join(SITE, slug, "index.html"), "w").write(page(slug, p))
print(len(P), "pages")
