"""nt: and darwin: lines. Windows (cmd and PowerShell) and macOS commands, run as their Mercury equivalents.
  nt: dir C:\\Users          nt: Get-Process            nt: ipconfig /all
  darwin: pbpaste | wc -l    darwin: open -a Files      darwin: brew install vlc
Deleting through nt: (del, Remove-Item) moves things to the Recycle Bin instead of erasing them."""
import re, shlex

def _path(a):
    """C:\\Users\\Ray\\Documents -> ~/Documents; backslashes -> slashes. Flags like /all and -Force are dropped by the caller."""
    a = re.sub(r"^[A-Za-z]:\\?Users\\[^\\]+", "~", a); a = re.sub(r"^[A-Za-z]:\\?", "/", a)
    return a.replace("\\", "/")
def _args(rest, keep_flags=False):
    try: w = shlex.split(rest, posix=False)
    except ValueError: w = rest.split()
    out = []
    for x in w:
        if not keep_flags and (re.match(r"^/[A-Za-z?]{1,3}$", x) or re.match(r"^-[A-Z][A-Za-z]+$", x)): continue
        x = _path(x.strip('"')); out.append("~/" + shlex.quote(x[2:]) if x.startswith("~/") else x if x == "~" else shlex.quote(x))   # keep ~ expandable
    return " ".join(out)

NT = {   # first word (lower case) -> Mercury/Linux command; "{a}" is the remaining arguments
    "dir": "ls -la {a}", "gci": "ls -la {a}", "get-childitem": "ls -la {a}", "ls": "ls -la {a}",
    "cls": "clear", "clear-host": "clear", "type": "cat {a}", "get-content": "cat {a}", "gc": "cat {a}",
    "copy": "cp -r {a}", "copy-item": "cp -r {a}", "xcopy": "cp -r {a}", "robocopy": "cp -r {a}", "move": "mv {a}", "move-item": "mv {a}",
    "ren": "mv {a}", "rename": "mv {a}", "rename-item": "mv {a}",
    "del": "gio trash {a}", "erase": "gio trash {a}", "remove-item": "gio trash {a}", "ri": "gio trash {a}", "rmdir": "gio trash {a}", "rd": "gio trash {a}",
    "mkdir": "mkdir -p {a}", "md": "mkdir -p {a}", "new-item": "touch {a}", "echo": "echo {a}", "write-output": "echo {a}", "write-host": "echo {a}",
    "ipconfig": "ip -brief address", "ping": "ping -c 4 {a}", "tracert": "tracepath {a}", "nslookup": "getent ahosts {a}", "netstat": "ss -tunap",
    "tasklist": "ps aux", "get-process": "ps aux", "gps": "ps aux", "taskkill": "pkill -f {a}", "stop-process": "pkill -f {a}",
    "systeminfo": "hostnamectl; lscpu | head -15; free -h", "get-computerinfo": "hostnamectl; lscpu | head -15; free -h",
    "whoami": "whoami", "hostname": "hostname", "ver": "echo 'Mercury 1 Trident (NT commands)'", "winver": "echo 'Mercury 1 Trident (NT commands)'",
    "findstr": "grep -n {a}", "select-string": "grep -n {a}", "sls": "grep -n {a}", "where": "which {a}", "where.exe": "which {a}", "get-command": "which {a}",
    "set": "env", "get-date": "date", "date": "date", "time": "date +%T", "tree": "find {a} -maxdepth 3 -not -path '*/.*' | sort", "pwd": "pwd", "get-location": "pwd",
    "notepad": "trident-notepad {a}", "explorer": "trident-files {a}", "start": "xdg-open {a}", "start-process": "xdg-open {a}", "taskmgr": "trident-taskmanager",
    "control": "trident-settings", "msinfo32": "trident-settings --page system", "shutdown": None, "chkdsk": "lsblk -f", "diskpart": "trident-disks",
    "winget": None, "choco": None, "get-service": "systemctl list-units --type=service", "sc": "systemctl list-units --type=service",
    "curl": "curl {a}", "invoke-webrequest": "curl -L {a}", "iwr": "curl -L {a}", "measure-object": "wc", "sort-object": "sort", "get-help": "echo 'Try: help'",
}
DARWIN = {
    "open": None, "pbcopy": "xclip -selection clipboard", "pbpaste": "xclip -o -selection clipboard", "say": "spd-say {a}",
    "sw_vers": "echo 'ProductName: Mercury'; echo 'ProductVersion: 1 (Trident)'", "system_profiler": "hostnamectl; lscpu | head -15; free -h; lsblk",
    "diskutil": "lsblk -f", "ifconfig": "ip address", "networksetup": "nmcli device", "airport": "nmcli device wifi list",
    "softwareupdate": "mercury -c 'check for updates'", "brew": None, "port": None, "caffeinate": "systemd-inhibit --what=idle:sleep {a}",
    "mdfind": "find ~ -iname {a}", "ditto": "cp -a {a}", "afplay": "mpv --no-video {a}", "screencapture": "maim {a}",
    "launchctl": "systemctl --user list-units", "osascript": None, "defaults": None, "pmset": "systemctl suspend", "qlmanage": "xdg-open {a}",
}

NT.update({
    "attrib": "lsattr {a}", "cacls": "getfacl {a}", "icacls": "getfacl {a}", "takeown": "sudo chown $USER {a}", "assoc": "xdg-mime query default {a}",
    "comp": "cmp {a}", "fc": "diff {a}", "compare-object": "diff {a}", "more": "less {a}", "out-host": "less", "find": "grep {a}", "sort": "sort {a}",
    "label": "lsblk -o NAME,LABEL", "vol": "lsblk -o NAME,LABEL,UUID", "format": "trident-disks", "defrag": "echo 'Mercury drives do not need defragmenting.'",
    "sfc": "mercury -c 'repair Mercury'", "dism": "mercury -c 'repair Mercury'", "bcdedit": "efibootmgr", "reg": None, "regedit": None, "gpedit": None,
    "path": "echo $PATH", "prompt": "echo 'Change the prompt in Terminal settings.'", "title": "printf '\\033]0;%s\\007' {a}", "color": "echo 'Change colours in Terminal settings.'",
    "pause": "read -rp 'Press Enter to continue . . . '", "timeout": "sleep {a}", "start-sleep": "sleep {a}", "exit": "exit",
    "arp": "ip neigh", "route": "ip route", "netsh": "nmcli {a}", "getmac": "ip link", "nbtstat": "ip neigh", "pathping": "mtr -rw {a}", "telnet": "nc {a}",
    "test-connection": "ping -c 4 {a}", "test-netconnection": "nc -zv {a}", "resolve-dnsname": "getent ahosts {a}", "get-netipaddress": "ip address", "get-netadapter": "ip link",
    "driverquery": "lsmod", "get-pnpdevice": "lsusb; lspci", "powercfg": "trident-power", "wmic": "hostnamectl; lscpu | head -15", "get-wmiobject": "hostnamectl", "get-ciminstance": "hostnamectl",
    "query": "who", "logoff": "loginctl terminate-session self", "runas": "sudo {a}", "net": "who", "schtasks": "systemctl --user list-timers", "at": "systemctl --user list-timers",
    "certutil": "sha256sum {a}", "get-filehash": "sha256sum {a}", "expand": "bsdtar -xf {a}", "expand-archive": "bsdtar -xf {a}", "compress-archive": "zip -r {a}", "tar": "tar {a}",
    "mklink": "ln -s {a}", "new-alias": "alias {a}", "set-location": "cd {a}", "cd": "cd {a}", "chdir": "cd {a}", "pushd": "pushd {a}", "popd": "popd",
    "get-item": "ls -ld {a}", "gi": "ls -ld {a}", "test-path": "test -e {a} && echo True || echo False", "resolve-path": "realpath {a}", "split-path": "dirname {a}",
    "get-history": "history", "h": "history", "clear-history": "history -c", "get-alias": "alias", "get-variable": "set", "get-psdrive": "df -h", "get-volume": "df -h", "get-disk": "lsblk",
    "get-eventlog": "journalctl -n 50", "get-winevent": "journalctl -n 50", "eventvwr": "trident-logs", "get-hotfix": "mercury -c 'show update history'", "get-uptime": "uptime -p",
    "restart-computer": "systemctl reboot", "stop-computer": "systemctl poweroff", "get-clipboard": "xclip -o -selection clipboard", "set-clipboard": "printf %s {a} | xclip -selection clipboard", "clip": "xclip -selection clipboard",
    "mspaint": "trident-paint", "calc": "trident-calculator", "cmd": "bash", "powershell": "bash", "pwsh": "bash", "wt": "trident-terminal", "msconfig": "trident-settings",
    "devmgmt.msc": "trident-devices", "diskmgmt.msc": "trident-disks", "services.msc": "trident-taskmanager", "ncpa.cpl": "trident-network", "appwiz.cpl": "trident-store --packages",
    "invoke-item": "xdg-open {a}", "ii": "xdg-open {a}", "out-file": "tee {a}", "set-content": "tee {a}", "add-content": "tee -a {a}", "get-acl": "getfacl {a}",
    "measure-command": "time {a}", "invoke-expression": "bash -c {a}", "iex": "bash -c {a}", "get-random": "shuf -i 0-2147483647 -n 1", "get-culture": "locale", "get-timezone": "timedatectl",
})
DARWIN.update({
    "hdiutil": "mercury -c 'install application {a}'", "xattr": "getfattr -d {a}", "chflags": "chattr {a}", "csrutil": None, "spctl": None, "codesign": None,
    "scutil": "hostnamectl", "systemsetup": "trident-settings", "dscl": "getent passwd", "dseditgroup": "getent group", "id": "id {a}",
    "plutil": "cat {a}", "textutil": "pandoc {a}", "sips": "magick {a}", "iconutil": None, "mdls": "stat {a}", "mdutil": "echo 'Search indexing is always on.'", "tmutil": "mercury-timemachine {a}",
    "shortcuts": "mercury -c 'all help'", "automator": None, "open-a": None, "killall": "killall {a}", "top": "top", "vm_stat": "vmstat", "sysctl": "sysctl {a}",
    "networkquality": "speedtest-cli 2>/dev/null || curl -o /dev/null -w '%{speed_download} bytes/s\\n' https://speed.cloudflare.com/__down?bytes=50000000",
    "dns-sd": "avahi-browse -a", "nettop": "ss -tunap", "lsof": "lsof {a}", "fs_usage": "strace -f {a}", "dtrace": "strace {a}", "log": "journalctl -n 50", "syslog": "journalctl -n 50",
    "say-v": None, "osascript-e": None, "xcode-select": "echo 'Developer tools: sudo apt install build-essential'", "xcrun": "{a}", "swift": None, "pkgutil": "dpkg -l", "installer": "mercury -c 'install application {a}'",
    "nvram": "efibootmgr", "bless": "efibootmgr", "pmset-g": "upower -d", "ioreg": "lshw -short", "kextstat": "lsmod", "kextload": "sudo modprobe {a}", "kextunload": "sudo modprobe -r {a}",
    "ssh-add": "ssh-add {a}", "security": None, "keychain": "trident-keys", "networksetup-getinfo": "nmcli device show", "ipconfig": "ip -brief address", "route": "ip route", "arp": "ip neigh",
    "md5": "md5sum {a}", "shasum": "sha256sum {a}", "base64": "base64 {a}", "stat": "stat {a}", "uuidgen": "uuidgen", "date": "date {a}", "cal": "cal {a}", "bc": "bc {a}",
})

def translate(line):
    """('nt' or 'darwin', the original text) -> (shell command or None, message or None)."""
    kind, _, rest = line.partition(":"); kind = kind.strip().lower(); rest = rest.strip()
    if not rest: return None, f"Type a command after {kind}: for example  {kind}: {'dir' if kind == 'nt' else 'sw_vers'}"
    head, _, tail = rest.partition(" "); h = head.lower()
    if kind == "nt":
        if h == "shutdown": return ("systemctl reboot" if "/r" in tail.lower() else "systemctl poweroff"), None
        if h in ("winget", "choco"):
            pk = [x for x in tail.split() if not x.startswith(("-", "/")) and x.lower() not in ("install", "add")]
            return f"mercury -c {shlex.quote('install ' + ' '.join(pk))}", None
        if h == "ipconfig" and "/all" in tail.lower(): return "ip address; nmcli device show", None
        if h in NT and NT[h] is None: return None, f"{head} changes Windows itself (its registry or policies), so it has no Mercury equivalent. Settings has the same options."
        if h not in NT: return None, f"'{head}' isn't one of the Windows commands Mercury knows yet. Try it without nt:, or type: help"
        return NT[h].format(a=_args(tail)).strip(), None
    if kind == "darwin":
        if h == "open":
            m = re.match(r"-a\s+(.+)", tail.strip())
            return (f"mercury -c {shlex.quote('open ' + m.group(1).strip(chr(34)))}" if m else f"xdg-open {_args(tail, True) or '.'}"), None
        if h in ("brew", "port"):
            pk = [x for x in tail.split() if not x.startswith("-") and x not in ("install", "add", "--cask")]
            return f"mercury -c {shlex.quote('install ' + ' '.join(pk))}", None
        if h in ("hdiutil", "installer"):
            f = [x for x in shlex.split(tail) if x.lower().endswith((".dmg", ".pkg", ".app"))]
            return (f"mercury -c {shlex.quote('install application ' + f[0])}" if f else None), (None if f else f"Give {head} a .dmg file.")
        if h in ("osascript", "defaults"): return None, f"{head} controls macOS itself, so it has no Mercury equivalent. Settings has the same options."
        if h in DARWIN and DARWIN[h] is None: return None, f"{head} controls a part of macOS that Mercury doesn't have."
        if h in DARWIN: return DARWIN[h].format(a=_args(tail, True)).strip(), None
        return rest, None   # macOS is Unix underneath: ls, grep, cd, cat, ps, kill ... are the same commands here
    return None, "Use nt: for Windows commands or darwin: for macOS commands."

if __name__ == "__main__":
    t = translate
    assert t("nt: dir")[0] == "ls -la" and t("nt: del old.txt")[0] == "gio trash old.txt" and t("NT: ipconfig /all")[0].startswith("ip address")
    assert t("nt: type C:\\Users\\Ray\\Documents\\a.txt")[0] == "cat ~/Documents/a.txt", t("nt: type C:\\Users\\Ray\\Documents\\a.txt")
    assert t("nt: Remove-Item x -Recurse -Force")[0] == "gio trash x" and t("nt: winget install vlc")[0] == "mercury -c 'install vlc'"
    assert t("darwin: pbpaste")[0].startswith("xclip") and t("darwin: brew install --cask firefox")[0] == "mercury -c 'install firefox'"
    assert t("darwin: ls -la")[0] == "ls -la" and t("nt: frobnicate")[0] is None and t("darwin: open -a Files")[0] == "mercury -c 'open Files'"
    print("selftest ok")
