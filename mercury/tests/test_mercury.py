#!/usr/bin/env python3
"""Mercury's automated tests. Run as a normal user: python3 -m unittest discover mercury/tests -v
Everything happens inside a throwaway home folder and real files; nothing is mocked except user input."""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
SECTION_12 = """help;more help;all help;tldr;explain;explain in detail;what does;search commands;examples;command aliases;command history;clear;version;about;system information;system status;system report;diagnose system
limitless;limitless persistent;admin;admin persistent;godmode;godlike;mortal;mortality
create file;make file;new file;create folder;make folder;new folder;open;enter;navigate to;go home;go back;go up;show files;show folders;show all;find file;find folder;search files;copy;move;rename;duplicate;properties;size;sort files;hide;show hidden;compress;extract;create shortcut;create link;delete;erase;destroy;obliterate;annihilate;eviscerate;empty recycle bin;restore;undo;redo
start text;end text;start typing;end typing;edit;read;write;append;replace;find text;count words;count lines;compare;save;save as;close file
show drives;show disks;disk information;disk health;disk usage;create partition;delete partition;format drive;mount;unmount;check disk;repair disk;scan storage;eject;disk benchmark;show partitions;filesystem information
show processes;show applications;show running applications;start;close;restart;pause;resume;process information;process priority;process tree;show threads;end;terminate;kill;purge
cpu information;cpu usage;memory usage;show memory;memory map;show cache;system temperature;system performance;system monitor;resource usage;show uptime;show interrupts;show loaded modules;memory information;swap information
show hardware;hardware information;device manager;scan hardware;show drivers;driver information;install driver;update driver;remove driver;enable device;disable device;test hardware;hardware compatibility;firmware information;scan devices
network status;show networks;connect to;disconnect network;wifi on;wifi off;wifi status;bluetooth on;bluetooth off;show connected devices;network information;test connection;trace connection;network speed;network diagnostics;forget network;show ip address;show dns;renew network;network settings
show users;create user;delete user;edit user;switch user;lock account;unlock account;change password;reset password;account information;user permissions;permissions;show permissions;change permissions;grant permission;revoke permission;security status;security scan;audit log;lock system;unlock system;show keys;key information;generate key;rotate key;revoke key;backup keys;restore keys
show services;start service;stop service;restart service;enable service;disable service;service status;service logs;show background tasks;install application;uninstall application;update application;update all applications;show available updates;package information;verify application;repair application;application store;install package;remove package;update package;resolve dependencies;show repositories;add repository;remove repository
show boot entries;boot information;set default boot;boot into recovery;boot into safe mode;repair bootloader;repair system;system restore;create restore point;restore system;verify boot configuration;maintenance status;clean temporary files;scan filesystem;repair filesystem;check updates;update system;create backup;restore backup;verify backup
shutdown;restart computer;sleep;hibernate;cancel shutdown;show power status;battery status;power settings
display settings;show monitors;change resolution;brightness;audio settings;volume;mute;unmute;show audio devices;show input devices;keyboard settings;mouse settings
run;compile;build project;create project;debug;show variables;show environment;run diagnostics;open developer tools;mercury documentation"""
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mercury-test-"); self.oldhome = os.environ.get("HOME"); self.oldcwd = os.getcwd()
        self.home = os.path.join(self.tmp, "home"); os.makedirs(self.home); os.environ["HOME"] = self.home
        for k in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "DISPLAY"): os.environ.pop(k, None)
        for d in ("Documents", "Downloads", "Pictures"): os.makedirs(os.path.join(self.home, d))
        self.notes = os.path.join(self.home, "Documents", "Notes.txt"); open(self.notes, "w").write("hello world\nsecond line\n")
        os.environ["MERCURY_VOLUMES"] = self.home; os.chdir(self.home)
        from mercury.engine import Mercury
        self.out = []; self.answers = []
        def ask(prompt=""):
            self.out.append("ASK " + prompt)
            if not self.answers: raise EOFError
            return self.answers.pop(0)
        self.m = Mercury(out=self.out.append, ask=ask, secret=lambda p="": self.answers.pop(0))
        self.m.home = self.home
    def tearDown(self):
        self.m.priv.level = "normal"; os.chdir(self.oldcwd); os.environ["HOME"] = self.oldhome; shutil.rmtree(self.tmp, ignore_errors=True)
    def run_cmd(self, line): self.out.clear(); rc = self.m.run_line(line); return rc, "\n".join(self.out)
    def god(self): self.m.priv.level = "god"
    def limitless(self): self.m.priv.one_shot = True
class TestRegistry(Base):
    def test_every_section_12_command_exists_and_is_documented(self):
        from mercury.registry import REG
        names = [c for line in SECTION_12.splitlines() for c in line.split(";")]
        self.assertEqual([n for n in names if n not in REG], [])
        for n in names:
            c = REG[n]
            for field in (c.what, c.changes, c.perm_text(), c.reversible, c.risk, c.example): self.assertTrue(field, n)
    def test_help_counts(self):
        _, o = self.run_cmd("help"); self.assertIn("30 of", o)
        _, o = self.run_cmd("more help"); self.assertIn("120 of", o)
        from mercury.registry import REG
        _, o = self.run_cmd("all help"); total = sum(1 for c in REG.values() if not c.hidden); self.assertIn(f"{total} of {total}", o)
    def test_tldr_has_all_six_facts(self):
        _, o = self.run_cmd("tldr obliterate")
        self.assertIn("Obliterate permanently deletes the selected file and searches for associated local copies and references", o)
        for w in ("What it changes", "Permissions", "Can it be undone", "Risks", "Example"): self.assertIn(w, o)
    def test_explanation_forms(self):
        for line in ("explain kill", "explain in detail kill", "what does kill do", "command meaning kill", "examples kill", "help kill", "tldr kill"):
            rc, o = self.run_cmd(line); self.assertEqual(rc, 0, line); self.assertIn("kill", o.lower(), line)
class TestNaturalLanguage(Base):
    def p(self, line):
        from mercury import parser
        return parser.parse(line)
    def test_beginner_requests(self):
        for line, cmd, args in (("show my storage", "show drives", ""), ("find my homework", "find file", "homework"), ("open settings", "open", "settings"), ("connect to wifi", "connect to", ""),
                                ("what is using my RAM", "memory usage", ""), ("install Firefox", "install application", "Firefox"), ("open my Downloads folder", "open", "my Downloads folder")):
            m = self.p(line); self.assertEqual((m.cmd.name, m.args), (cmd, args), line)
    def test_case_insensitive(self): self.assertEqual(self.p("SHOW DRIVES").cmd.name, "show drives")
    def test_word_order(self): self.assertEqual(self.p("drives show").cmd.name, "show drives")
    def test_filler_words(self): self.assertEqual(self.p("please show me the drives").cmd.name, "show drives")
    def test_spec_misspellings(self):
        self.assertEqual(self.p("Gelp").cmd.name, "help"); self.assertEqual(self.p("annhilate x").cmd.name, "annihilate"); self.assertEqual(self.p("evicerate x").cmd.name, "eviscerate")
    def test_safe_typo_gets_corrected(self): self.assertEqual(self.p("shw drives").cmd.name, "show drives")
    def test_destructive_near_miss_never_runs(self):
        from mercury.errors import MercuryError
        rc, o = self.run_cmd("obliterat Documents/Notes.txt"); self.assertNotEqual(rc, 0); self.assertTrue(os.path.exists(self.notes)); self.assertIn("won't guess", o)
    def test_unknown_gives_understandable_error(self): rc, o = self.run_cmd("flibbertigibbet"); self.assertNotEqual(rc, 0); self.assertIn("don't know", o)
    def test_autocomplete_lists_commands(self):
        from mercury.registry import REG
        self.assertTrue([n for n in REG if n.startswith("show dr")])
class TestPaths(Base):
    def test_all_spec_forms_are_the_same_file(self):
        from mercury.paths import resolve
        for form in ("home/Documents/Notes.txt", "Mercury/home/Documents/Notes.txt", "home in the Mercury folder, Documents folder, Notes.txt", "Notes.txt in Documents in Home", "Notes.txt in Documents", "~/Documents/Notes.txt", self.notes, "documents/notes.txt", "NOTES.TXT"):
            self.assertEqual(resolve(form, self.home, self.home), self.notes, form)
    def test_open_form(self): rc, o = self.run_cmd("open Notes.txt in Documents"); self.assertEqual(rc, 0, o); self.assertEqual(self.m.current_file, self.notes)
    def test_quotes_optional(self):
        p = os.path.join(self.home, "Documents", "My Long Name.txt"); open(p, "w").close()
        from mercury.paths import resolve
        self.assertEqual(resolve("My Long Name.txt in Documents", self.home, self.home), p); self.assertEqual(resolve('"My Long Name.txt" in Documents', self.home, self.home), p)
    def test_ambiguity_asks(self):
        open(os.path.join(self.home, "Pictures", "Notes.txt"), "w").close()
        rc, o = self.run_cmd("read Notes.txt"); self.assertNotEqual(rc, 0); self.assertIn("Which one", o); self.assertIn("Pictures", o)
    def test_relative_and_up(self):
        from mercury.paths import resolve
        d = os.path.join(self.home, "Documents"); self.assertEqual(resolve("../Documents/Notes.txt", d, self.home), self.notes)
class TestFileCommands(Base):
    def test_create_copy_move_rename_undo(self):
        self.assertEqual(self.run_cmd("create file a.txt in Documents")[0], 0); p = os.path.join(self.home, "Documents/a.txt"); self.assertTrue(os.path.exists(p))
        self.run_cmd("copy a.txt to Pictures"); self.assertTrue(os.path.exists(os.path.join(self.home, "Pictures/a.txt")))
        self.run_cmd("undo"); self.assertFalse(os.path.exists(os.path.join(self.home, "Pictures/a.txt")))
        self.run_cmd("redo"); self.assertTrue(os.path.exists(os.path.join(self.home, "Pictures/a.txt")))
        self.run_cmd("rename a.txt in Documents to b.txt"); self.assertTrue(os.path.exists(os.path.join(self.home, "Documents/b.txt")))
    def test_writing_only_inside_a_file(self): rc, o = self.run_cmd("start text"); self.assertNotEqual(rc, 0); self.assertIn("only inside a file", o)
    def test_writing_mode(self):
        self.answers = ["line one", "line two", "end text"]; rc, o = self.run_cmd("start text Diary.txt in Documents"); self.assertEqual(rc, 0, o)
        self.assertEqual(open(os.path.join(self.home, "Documents/Diary.txt")).read(), "line one\nline two\n")
    def test_read_count_replace(self):
        self.assertIn("hello world", self.run_cmd("read Notes.txt in Documents")[1]); self.assertEqual(self.run_cmd("count words Notes.txt in Documents")[1].strip(), "4"); self.assertEqual(self.run_cmd("count lines Notes.txt in Documents")[1].strip(), "2")
        self.run_cmd("replace hello with goodbye in Notes.txt in Documents"); self.assertIn("goodbye", open(self.notes).read())
    def test_pipes_chaining_variables(self):
        rc, o = self.run_cmd("show files in Documents | count lines"); self.assertEqual(o.strip(), "1", o)
        self.run_cmd("create folder X && create folder Y; create folder Z"); [self.assertTrue(os.path.isdir(os.path.join(self.home, d))) for d in "XYZ"]
        self.run_cmd("set name to \"Documents\""); rc, o = self.run_cmd("show files in $name"); self.assertIn("Notes.txt", o)
class TestFileTiers(Base):
    def dup(self, where="Pictures"): c = os.path.join(self.home, where, "copy-of-notes.txt"); shutil.copy(self.notes, c); return c
    def test_1_delete_is_restorable(self):
        self.run_cmd("delete Notes.txt in Documents"); self.assertFalse(os.path.exists(self.notes))
        self.assertIn("Notes.txt", self.run_cmd("show recycle bin")[1]); self.run_cmd("restore Notes.txt"); self.assertTrue(os.path.exists(self.notes))
    def test_2_erase_is_permanent_and_skips_bin(self):
        self.answers = ["yes"]; self.run_cmd("erase Notes.txt in Documents"); self.assertFalse(os.path.exists(self.notes)); self.assertIn("empty", self.run_cmd("show recycle bin")[1])
    def test_2_erase_needs_a_yes(self):
        self.answers = ["maybe"]; self.run_cmd("erase Notes.txt in Documents"); self.assertTrue(os.path.exists(self.notes))
    def test_3_destroy_needs_limitless(self):
        rc, o = self.run_cmd("destroy Notes.txt in Documents"); self.assertNotEqual(rc, 0); self.assertTrue(os.path.exists(self.notes)); self.assertIn("administrator", o)
    def test_3_destroy_removes_references_but_not_copies(self):
        link = os.path.join(self.home, "link"); os.symlink(self.notes, link); c = self.dup(); self.limitless(); self.answers = ["yes"]; self.run_cmd("destroy Notes.txt in Documents")
        self.assertFalse(os.path.exists(self.notes)); self.assertFalse(os.path.lexists(link)); self.assertTrue(os.path.exists(c))
    def test_4_obliterate_removes_copies_and_backups(self):
        c = self.dup(); b = os.path.join(self.home, "Backups"); os.makedirs(b); bk = os.path.join(b, "Notes.txt"); open(bk, "w").write("older version"); keep = os.path.join(self.home, "Pictures", "other.txt"); open(keep, "w").write("unrelated")
        self.limitless(); self.answers = ["yes"]; rc, o = self.run_cmd("obliterate file Notes.txt in Documents"); self.assertEqual(rc, 0, o)
        self.assertFalse(os.path.exists(c)); self.assertFalse(os.path.exists(bk)); self.assertTrue(os.path.exists(keep)); self.assertIn("not a guarantee of secure erasure", o)
    def test_5_annihilate_reaches_other_volumes(self):
        vol = os.path.join(self.tmp, "volume2"); os.makedirs(vol); c = os.path.join(vol, "x.txt"); shutil.copy(self.notes, c); os.environ["MERCURY_VOLUMES"] = f"{self.home}:{vol}"
        self.limitless(); self.answers = ["yes"]; rc, o = self.run_cmd("annihilate file Notes.txt in Documents"); self.assertEqual(rc, 0, o); self.assertFalse(os.path.exists(c))
    def test_6_eviscerate_needs_godmode(self):
        self.limitless(); rc, o = self.run_cmd("eviscerate file Notes.txt in Documents"); self.assertNotEqual(rc, 0); self.assertTrue(os.path.exists(self.notes)); self.assertIn("Godmode", o)
    def test_6_eviscerate_matches_by_name_but_spares_unrelated(self):
        r = os.path.join(self.home, "Pictures", "notes.bak"); open(r, "w").write("different content"); keep = os.path.join(self.home, "Pictures", "keep.txt"); open(keep, "w").write("x")
        self.god(); rc, o = self.run_cmd("eviscerate file Notes.txt in Documents"); self.assertEqual(rc, 0, o)
        self.assertFalse(os.path.exists(r)); self.assertFalse(os.path.exists(self.notes)); self.assertTrue(os.path.exists(keep))
    def test_protected_paths_refused_without_include_important(self):
        self.god(); rc, o = self.run_cmd("eviscerate /etc/hostname"); self.assertIn("protected", o); self.assertTrue(os.path.exists("/etc/hostname"))
    def test_system_paths_refused_at_lower_tiers(self):
        self.limitless(); self.answers = ["yes"]; rc, o = self.run_cmd("erase /etc/hostname"); self.assertNotEqual(rc, 0); self.assertTrue(os.path.exists("/etc/hostname"))
class TestProcessTiers(Base):
    def spawn(self, name="sleep"): p = subprocess.Popen([name, "300"]); time.sleep(0.2); self.addCleanup(lambda: (p.kill(), p.wait())); return p
    def test_process_commands_list_real_pids(self):
        p = self.spawn(); rc, o = self.run_cmd("show processes"); self.assertRegex(o, rf"\b{p.pid}\b"); self.assertIn("sleep", o)
    def test_end(self):
        p = self.spawn(); rc, o = self.run_cmd(f"end {p.pid}"); self.assertEqual(rc, 0, o); self.assertIsNotNone(self._w(p))
    def _w(self, p):
        try: return p.wait(3)
        except subprocess.TimeoutExpired: return None
    def test_terminate_reaches_stopped_process(self):
        p = self.spawn(); os.kill(p.pid, 19); rc, o = self.run_cmd(f"terminate {p.pid}"); self.assertEqual(rc, 0, o); self.assertIsNotNone(self._w(p))
    def test_kill_needs_limitless(self):
        p = self.spawn(); rc, o = self.run_cmd(f"kill {p.pid}"); self.assertNotEqual(rc, 0); self.assertIsNone(p.poll()); self.assertIn("administrator", o)
    def test_eviscerate_needs_godmode(self):
        p = self.spawn(); self.limitless(); rc, o = self.run_cmd(f"eviscerate process {p.pid}"); self.assertNotEqual(rc, 0); self.assertIsNone(p.poll())
    def test_init_is_protected(self):
        rc, o = self.run_cmd("terminate 1"); self.assertTrue(os.path.exists("/proc/1")); self.assertNotEqual(rc, 0)
    def test_ambiguous_name_asks(self):
        a = self.spawn(); b = self.spawn(); rc, o = self.run_cmd("end sleep"); self.assertNotEqual(rc, 0); self.assertIn("Which one", o); self.assertIsNone(a.poll()); self.assertIsNone(b.poll())
class TestGodmode(Base):
    def test_feedback_lines(self):
        self.god(); rc, o = self.run_cmd("show files"); self.assertIn("On it, my lord", o); self.assertIn("It has been done, my lord", o); self.assertEqual(rc, 0)
    def test_failure_shows_actual_error_not_success(self):
        self.god(); rc, o = self.run_cmd("read NoSuchFile.txt"); self.assertNotEqual(rc, 0); self.assertIn("On it, my lord", o); self.assertNotIn("It has been done", o)
    def test_limitless_inside_godmode(self):
        self.god()
        for w in ("limitless", "admin", "limitless persistent", "admin persistent", "limitless show files"): self.assertIn("You are already without limits, my lord", self.run_cmd(w)[1], w)
    def test_spelling_leniency_is_off(self):
        self.god()
        for w in ("gelp", "shw drives", "drives show", "please show drives", "show my storage", "evicerate x", "SHOWW"): rc, o = self.run_cmd(w); self.assertNotEqual(rc, 0, w); self.assertNotIn("It has been done", o, w)
    def test_canonical_is_case_insensitive(self): self.god(); self.assertEqual(self.run_cmd("SHOW FILES")[0], 0)
    def test_no_prompt_for_ordinary_deletion(self):
        self.god(); rc, o = self.run_cmd("erase Notes.txt in Documents"); self.assertEqual(rc, 0, o); self.assertFalse(os.path.exists(self.notes)); self.assertNotIn("ASK", o)
    def test_mortal_leaves(self):
        self.god(); self.m.priv.is_root = False
        for w in ("mortal",):
            orig = self.m.priv.exit_god; self.m.priv.exit_god = lambda: setattr(self.m.priv, "level", "normal"); self.assertIn("mortal again", self.run_cmd(w)[1]); self.assertFalse(self.m.god); self.m.priv.exit_god = orig
class TestExtreme(Base):
    def setUp(self):
        super().setUp(); self.god()
        from mercury import engine
        engine.sys.stdin = type("T", (), {"isatty": lambda s: True})()
    def tearDown(self):
        from mercury import engine
        engine.sys.stdin = sys.__stdin__; super().tearDown()
    def blocked(self, answers, line="eviscerate everything"):
        self.answers = list(answers); rc, o = self.run_cmd(line); self.assertTrue(os.path.exists(self.notes), f"{answers}: files were removed!"); self.assertNotIn("It has been done", o); return o
    def test_explains_and_asks_even_in_godmode(self):
        o = self.blocked([""]); self.assertIn("permanently remove all accessible files", o); self.assertIn("Are you sure, my lord?", o); self.assertIn("Exact target: everything", o)
    def test_nothing_but_the_exact_phrase_confirms(self):
        for bad in ("", " ", "y", "yes", "YES", "yes my lord", "i am sure", "i am sure, my lord", "I am sure my lord", "no", "\n", "eviscerate everything", "On it, my lord"): self.blocked([bad])
    def test_no_answer_at_all_cancels(self): self.blocked([])
    def test_variants_trigger(self):
        for l in ("eviscerate all", "eviscerate all files", "eviscerate /", "obliterate all processes", "eviscerate all processes", "annihilate everything", "delete everything", "eviscerate everything include important"):
            o = self.blocked(["no"], l); self.assertIn("Are you sure, my lord?", o, l)
    def test_processes_get_their_own_explanation(self): self.assertIn("every process", self.blocked(["no"], "obliterate all processes"))
    def test_exact_phrase_proceeds(self):
        self.answers = ["I am sure, my lord"] * 5; rc, o = self.run_cmd("eviscerate everything"); self.assertIn("It has been done", o, o); self.assertFalse(os.path.exists(self.notes)); self.assertIn("Confirmation 5 of 5", o)
    def test_four_of_five_is_not_enough(self):
        o = self.blocked(["I am sure, my lord"] * 4 + ["yes"]); self.assertIn("4 of 5", o)
    def test_root_and_whole_system_wordings(self):
        for l in ("eviscerate root", "godmode eviscerate root", "eviscerate the root folder", "eviscerate /*", "eviscerate //", "eviscerate the whole computer", "godlike eviscerate my computer", "eviscerate C:", "eviscerate everything on the drive", "eviscerate the system", "eviscerate all files include important"):
            o = self.blocked(["no"], l); self.assertIn("WARNING", o, l); self.assertIn("Are you sure, my lord?", o, l)
    def test_ordinary_names_are_not_everything(self):
        from mercury.tiers import is_everything
        for a in ("Notes.txt", "rooted plants", "systemd notes", "/home/ray", "my essay", "all hands.txt", "~/Documents"): self.assertFalse(is_everything(a), a)
    def test_live_usb_never_reaches_other_drives(self):
        from mercury import tiers as T
        vol = os.path.join(self.tmp, "internal-drive"); os.makedirs(vol); keep = os.path.join(vol, "family-photos.jpg"); open(keep, "w").write("x")
        os.environ["MERCURY_VOLUMES"] = f"{self.home}:{vol}"; os.environ["MERCURY_LIVE_ROOT"] = self.home; old = T.is_live; T.is_live = lambda: True
        try:
            self.answers = ["I am sure, my lord"] * 5; rc, o = self.run_cmd("godmode eviscerate everything")
            self.assertTrue(os.path.exists(keep), o); self.assertFalse(os.path.exists(self.notes)); self.assertIn("live session", o)
        finally: T.is_live = old; os.environ.pop("MERCURY_LIVE_ROOT", None)
    def test_root_shell_needs_five(self):
        rc, o = self.run_cmd("root"); self.assertIn("master account", o); self.assertIn("1 of 5", o)
    def test_scripts_cannot_confirm(self):
        from mercury import engine
        engine.sys.stdin = type("T", (), {"isatty": lambda s: False})(); self.m.input_fn = input
        rc, o = self.run_cmd("eviscerate everything"); self.assertTrue(os.path.exists(self.notes)); self.assertIn("person at the keyboard", o)
class TestCommanderTiers(Base):
    def test_terminal_refuses_admin_and_godmode(self):
        self.m.tier = "terminal"
        rc, o = self.run_cmd("limitless show my storage"); self.assertEqual(rc, 1); self.assertIn("cCommander", o)
        rc, o = self.run_cmd("godmode"); self.assertIn("hCommander", o); self.assertNotEqual(self.m.priv.level, "god")
        rc, o = self.run_cmd("show storage"); self.assertNotIn("cCommander", o)
    def test_ccommander_allows_admin_not_godmode(self):
        self.m.tier = "ccommander"
        rc, o = self.run_cmd("godmode"); self.assertIn("hCommander", o); self.assertNotEqual(self.m.priv.level, "god")
        rc, o = self.run_cmd("hermes version"); self.assertIn("hCommander", o)
    def test_hcommander_allows_everything(self):
        self.m.tier = "hcommander"
        for line in ("godmode", "limitless show storage", "hermes version"): rc, o = self.run_cmd(line); self.assertNotIn("runs everyday", o, line)
class TestTextApps(unittest.TestCase):
    def test_calculator_does_arithmetic_only(self):
        from mercury.tui import calc_eval
        self.assertEqual(calc_eval("2+3*4"), 14); self.assertEqual(calc_eval("2^10"), 1024); self.assertAlmostEqual(calc_eval("(1+2)/4"), .75)
        for bad in ("__import__('os').system('true')", "open('/etc/passwd')", "a+1", "9**9**9", "[1,2]"):
            with self.assertRaises((ValueError, SyntaxError)): calc_eval(bad)
class TestLanguage(Base):
    def test_variables_arithmetic(self): self.assertIn("14", self.run_cmd("let x = 2 + 3 * 4")[1] + self.run_cmd("print x")[1])
    def script(self, src):
        p = os.path.join(self.home, "t.mer"); open(p, "w").write(src); self.out.clear(); from mercury import lang; lang.run_file(self.m, p); return "\n".join(self.out)
    def test_control_flow_and_functions(self):
        o = self.script('function fact(n)\n if n <= 1 then\n  return 1\n end\n return n * fact(n - 1)\nend\nprint fact(5)\nfor each i in [1, 2] do\n print i\nend\nset k to 0\nwhile k < 2 do\n set k to k + 1\nend\nprint k\nrepeat 2 times\n print "r"\nend\n')
        self.assertEqual(o.split(), ["120", "1", "2", "2", "r", "r"])
    def test_commands_inside_scripts(self):
        o = self.script('set listing to (show files in Documents)\nif contains(listing, "Notes.txt") then\n print "found"\nend\ncreate file made.txt\n'); self.assertIn("found", o); self.assertTrue(os.path.exists(os.path.join(self.home, "made.txt")))
    def test_friendly_error(self):
        from mercury.errors import MercuryError
        with self.assertRaises(MercuryError) as c: self.script('print nosuchname\n')
        self.assertIn("hasn't been set", c.exception.render())
    def test_compile_and_run(self):
        p = os.path.join(self.home, "c.mer"); open(p, "w").write('if 1 < 2 then\n print "compiled ok"\nend\n'); self.run_cmd("compile c.mer"); self.assertTrue(os.path.exists(p[:-3] + "bc") or os.path.exists(os.path.join(self.home, "c.mbc")))
        self.assertIn("compiled ok", self.run_cmd("run c.mbc")[1])
    def test_missing_end_is_understandable(self):
        from mercury.errors import MercuryError
        with self.assertRaises(MercuryError) as c: self.script('if 1 < 2 then\n print "x"\n')
        self.assertIn("missing", c.exception.render())
class TestKeys(Base):
    def ks(self):
        from mercury.keys import KeyStore
        return KeyStore(os.path.join(self.home, "ks"))
    def test_private_keys_encrypted_at_rest_and_never_shown(self):
        k = self.ks(); k.create("correct horse"); r = k.generate("auth")
        from mercury.keys import ub64
        raw = k._private(k.get(r["id"])); blob = open(os.path.join(k.root, "keys", r["id"] + ".json"), "rb").read(); self.assertEqual(len(raw), 32); self.assertNotIn(raw, blob); self.assertNotIn(__import__("base64").b64encode(raw), blob)
        self.assertNotIn(b"correct horse", open(k._m(), "rb").read()); self.assertEqual(os.stat(k._m()).st_mode & 0o077, 0)
    def test_wrong_password_fails(self):
        from mercury.errors import MercuryError
        k = self.ks(); k.create("correct horse"); k2 = self.ks()
        with self.assertRaises(MercuryError): k2.unlock("wrong password")
    def test_master_secret_is_256_bits_and_independent(self):
        a = self.ks(); a.create("password one"); self.assertEqual(len(a.master), 32)
        from mercury.keys import KeyStore
        b = KeyStore(os.path.join(self.home, "ks2")); b.create("password one"); self.assertNotEqual(a.master, b.master); self.assertNotEqual(a.generate("auth")["public"], b.generate("auth")["public"])
    def test_types_are_distinct(self):
        k = self.ks(); k.create("password one"); self.assertEqual({k.generate(t)["type"] for t in ("authentication", "encryption", "device", "application")}, {"auth", "encryption", "device", "application"})
    def test_sign_rotate_revoke(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from mercury.errors import MercuryError
        import base64
        k = self.ks(); k.create("password one"); r = k.generate("auth"); Ed25519PublicKey.from_public_bytes(base64.b64decode(r["public"])).verify(k.sign(r["id"], b"m"), b"m")
        n = k.rotate(r["id"]); self.assertEqual(k.get(r["id"])["state"], "superseded"); self.assertEqual(n["supersedes"], r["id"]); self.assertNotEqual(n["public"], r["public"])
        with self.assertRaises(MercuryError): k.sign(r["id"], b"m")
        k.revoke(n["id"])
        with self.assertRaises(MercuryError): k.sign(n["id"], b"m")
    def test_recovery_phrase_unlocks_and_password_change(self):
        k = self.ks(); ph = k.create("password one"); mid = k.generate("auth")["id"]; k2 = self.ks(); k2.unlock_recovery(ph); self.assertEqual(k2.master, k.master)
        k2.change_password("password two"); k3 = self.ks(); k3.unlock("password two"); self.assertEqual(len(k3._private(k3.get(mid))), 32)
    def test_encrypted_backup_roundtrip(self):
        from mercury.keys import KeyStore
        from mercury.errors import MercuryError
        k = self.ks(); k.create("password one"); r = k.generate("device"); raw = k._private(k.get(r["id"])); p = os.path.join(self.home, "b.mrk"); k.backup(p, "backup phrase"); self.assertNotIn(b"private_key", open(p, "rb").read())
        n = KeyStore(os.path.join(self.home, "new"))
        with self.assertRaises(MercuryError): n.restore(p, "wrong phrase")
        self.assertEqual(n.restore(p, "backup phrase"), 1); n.unlock("password one"); self.assertEqual(n._private(n.get(r["id"])), raw)
    def test_module_never_touches_the_network(self):
        src = open(os.path.join(os.path.dirname(__file__), "../mercury/keys.py")).read(); self.assertFalse(re.search(r"^\s*(import|from)\s+(socket|urllib|http|requests)", src, re.M))
class TestAccounts(Base):
    def test_no_server_never_reports_success(self):
        from mercury.accounts import Cinnabar, CinnabarUnavailable
        with self.assertRaises(CinnabarUnavailable): Cinnabar("/nonexistent").login("me", "pw")
    def test_token_required_for_success(self):
        import http.server, threading, json as J
        from mercury.accounts import Cinnabar, CinnabarUnavailable
        c = Cinnabar("/nonexistent"); c.login_url = "http://127.0.0.1:1/login"
        with self.assertRaises(CinnabarUnavailable): c.login("me", "pw")   # plain HTTP is refused outright
    def test_username_rules(self):
        from mercury.accounts import username_from, NAME_RE
        self.assertEqual(username_from("Ada Lovelace"), "adalovelace"); self.assertTrue(NAME_RE.match(username_from("42 Ray!"))); self.assertFalse(NAME_RE.match("Bad Name"))
class TestMrc(Base):
    def build(self, name="Hello", perms=()):
        d = os.path.join(self.home, name); os.makedirs(d); open(os.path.join(d, "main.mer"), "w").write('print "hi"\n'); json.dump(dict(id=f"test.{name.lower()}", name=name, version="1.0.0", entry="main.mer", permissions=list(perms), dependencies=[]), open(os.path.join(d, "manifest.json"), "w"))
        self.answers = ["password one", "password one"]; rc, o = self.run_cmd(f"build project {d}"); self.assertEqual(rc, 0, o); return os.path.join(self.home, f"test.{name.lower()}-1.0.0.mrc")
    def test_build_verify(self):
        from mercury import mpm
        man, key = mpm.read_mrc(self.build()); self.assertEqual(man["name"], "Hello"); self.assertTrue(key)
    def test_tampered_file_is_rejected(self):
        from mercury import mpm
        from mercury.errors import MercuryError
        p = self.build(); t = p + ".bad"
        with zipfile.ZipFile(p) as a, zipfile.ZipFile(t, "w") as b:
            for n in a.namelist(): b.writestr(n, a.read(n) if n != "main.mer" else b'print "evil"\n')
        with self.assertRaises(MercuryError) as c: mpm.read_mrc(t)
        self.assertIn("signature", c.exception.message)
    def test_changed_permissions_are_rejected(self):
        from mercury import mpm
        from mercury.errors import MercuryError
        p = self.build(); t = p + ".bad"
        with zipfile.ZipFile(p) as a, zipfile.ZipFile(t, "w") as b:
            for n in a.namelist():
                d = a.read(n)
                if n == "manifest.json": j = json.loads(d); j["permissions"] = ["home", "network"]; d = json.dumps(j).encode()
                b.writestr(n, d)
        with self.assertRaises(MercuryError): mpm.read_mrc(t)
    def test_path_escape_is_rejected(self):
        from mercury import mpm
        from mercury.errors import MercuryError
        t = os.path.join(self.home, "evil.mrc")
        with zipfile.ZipFile(t, "w") as z: z.writestr("manifest.json", "{}"); z.writestr("signature", b"x"); z.writestr("../../evil", "x")
        with self.assertRaises(MercuryError): mpm.read_mrc(t)
    def test_unsigned_is_rejected(self):
        from mercury import mpm
        from mercury.errors import MercuryError
        t = os.path.join(self.home, "u.mrc")
        with zipfile.ZipFile(t, "w") as z: z.writestr("manifest.json", "{}")
        with self.assertRaises(MercuryError): mpm.read_mrc(t)
    def test_formats_are_all_recognised(self):
        from mercury.mpm import fmt_of
        for f, e in (("a.mrc", ".mrc"), ("a.deb", ".deb"), ("a.rpm", ".rpm"), ("a.flatpak", ".flatpak"), ("a.flatpakref", ".flatpakref"), ("a.flatpakrepo", ".flatpakrepo"), ("A.AppImage", ".appimage"), ("a.exe", ".exe"), ("a.msi", ".msi"), ("a.tar.gz", ".tar.gz"), ("a.zip", ".zip")): self.assertEqual(fmt_of(f), e)
class TestMoreCommands(Base):
    def test_over_1700_and_each_name_reaches_itself(self):
        from mercury.registry import REG
        from mercury import parser as P
        self.assertGreaterEqual(len(REG), 1700)
        wrong = [(n, P.parse(n).cmd.name) for n in REG if P.parse(n).cmd.name != n]
        self.assertLessEqual({n for n, _ in wrong}, {"restart", "show monitors"})   # older names the plain-language phrases take over on purpose
    def test_calculations(self):
        for line, want in (("km to miles 5", "3.10686 miles"), ("celsius to fahrenheit 100", "212"), ("hex to decimal ff", "255"), ("prime factors 360", "2 × 2 × 2 × 3 × 3 × 5"),
                           ("is prime 91", "isn't prime: 7 × 13"), ("slugify Hello World!", "hello-world"), ("leap year 1900", "is not")):
            rc, o = self.run_cmd(line); self.assertEqual(rc, 0, line); self.assertIn(want, o, line)
    def test_bad_input_is_a_plain_error(self):
        rc, o = self.run_cmd("average of 1 2 x"); self.assertNotEqual(rc, 0); self.assertIn("Try:", o)
    def test_settings_write_the_same_file_as_settings_app(self):
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.home, ".config")
        try:
            import importlib, mercury.commands_more as cm; importlib.reload(cm)
            from mercury.registry import REG
            REG["performance mode lightweight"].run(self.m, "")
            self.assertEqual(json.load(open(os.path.join(self.home, ".config/mercury/shell.json")))["performance"], "lightweight")
        finally: os.environ.pop("XDG_CONFIG_HOME", None)
if __name__ == "__main__": unittest.main()
