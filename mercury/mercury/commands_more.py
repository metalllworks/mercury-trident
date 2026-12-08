"""More Mercury commands. Every one runs a real installed tool or does a real calculation:
tools for files, text, networking, hardware, media, development and git; unit conversions; a world clock for every city
time zone; media and image format conversions; and one command per app and per Settings page.
Existing commands and aliases are never replaced."""
import datetime, os, shlex, shutil, zoneinfo
from .registry import C, REG, ALIAS
from .errors import MercuryError, NotFound, Cancelled

def _new(name): return name not in REG and name not in ALIAS
def _words(a): return shlex.split(a) if a and a.strip() else []
def _fill(t, a, example):
    w = _words(a)
    if "{}" in t:
        if not w: raise MercuryError("Please say what to use it on.", example)
        i = t.index("{}"); return t[:i] + w + t[i + 1:]
    return t + w

def tool(name, what, t, group, example=None, root=False, changes=None, risk="None.", reversible="Nothing to undo.", aliases=()):
    if not _new(name): return
    ex = example or (name + (" <file>" if "{}" in t else ""))
    def run(m, a, t=t, ex=ex, root=root):
        if not shutil.which(t[0]): raise MercuryError(f"{t[0]} isn't installed on this computer.", f"install {t[0]}")
        return m.tty(_fill(t, a, ex), root=root)
    kw = dict(group=group, example=ex, tech=" ".join(t), priv="limitless" if root else "normal", risk=risk, reversible=reversible, rank=700,
              aliases=tuple(x for x in aliases if _new(x)))
    if changes: kw["changes"] = changes
    C(name, what, run, **kw)

F, X, N, H, S, P, D, M, V, G, U, A = ("Files and folders", "Text and editing", "Networking", "Hardware and drivers", "Storage", "Processes and applications",
                                      "Development", "Media", "Services and packages", "Git", "Users and security", "Display and audio")
W = "Changes files you name."
TOOLS = [
    # files and folders
    ("list files", "Lists the files here, with details.", ["ls", "-lah", "--group-directories-first"], F),
    ("list hidden files", "Lists every file here, including hidden ones.", ["ls", "-A"], F),
    ("list by size", "Lists files here, largest first.", ["ls", "-lhS"], F),
    ("list by date", "Lists files here, newest first.", ["ls", "-lht"], F),
    ("tree view", "Shows the folders below here as a tree.", ["find", ".", "-maxdepth", "3", "-not", "-path", "*/.*"], F),
    ("folder sizes", "Shows how much space each folder here uses.", ["du", "-h", "--max-depth=1"], F),
    ("folder size", "Shows the total size of a folder.", ["du", "-sh", "{}"], F),
    ("file type", "Says what kind of file something really is.", ["file", "{}"], F),
    ("file details", "Shows a file's size, owner, permissions and dates.", ["stat", "{}"], F),
    ("find file", "Finds files by name below this folder.", ["find", ".", "-iname", "{}"], F, "find file *.pdf"),
    ("find big files", "Lists the 20 biggest files below this folder.", ["sh", "-c", "find . -type f -printf '%s\\t%p\\n' 2>/dev/null | sort -nr | head -20 | numfmt --to=iec --field=1"], F),
    ("find recent files", "Lists files changed in the last day below this folder.", ["find", ".", "-type", "f", "-mtime", "-1"], F),
    ("find empty files", "Lists empty files below this folder.", ["find", ".", "-type", "f", "-empty"], F),
    ("find empty folders", "Lists empty folders below this folder.", ["find", ".", "-type", "d", "-empty"], F),
    ("find duplicates", "Lists files below this folder with identical contents.", ["sh", "-c", "find . -type f -size +0 -print0 | xargs -0 md5sum | sort | uniq -w32 -dD"], F),
    ("count files", "Counts the files below this folder.", ["sh", "-c", "find . -type f | wc -l"], F),
    ("newest file", "Shows the most recently changed file here.", ["sh", "-c", "ls -t | head -1"], F),
    ("make folder", "Makes a folder (and any folders above it that are missing).", ["mkdir", "-p", "{}"], F, None, False, "Creates a folder.", "None.", "Yes: delete it."),
    ("make file", "Makes an empty file, or updates an existing file's date.", ["touch", "{}"], F, None, False, "Creates a file.", "None.", "Yes: delete it."),
    ("make link", "Makes a shortcut (symbolic link): make link <target> <shortcut name>.", ["ln", "-s", "{}"], F, "make link ~/Documents docs", False, "Creates a link.", "None.", "Yes: delete the link."),
    ("link target", "Shows where a shortcut (link) points.", ["readlink", "-f", "{}"], F),
    ("full path", "Shows the full path of a file.", ["realpath", "{}"], F),
    ("compare files", "Shows the differences between two files.", ["diff", "-u", "{}"], F, "compare files a.txt b.txt"),
    ("compare folders", "Shows which files differ between two folders.", ["diff", "-rq", "{}"], F, "compare folders old new"),
    ("same file", "Checks whether two files are byte-for-byte identical.", ["cmp", "{}"], F, "same file a.iso b.iso"),
    ("sync folders", "Copies everything new or changed from one folder to another.", ["rsync", "-a", "--info=progress2", "{}"], F, "sync folders ~/Photos/ /media/backup/Photos/", False, "Copies files into the second folder.", "Files with the same name in the second folder are replaced.", "Not automatically."),
    ("mirror preview", "Shows what making one folder an exact copy of another would copy and remove, without changing anything.", ["rsync", "-a", "--delete", "-i", "--dry-run", "{}"], F, "mirror folder ~/Photos/ /media/backup/Photos/"),
    ("disk free here", "Shows free space on the drive holding this folder.", ["df", "-h", "."], F),
    ("open here", "Opens this folder in Files.", ["trident-files", "."], F),
    ("file permissions", "Shows who can read, change and run a file.", ["ls", "-l", "{}"], F),
    ("make runnable", "Lets a file run as a program.", ["chmod", "+x", "{}"], F, None, False, W, "Only for files you trust.", "Yes: chmod -x."),
    ("make private", "Lets only you read and change a file.", ["chmod", "600", "{}"], F, None, False, W, "None.", "Yes: change permissions back."),
    ("make read only", "Stops a file being changed (by you as well).", ["chmod", "a-w", "{}"], F, None, False, W, "None.", "Yes: chmod u+w."),
    ("lines in file", "Counts lines, words and characters in a file.", ["wc", "{}"], X),
    ("first lines", "Shows the first 20 lines of a file.", ["head", "-n", "20", "{}"], X),
    ("last lines", "Shows the last 20 lines of a file.", ["tail", "-n", "20", "{}"], X),
    ("follow file", "Shows a file's new lines as they're written (logs).", ["tail", "-f", "{}"], X),
    ("read file", "Shows a file page by page.", ["less", "{}"], X),
    ("edit file", "Edits a text file in the terminal.", ["nano", "{}"], X, None, False, W),
    ("search in files", "Finds text inside the files below this folder.", ["grep", "-rni", "--color=always", "{}", "."], X, "search in files invoice"),
    ("search in file", "Finds text inside one file: search in file <text> <file>.", ["grep", "-ni", "--color=always", "{}"], X, "search in file error log.txt"),
    ("files containing", "Lists the files below this folder that contain some text.", ["grep", "-rli", "{}", "."], X, "files containing password"),
    ("sort lines", "Shows a file's lines sorted.", ["sort", "{}"], X),
    ("sort numbers", "Shows a file's lines sorted by number.", ["sort", "-n", "{}"], X),
    ("unique lines", "Shows a file's lines with repeats removed.", ["sh", "-c", 'sort -u "$@"', "-", "{}"], X),
    ("count repeats", "Counts how often each line appears in a file.", ["sh", "-c", 'sort "$@" | uniq -c | sort -nr', "-", "{}"], X),
    ("reverse lines", "Shows a file's lines last to first.", ["tac", "{}"], X),
    ("number lines", "Shows a file with line numbers.", ["nl", "-ba", "{}"], X),
    ("column view", "Shows a CSV file as neat columns.", ["column", "-s,", "-t", "{}"], X),
    ("pretty json", "Shows a JSON file neatly indented, or says where it's broken.", ["python3", "-m", "json.tool", "{}"], X),
    ("check json", "Checks a JSON file is valid.", ["python3", "-c", "import json,sys; json.load(open(sys.argv[1])); print('Valid JSON.')", "{}"], X),
    ("hex view", "Shows a file's raw bytes.", ["sh", "-c", 'od -A x -t x1z "$@" | less', "-", "{}"], X),
    ("strings in file", "Shows the readable text inside any file (even programs).", ["strings", "{}"], X),
    ("word frequency", "Shows the 30 most common words in a file.", ["sh", "-c", "tr -cs '[:alpha:]' '\\n' < \"$1\" | tr A-Z a-z | sort | uniq -c | sort -nr | head -30", "-", "{}"], X),
    ("base64 encode", "Encodes a file as base64 text.", ["base64", "{}"], X),
    ("base64 decode", "Decodes base64 text from a file.", ["base64", "-d", "{}"], X),
    ("base32 encode", "Encodes a file as base32 text.", ["base32", "{}"], X),
    ("md5 of", "Shows a file's MD5 checksum.", ["md5sum", "{}"], X),
    ("sha1 of", "Shows a file's SHA-1 checksum.", ["sha1sum", "{}"], X),
    ("sha256 of", "Shows a file's SHA-256 checksum, to check a download.", ["sha256sum", "{}"], X, None, False, None, "None.", "Nothing to undo.", ("checksum", "verify download")),
    ("sha512 of", "Shows a file's SHA-512 checksum.", ["sha512sum", "{}"], X),
    ("blake2 of", "Shows a file's BLAKE2 checksum.", ["b2sum", "{}"], X),
    ("check checksums", "Checks files against a list of checksums (a .sha256 file).", ["sha256sum", "-c", "{}"], X),
    ("random password", "Makes a strong random password.", ["python3", "-c", "import secrets,string; a=string.ascii_letters+string.digits+'-_!@#%'; print(''.join(secrets.choice(a) for _ in range(20)))"], U),
    ("random passphrase", "Makes a random six-word passphrase.", ["python3", "-c", "import secrets; w=open('/usr/share/dict/words').read().split() if __import__('os').path.exists('/usr/share/dict/words') else 'amber river stone cloud maple ember frost lunar orbit quartz cedar delta falcon harbor ivory jasper kettle lantern meadow nectar onyx pebble quiver raven saffron tundra umber velvet willow yonder zephyr'.split(); print(' '.join(secrets.choice(w) for _ in range(6)))"], U),
    ("random number", "Picks a random number from 1 to 100 (or up to the number you give).", ["python3", "-c", "import secrets,sys; n=int(sys.argv[1]) if len(sys.argv)>1 else 100; print(secrets.randbelow(n)+1)"], X, "random number 6"),
    ("new uuid", "Makes a new unique ID (UUID).", ["python3", "-c", "import uuid; print(uuid.uuid4())"], D),
    ("flip a coin", "Heads or tails.", ["python3", "-c", "import secrets; print(secrets.choice(['Heads','Tails']))"], X),
    ("roll a die", "Rolls a six-sided die.", ["python3", "-c", "import secrets; print(secrets.randbelow(6)+1)"], X),
    ("calendar", "Shows this month's calendar.", ["cal"], X),
    ("year calendar", "Shows the whole year's calendar.", ["cal", "-y"], X),
    ("lorem ipsum", "Prints placeholder text.", ["python3", "-c", "print('Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.')"], X),
    ("text to qr", "Draws text as a QR code in the terminal.", ["python3", "-c", "import sys; import qrcode; q=qrcode.QRCode(); q.add_data(' '.join(sys.argv[1:])); q.print_ascii()", "{}"], X, "text to qr https://example.com"),
    # networking
    ("network interfaces", "Lists network adapters and whether they're up.", ["ip", "-brief", "link"], N),
    ("routes", "Shows where network traffic goes (the routing table).", ["ip", "route"], N),
    ("default gateway", "Shows your router's address.", ["sh", "-c", "ip route | grep default"], N),
    ("dns servers", "Shows which DNS servers are in use.", ["sh", "-c", "grep -h nameserver /etc/resolv.conf; nmcli dev show 2>/dev/null | grep -i dns"], N),
    ("look up", "Looks up a website's address (DNS).", ["getent", "ahosts", "{}"], N, "look up example.com"),
    ("ping", "Checks whether a computer or website answers, and how fast.", ["ping", "-c", "5", "{}"], N, "ping example.com"),
    ("trace route", "Shows each hop between here and a website.", ["tracepath", "{}"], N, "trace route example.com"),
    ("open ports", "Lists programs listening for network connections.", ["ss", "-tulpn"], N),
    ("connections", "Lists open network connections.", ["ss", "-tunp"], N),
    ("network usage", "Shows bytes sent and received per adapter.", ["ip", "-s", "link"], N),
    ("wifi networks", "Lists Wi-Fi networks in range.", ["nmcli", "device", "wifi", "list"], N),
    ("wifi connect", "Connects to a Wi-Fi network: wifi connect <name> password <password>.", ["nmcli", "device", "wifi", "connect", "{}"], N, "wifi connect HomeWiFi password hunter2", False, "Adds and uses a saved Wi-Fi network."),
    ("wifi on", "Turns Wi-Fi on.", ["nmcli", "radio", "wifi", "on"], N, None, False, "Turns Wi-Fi on."),
    ("wifi off", "Turns Wi-Fi off.", ["nmcli", "radio", "wifi", "off"], N, None, False, "Turns Wi-Fi off.", "You lose Wi-Fi until you turn it back on.", "Yes: wifi on."),
    ("wifi status", "Shows the Wi-Fi connection and signal.", ["nmcli", "-f", "IN-USE,SSID,SIGNAL,RATE,SECURITY", "device", "wifi"], N),
    ("wifi password", "Shows the saved password for the current Wi-Fi network.", ["nmcli", "device", "wifi", "show-password"], N),
    ("saved networks", "Lists saved network connections.", ["nmcli", "connection", "show"], N),
    ("forget network", "Removes a saved network connection.", ["nmcli", "connection", "delete", "{}"], N, "forget network CafeWiFi", False, "Removes a saved connection.", "You'll need the password again.", "No."),
    ("airplane mode on", "Turns off every radio (Wi-Fi, Bluetooth, mobile).", ["rfkill", "block", "all"], N, None, False, "Turns radios off.", "You go offline.", "Yes: airplane mode off."),
    ("airplane mode off", "Turns radios back on.", ["rfkill", "unblock", "all"], N, None, False, "Turns radios on."),
    ("radios", "Shows which radios are on or blocked.", ["rfkill", "list"], N),
    ("network status", "Shows each adapter's connection state.", ["nmcli", "device", "status"], N),
    ("restart networking", "Restarts the network service.", ["systemctl", "restart", "NetworkManager"], N, None, True, "Briefly disconnects.", "Downloads in progress may stop.", "Nothing to undo."),
    ("download", "Downloads a file from a web address into this folder.", ["curl", "-fL", "-O", "--progress-bar", "{}"], N, "download https://example.com/file.zip", False, "Saves a file here."),
    ("web headers", "Shows a website's response headers.", ["curl", "-sI", "{}"], N, "web headers https://example.com"),
    ("website up", "Checks whether a website responds, and how fast.", ["curl", "-s", "-o", "/dev/null", "-w", "HTTP %{http_code} in %{time_total}s\\n", "{}"], N, "website up https://example.com"),
    ("share folder on network", "Shares this folder on your network over HTTP until you press Ctrl+C.", ["python3", "-m", "http.server", "8000"], N, None, False, "Anyone on your network can read this folder while it runs.", "Don't share private folders."),
    ("ssh to", "Opens a secure shell on another computer.", ["ssh", "{}"], N, "ssh to user@server"),
    ("make ssh key", "Makes an SSH key for signing in to servers.", ["ssh-keygen", "-t", "ed25519"], U, None, False, "Creates a key in ~/.ssh."),
    ("hostname", "Shows this computer's network name.", ["hostnamectl"], N),
    # hardware
    ("cpu info", "Shows the processor's model, cores and features.", ["lscpu"], H),
    ("cpu speed", "Shows each core's current speed.", ["sh", "-c", "grep MHz /proc/cpuinfo"], H),
    ("memory info", "Shows memory use in detail.", ["free", "-h", "--si"], H),
    ("memory modules", "Lists the memory sticks installed.", ["dmidecode", "-t", "memory"], H, None, True),
    ("pci devices", "Lists internal devices (graphics, network, sound...).", ["lspci"], H),
    ("usb devices", "Lists USB devices.", ["lsusb"], H),
    ("usb tree", "Shows USB devices as a tree with speeds.", ["lsusb", "-t"], H),
    ("graphics card", "Shows the graphics hardware and its driver.", ["sh", "-c", "lspci -k | grep -A3 -Ei 'vga|3d|display'"], H),
    ("opengl info", "Shows the OpenGL renderer and version.", ["glxinfo", "-B"], H),
    ("vulkan info", "Shows Vulkan support (for games).", ["vulkaninfo", "--summary"], H),
    ("temperatures", "Shows temperatures and fan speeds.", ["sensors"], H, None, False, None, "None.", "Nothing to undo.", ("temps", "how hot")),
    ("battery", "Shows battery charge, health and time left.", ["sh", "-c", "upower -i $(upower -e | grep -m1 BAT) 2>/dev/null || echo 'No battery found.'"], H),
    ("power sources", "Lists batteries and chargers.", ["upower", "--dump"], H),
    ("bios info", "Shows the firmware (BIOS/UEFI) version and date.", ["dmidecode", "-t", "bios"], H, None, True),
    ("motherboard", "Shows the motherboard's maker and model.", ["dmidecode", "-t", "baseboard"], H, None, True),
    ("computer model", "Shows this computer's maker, model and serial number.", ["dmidecode", "-t", "system"], H, None, True),
    ("hardware list", "A full hardware report.", ["lshw", "-short"], H, None, True),
    ("input devices", "Lists keyboards, mice and touchpads.", ["xinput", "list"], H),
    ("kernel modules", "Lists loaded drivers.", ["lsmod"], H),
    ("driver info", "Shows details of a driver.", ["modinfo", "{}"], H, "driver info i915"),
    ("boot messages", "Shows the kernel's messages from this start.", ["dmesg", "--human", "--color=always"], H, None, True),
    ("hardware errors", "Shows kernel errors and warnings from this start.", ["dmesg", "--level=err,warn", "--human"], H, None, True),
    ("firmware boot entries", "Lists the firmware's boot entries.", ["efibootmgr", "-v"], H, None, True),
    ("secure boot status", "Says whether Secure Boot is on.", ["mokutil", "--sb-state"], H),
    ("tpm info", "Shows the security chip (TPM) details.", ["tpm2_getcap", "properties-fixed"], H, None, True),
    ("bluetooth on", "Turns Bluetooth on.", ["bluetoothctl", "power", "on"], H, None, False, "Turns Bluetooth on."),
    ("bluetooth off", "Turns Bluetooth off.", ["bluetoothctl", "power", "off"], H, None, False, "Turns Bluetooth off.", "Connected devices disconnect.", "Yes: bluetooth on."),
    ("bluetooth devices", "Lists paired Bluetooth devices.", ["bluetoothctl", "devices"], H),
    ("bluetooth scan", "Looks for Bluetooth devices nearby for 15 seconds.", ["bluetoothctl", "--timeout", "15", "scan", "on"], H),
    ("bluetooth pair", "Pairs a Bluetooth device by its address.", ["bluetoothctl", "pair", "{}"], H, "bluetooth pair AA:BB:CC:DD:EE:FF", False, "Pairs a device."),
    ("bluetooth connect", "Connects a paired Bluetooth device.", ["bluetoothctl", "connect", "{}"], H, "bluetooth connect AA:BB:CC:DD:EE:FF"),
    ("bluetooth disconnect", "Disconnects a Bluetooth device.", ["bluetoothctl", "disconnect", "{}"], H, "bluetooth disconnect AA:BB:CC:DD:EE:FF"),
    ("bluetooth forget", "Removes a paired Bluetooth device.", ["bluetoothctl", "remove", "{}"], H, "bluetooth forget AA:BB:CC:DD:EE:FF", False, "Unpairs a device.", "You'll need to pair it again.", "No."),
    # storage
    ("drives", "Lists drives and partitions with sizes and where they're mounted.", ["lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINTS,MODEL"], S),
    ("drive ids", "Lists drives' and partitions' IDs (UUIDs).", ["blkid"], S, None, True),
    ("mounted drives", "Shows everything that's mounted, as a tree.", ["findmnt"], S),
    ("space left", "Shows free space on every drive.", ["df", "-h", "-x", "tmpfs", "-x", "devtmpfs", "-x", "squashfs"], S),
    ("drive health", "Shows a drive's SMART health report.", ["smartctl", "-H", "-A", "{}"], S, "drive health /dev/sda", True),
    ("drive full report", "Shows everything a drive reports about itself.", ["smartctl", "-a", "{}"], S, "drive full report /dev/nvme0", True),
    ("drive self test", "Starts a drive's short self-test (about 2 minutes).", ["smartctl", "-t", "short", "{}"], S, "drive self test /dev/sda", True),
    ("nvme drives", "Lists NVMe drives.", ["nvme", "list"], S, None, True),
    ("nvme health", "Shows an NVMe drive's health and wear.", ["nvme", "smart-log", "{}"], S, "nvme health /dev/nvme0", True),
    ("drive speed", "Measures a drive's read speed.", ["hdparm", "-tT", "{}"], S, "drive speed /dev/sda", True),
    ("partitions", "Shows a drive's partition table.", ["parted", "{}", "print"], S, "partitions /dev/sda", True),
    ("trim ssd", "Tells SSDs which space is free, keeping them fast.", ["fstrim", "-av"], S, None, True, "Tells the SSD about free space.", "None."),
    ("check filesystem", "Checks a (not mounted) partition for errors without changing it.", ["fsck", "-n", "{}"], S, "check filesystem /dev/sdb1", True),
    ("eject", "Safely removes a USB drive or disc.", ["udisksctl", "power-off", "-b", "{}"], S, "eject /dev/sdb"),
    ("mount drive", "Mounts a partition (it appears in Files).", ["udisksctl", "mount", "-b", "{}"], S, "mount drive /dev/sdb1"),
    ("unmount drive", "Unmounts a partition.", ["udisksctl", "unmount", "-b", "{}"], S, "unmount drive /dev/sdb1"),
    ("swap info", "Shows swap space, including compressed memory (zram).", ["swapon", "--show"], S),
    ("io stats", "Shows how busy each drive is.", ["cat", "/proc/diskstats"], S),
    # processes
    ("processes", "Lists running programs, busiest first.", ["ps", "aux", "--sort=-%cpu"], P),
    ("memory hogs", "Lists the programs using the most memory.", ["sh", "-c", "ps aux --sort=-%mem | head -15"], P),
    ("cpu hogs", "Lists the programs using the most processor.", ["sh", "-c", "ps aux --sort=-%cpu | head -15"], P),
    ("process tree", "Shows which programs started which.", ["ps", "axjf"], P),
    ("find process", "Finds running programs by name.", ["pgrep", "-af", "{}"], P, "find process firefox"),
    ("live monitor", "A live view of programs and resources.", ["htop"], P),
    ("system summary", "A one-screen summary of this computer.", ["fastfetch"], P),
    ("uptime", "How long the computer has been on, and how busy it is.", ["uptime", "-p"], P),
    ("load average", "The processor load over the last 1, 5 and 15 minutes.", ["cat", "/proc/loadavg"], P),
    ("open files of", "Lists the files a program has open.", ["sh", "-c", 'ls -l /proc/$(pgrep -o "$1")/fd', "-", "{}"], P, "open files of firefox"),
    ("trace program", "Shows every system call a program makes (for debugging).", ["strace", "-f", "{}"], P, "trace program ls"),
    ("time command", "Times how long a program takes.", ["sh", "-c", 'time "$@"', "-", "{}"], P, "time command sleep 1"),
    ("run low priority", "Runs a program without slowing everything else down.", ["nice", "-n", "15", "{}"], P, "run low priority make"),
    ("run on one core", "Runs a program on the first processor core only.", ["taskset", "-c", "0", "{}"], P),
    ("windows list", "Lists open windows.", ["wmctrl", "-l"], P),
    ("logged in users", "Shows who is signed in.", ["w"], U),
    ("sign in history", "Shows recent sign-ins.", ["last", "-n", "20"], U),
    ("my groups", "Lists the groups you belong to.", ["id"], U),
    ("all users", "Lists the accounts on this computer.", ["sh", "-c", "getent passwd | awk -F: '$3>=1000 && $3<60000 {print $1\"  (\"$5\")\"}'"], U),
    ("sessions", "Lists sign-in sessions.", ["loginctl", "list-sessions"], U),
    ("failed sign ins", "Shows recent failed sign-in attempts.", ["journalctl", "-q", "--since", "-7d", "-g", "authentication failure"], U, None, True),
    ("sudo log", "Shows recent administrator commands.", ["journalctl", "-q", "-t", "sudo", "-n", "50"], U, None, True),
    ("firewall status", "Shows the firewall rules.", ["nft", "list", "ruleset"], U, None, True),
    # services and logs
    ("services", "Lists running services.", ["systemctl", "list-units", "--type=service", "--state=running"], V),
    ("failed services", "Lists services that failed to start.", ["systemctl", "--failed"], V),
    ("service status", "Shows a service's status and recent log.", ["systemctl", "status", "{}"], V, "service status bluetooth"),
    ("start service", "Starts a service.", ["systemctl", "start", "{}"], V, "start service bluetooth", True, "Starts a service."),
    ("stop service", "Stops a service.", ["systemctl", "stop", "{}"], V, "stop service bluetooth", True, "Stops a service.", "What depends on it stops working.", "Yes: start service."),
    ("restart service", "Restarts a service.", ["systemctl", "restart", "{}"], V, "restart service bluetooth", True, "Restarts a service."),
    ("enable service", "Starts a service automatically at boot.", ["systemctl", "enable", "--now", "{}"], V, "enable service ssh", True, "Turns a service on at boot.", "None.", "Yes: disable service."),
    ("disable service", "Stops a service starting at boot.", ["systemctl", "disable", "--now", "{}"], V, "disable service ssh", True, "Turns a service off at boot.", "What depends on it stops working.", "Yes: enable service."),
    ("service log", "Shows a service's log.", ["journalctl", "-u", "{}", "-n", "200", "--no-pager"], V, "service log NetworkManager", True),
    ("system log", "Shows the system log, newest last.", ["journalctl", "-n", "300", "--no-pager"], V, None, True),
    ("live log", "Shows new system log lines as they happen.", ["journalctl", "-f"], V, None, True),
    ("errors log", "Shows errors from this start.", ["journalctl", "-b", "-p", "err", "--no-pager"], V, None, True),
    ("previous boot log", "Shows the log from the last time the computer ran.", ["journalctl", "-b", "-1", "-n", "300", "--no-pager"], V, None, True),
    ("boot time", "Shows how long starting up took.", ["systemd-analyze"], V),
    ("slow startup", "Lists what made starting up slow.", ["systemd-analyze", "blame"], V),
    ("startup chain", "Shows the critical chain of the startup.", ["systemd-analyze", "critical-chain"], V),
    ("timers", "Lists scheduled tasks.", ["systemctl", "list-timers"], V),
    ("log size", "Shows how much space logs use.", ["journalctl", "--disk-usage"], V),
    ("shrink logs", "Trims logs to 200 MB.", ["journalctl", "--vacuum-size=200M"], V, None, True, "Deletes old log entries.", "Old logs are gone.", "No."),
    ("installed packages", "Lists installed packages.", ["dpkg-query", "-W", "-f", "${Package}\\t${Version}\\n"], V),
    ("package info", "Shows a package's details.", ["apt-cache", "show", "{}"], V, "package info vlc"),
    ("search packages", "Searches the package catalog.", ["apt-cache", "search", "{}"], V, "search packages video editor"),
    ("package files", "Lists the files a package installed.", ["dpkg", "-L", "{}"], V, "package files mpv"),
    ("which package", "Says which package a file came from.", ["dpkg", "-S", "{}"], V, "which package /usr/bin/mpv"),
    ("upgradable", "Lists packages with updates waiting.", ["apt", "list", "--upgradable"], V),
    ("clean package cache", "Removes downloaded package files.", ["apt-get", "clean"], V, None, True, "Frees disk space.", "None."),
    ("autoremove packages", "Removes packages nothing needs any more.", ["apt-get", "autoremove"], V, None, True, "Removes packages.", "Asks first.", "Reinstall them."),
    ("flatpak list", "Lists installed Flatpak apps.", ["flatpak", "list", "--app"], V),
    ("flatpak search", "Searches Flathub for apps.", ["flatpak", "search", "{}"], V, "flatpak search spotify"),
    ("flatpak install", "Installs an app from Flathub.", ["flatpak", "install", "-y", "flathub", "{}"], V, "flatpak install com.spotify.Client", False, "Installs an app.", "None.", "Yes: flatpak remove."),
    ("flatpak remove", "Removes a Flatpak app.", ["flatpak", "uninstall", "{}"], V, "flatpak remove com.spotify.Client", False, "Removes an app.", "Its data stays unless you also remove it.", "Reinstall it."),
    ("flatpak update", "Updates every Flatpak app.", ["flatpak", "update", "-y"], V, None, False, "Updates apps."),
    ("flatpak cleanup", "Removes unused Flatpak runtimes.", ["flatpak", "uninstall", "--unused", "-y"], V, None, False, "Frees disk space."),
    ("add flathub", "Adds the Flathub app store to Flatpak.", ["flatpak", "remote-add", "--if-not-exists", "--user", "flathub", "https://dl.flathub.org/repo/flathub.flatpakrepo"], V, None, False, "Adds a software source."),
    # display and audio
    ("screens", "Lists monitors with resolutions and refresh rates.", ["xrandr", "--listmonitors"], A),
    ("screen modes", "Lists every resolution and refresh rate each monitor supports.", ["xrandr", "--query"], A),
    ("brightness", "Shows the screen brightness.", ["brightnessctl"], A),
    ("brightness up", "Makes the screen 10% brighter.", ["brightnessctl", "set", "+10%"], A),
    ("brightness down", "Makes the screen 10% dimmer.", ["brightnessctl", "set", "10%-"], A),
    ("set brightness", "Sets the screen brightness, e.g. set brightness 60%.", ["brightnessctl", "set", "{}"], A, "set brightness 60%"),
    ("volume up", "Turns the volume up 5%.", ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+5%"], A),
    ("volume down", "Turns the volume down 5%.", ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-5%"], A),
    ("set volume", "Sets the volume, e.g. set volume 40%.", ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "{}"], A, "set volume 40%"),
    ("mute", "Mutes the sound.", ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"], A),
    ("unmute", "Turns the sound back on.", ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"], A),
    ("mute microphone", "Mutes the microphone.", ["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "1"], A),
    ("unmute microphone", "Unmutes the microphone.", ["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "0"], A),
    ("sound outputs", "Lists speakers and headphones.", ["pactl", "list", "short", "sinks"], A),
    ("sound inputs", "Lists microphones.", ["pactl", "list", "short", "sources"], A),
    ("use sound output", "Switches sound to another output (by name from: sound outputs).", ["pactl", "set-default-sink", "{}"], A, "use sound output alsa_output.usb-headset"),
    ("test speakers", "Plays a test sound on each speaker.", ["speaker-test", "-t", "wav", "-c", "2", "-l", "1"], A),
    ("record audio", "Records from the microphone to recording.wav until Ctrl+C.", ["arecord", "-f", "cd", "recording.wav"], A, None, False, "Creates recording.wav."),
    ("play sound", "Plays an audio or video file in the terminal.", ["mpv", "--no-video", "{}"], M),
    ("play video", "Plays a video.", ["mpv", "{}"], M),
    ("media info", "Shows a media file's format, length and streams.", ["ffprobe", "-hide_banner", "{}"], M),
    ("image info", "Shows an image's size, format and colour details.", ["magick", "identify", "-verbose", "{}"], M),
    ("screenshot now", "Saves a screenshot to Pictures.", ["sh", "-c", "mkdir -p ~/Pictures && maim ~/Pictures/Screenshot-$(date +%F-%H%M%S).png && echo Saved in Pictures."], M, None, False, "Creates an image in Pictures."),
    ("screenshot area", "Snipping tool (also Ctrl+Shift+S): drag a box or click a window; it is copied and saved to Pictures/Screenshots.", ["/usr/lib/mercury/snip", "area"], M, None, False, "Creates an image in Pictures/Screenshots and puts it on the clipboard."),
    ("record screen", "Records the screen to Videos until you press q.", ["sh", "-c", "mkdir -p ~/Videos && ffmpeg -hide_banner -f x11grab -framerate 30 -i $DISPLAY -c:v libx264 -preset veryfast ~/Videos/Recording-$(date +%F-%H%M%S).mp4"], M, None, False, "Creates a video in Videos."),
    ("webcam test", "Shows the webcam picture.", ["mpv", "av://v4l2:/dev/video0", "--profile=low-latency"], M),
    ("copy to clipboard", "Copies a file's text to the clipboard.", ["xclip", "-selection", "clipboard", "{}"], X),
    ("show clipboard", "Shows what's on the clipboard.", ["xclip", "-o", "-selection", "clipboard"], X),
    # development
    ("python", "Opens Python.", ["python3"], D),
    ("run python", "Runs a Python file.", ["python3", "{}"], D, "run python app.py"),
    ("compile c", "Compiles a C file into a program: compile c hello.c.", ["sh", "-c", 'gcc -O2 -Wall -o "${1%.c}" "$1" && echo "Built ${1%.c}"', "-", "{}"], D, "compile c hello.c", False, "Creates a program."),
    ("compile c++", "Compiles a C++ file into a program.", ["sh", "-c", 'g++ -O2 -Wall -o "${1%.*}" "$1" && echo "Built ${1%.*}"', "-", "{}"], D, "compile c++ hello.cpp", False, "Creates a program."),
    ("make", "Builds the project here with its Makefile.", ["make", "-j"], D, None, False, "Builds files here."),
    ("serve here", "Serves this folder as a website on http://localhost:8000.", ["python3", "-m", "http.server", "8000", "--bind", "127.0.0.1"], D),
    ("json from csv", "Turns a CSV file into JSON.", ["python3", "-c", "import csv,json,sys; print(json.dumps(list(csv.DictReader(open(sys.argv[1]))), indent=1))", "{}"], D),
    ("count code lines", "Counts lines of code below this folder by file type.", ["sh", "-c", "find . -type f \\( -name '*.py' -o -name '*.c' -o -name '*.h' -o -name '*.js' -o -name '*.ts' -o -name '*.rs' -o -name '*.go' -o -name '*.java' -o -name '*.cpp' -o -name '*.sh' \\) -not -path '*/.git/*' | sed 's/.*\\.//' | sort | uniq -c | sort -nr"], D),
    ("environment", "Shows environment variables.", ["env"], D),
    ("which program", "Shows where a program is installed.", ["sh", "-c", 'command -v "$1" || echo "Not installed: $1"', "-", "{}"], D, "which program python3"),
    ("library deps", "Lists the libraries a program needs.", ["ldd", "{}"], D, "library deps /usr/bin/mpv"),
    ("ports in use", "Lists listening ports and their programs.", ["ss", "-ltnp"], D),
    ("http get", "Fetches a web address and shows the response.", ["curl", "-s", "{}"], D, "http get https://example.com"),
]
GIT = [("status", "Shows what's changed in this git project."), ("log", "Shows the commit history."), ("diff", "Shows changes not yet committed."), ("branch", "Lists branches."),
       ("pull", "Downloads and merges changes."), ("push", "Uploads your commits."), ("fetch", "Downloads changes without merging."), ("stash", "Puts uncommitted changes aside."),
       ("stash pop", "Brings set-aside changes back."), ("stash list", "Lists set-aside changes."), ("remote -v", "Lists remotes."), ("tag", "Lists tags."), ("shortlog -sn", "Counts commits per author."),
       ("log --oneline --graph --all", "Shows the history as a graph."), ("blame", "Shows who last changed each line of a file."), ("show", "Shows the last commit."), ("reflog", "Shows where HEAD has been (to undo mistakes)."),
       ("clean -n", "Lists untracked files that clean would remove."), ("init", "Makes this folder a git project."), ("clone", "Copies a git project from a web address."), ("add", "Stages files for the next commit."),
       ("commit", "Commits staged changes."), ("checkout", "Switches branch or restores a file."), ("switch", "Switches to another branch."), ("merge", "Merges another branch into this one."),
       ("rebase", "Replays your commits on top of another branch."), ("restore", "Restores a file to its last committed state."), ("cherry-pick", "Copies one commit onto this branch."),
       ("revert", "Makes a commit that undoes another."), ("bisect", "Finds the commit that introduced a bug."), ("grep", "Searches tracked files."), ("ls-files", "Lists tracked files."),
       ("describe --tags", "Names this commit by its nearest tag."), ("config --list", "Shows git settings."), ("gc", "Tidies and compresses the project's history."), ("count-objects -vH", "Shows how big the project's history is."),
       ("worktree list", "Lists worktrees."), ("submodule status", "Lists submodules."), ("archive", "Packs a commit into a zip or tar file."), ("format-patch", "Turns commits into patch files.")]
for sub, what in GIT:
    t = ["git"] + sub.split(); name = "git " + sub.split()[0] if sub.split()[0] not in ("log", "stash", "remote", "clean") else "git " + sub
    tool(name.replace(" --oneline --graph --all", " graph").replace(" -v", "s").replace(" -n", " preview"), what, t, G,
         changes=None if sub.split()[0] in ("status", "log", "diff", "branch", "fetch", "tag", "shortlog", "show", "reflog", "blame", "grep", "ls-files", "describe", "config", "count-objects", "worktree", "submodule", "remote", "clean") else "Changes this git project.")
for row in TOOLS:
    name, what, t, group, *rest = row; tool(name, what, t, group, *rest)

# ---- media and image conversions (ffmpeg, ImageMagick)
def _convert(m, a, ext, kind):
    src = a.strip()
    if not src or not os.path.exists(os.path.expanduser(src)): raise MercuryError(f"Please name a {kind} file that exists.", f"convert to {ext} holiday.mov")
    src = os.path.expanduser(src); dst = os.path.splitext(src)[0] + "." + ext
    if os.path.exists(dst): raise MercuryError(f"{dst} already exists; move or rename it first.", "")
    argv = ["magick", src, dst] if kind == "image" else ["ffmpeg", "-hide_banner", "-i", src] + (["-vn"] if kind == "audio" else []) + (["-vf", "fps=12,scale=640:-1:flags=lanczos"] if ext == "gif" else []) + [dst]
    m.tty(argv); m.say(f"Saved {dst}")
for kind, exts in (("video", ("mp4", "mkv", "webm", "mov", "avi", "gif")), ("audio", ("mp3", "ogg", "flac", "wav", "m4a", "opus", "aac")), ("image", ("png", "jpg", "webp", "gif", "bmp", "tiff", "ico", "avif", "pdf"))):
    for ext in exts:
        n = f"convert {kind} to {ext}"
        if _new(n): C(n, f"Makes a .{ext} copy of a {kind} file next to it.", lambda m, a, ext=ext, kind=kind: _convert(m, a, ext, kind), group="Media", rank=720,
                      example=f"{n} holiday.{'mov' if kind == 'video' else 'wav' if kind == 'audio' else 'heic'}", changes="Creates a new file; the original is kept.", tech="ffmpeg / ImageMagick")
IMG = [("resize image to half", ["-resize", "50%"]), ("resize image to quarter", ["-resize", "25%"]), ("resize image to double", ["-resize", "200%"]), ("resize image to 1080p", ["-resize", "1920x1080>"]),
       ("resize image to 4k", ["-resize", "3840x2160>"]), ("make thumbnail", ["-thumbnail", "256x256"]), ("rotate image right", ["-rotate", "90"]), ("rotate image left", ["-rotate", "-90"]),
       ("rotate image upside down", ["-rotate", "180"]), ("flip image", ["-flip"]), ("mirror image", ["-flop"]), ("black and white image", ["-colorspace", "Gray"]), ("sepia image", ["-sepia-tone", "80%"]),
       ("blur image", ["-blur", "0x6"]), ("sharpen image", ["-sharpen", "0x1.5"]), ("invert image", ["-negate"]), ("strip image metadata", ["-strip"]), ("square crop image", ["-gravity", "center", "-extent", "%[fx:min(w,h)]x%[fx:min(w,h)]"]),
       ("compress image", ["-quality", "75"]), ("auto fix image", ["-auto-level", "-auto-gamma"]), ("round image corners", ["(", "+clone", "-alpha", "extract", "-draw", "fill black polygon 0,0 0,30 30,0 fill white circle 30,30 30,0", "(", "+clone", "-flip", ")", "-compose", "Multiply", "-composite", "(", "+clone", "-flop", ")", "-compose", "Multiply", "-composite", ")", "-alpha", "off", "-compose", "CopyOpacity", "-composite"])]
IMG_WHAT = {"resize image to half": "half the width and height", "resize image to quarter": "a quarter of the width and height", "resize image to double": "twice the width and height",
            "resize image to 1080p": "shrunk to fit 1920×1080", "resize image to 4k": "shrunk to fit 3840×2160", "make thumbnail": "as a 256-pixel thumbnail", "rotate image right": "turned a quarter turn clockwise",
            "rotate image left": "turned a quarter turn anticlockwise", "rotate image upside down": "turned upside down", "flip image": "flipped top to bottom", "mirror image": "mirrored left to right",
            "black and white image": "in black and white", "sepia image": "in sepia tones", "blur image": "blurred", "sharpen image": "sharpened", "invert image": "with its colours inverted",
            "strip image metadata": "without location and camera details", "square crop image": "cropped to a centred square", "compress image": "at a smaller file size",
            "auto fix image": "with levels and brightness corrected automatically", "round image corners": "with rounded corners (as PNG)"}
def _img(m, a, ops, name):
    src = a.strip()
    if not src or not os.path.exists(os.path.expanduser(src)): raise MercuryError("Please name an image file that exists.", f"{name} photo.jpg")
    src = os.path.expanduser(src); base, ext = os.path.splitext(src); dst = f"{base}-{name.split()[0]}{'.png' if 'corners' in name else ext}"
    m.tty(["magick", src] + ops + [dst]); m.say(f"Saved {dst}")
for name, ops in IMG:
    if _new(name): C(name, f"Saves a copy of an image {IMG_WHAT[name]}; the original is kept.", lambda m, a, ops=ops, name=name: _img(m, a, ops, name), group="Media", rank=730, example=f"{name} photo.jpg", changes="Creates a new image; the original is kept.", tech="ImageMagick " + " ".join(ops))
VID = [("extract audio", ["-vn", "-acodec", "copy"], ".m4a", "Saves a video's soundtrack as its own audio file."), ("mute video", ["-an", "-c:v", "copy"], "-muted", "Saves a copy of a video without sound."),
       ("compress video", ["-c:v", "libx264", "-crf", "28", "-preset", "medium", "-c:a", "aac", "-b:a", "128k"], "-small", "Saves a much smaller copy of a video, for sharing."),
       ("video to 720p", ["-vf", "scale=-2:720", "-c:a", "copy"], "-720p", "Saves a 720p copy of a video."), ("video to 1080p", ["-vf", "scale=-2:1080", "-c:a", "copy"], "-1080p", "Saves a 1080p copy of a video."),
       ("speed up video", ["-filter:v", "setpts=0.5*PTS", "-filter:a", "atempo=2"], "-2x", "Saves a copy that plays twice as fast."), ("slow down video", ["-filter:v", "setpts=2*PTS", "-filter:a", "atempo=0.5"], "-half", "Saves a copy that plays at half speed."),
       ("rotate video", ["-vf", "transpose=1"], "-rotated", "Saves a copy turned a quarter turn clockwise."), ("reverse video", ["-vf", "reverse", "-af", "areverse"], "-reversed", "Saves a copy that plays backwards (short clips)."),
       ("video thumbnail", ["-ss", "00:00:03", "-frames:v", "1"], ".jpg", "Saves a picture from 3 seconds into a video."), ("normalize audio", ["-af", "loudnorm"], "-normalized", "Saves a copy with even, standard loudness."),
       ("audio to mono", ["-ac", "1"], "-mono", "Saves a one-channel (mono) copy."), ("stabilize video", ["-vf", "deshake"], "-stable", "Saves a copy with camera shake smoothed out.")]
def _vid(m, a, ops, suf, name):
    src = a.strip()
    if not src or not os.path.exists(os.path.expanduser(src)): raise MercuryError("Please name a media file that exists.", f"{name} clip.mp4")
    src = os.path.expanduser(src); base, ext = os.path.splitext(src); dst = base + suf if suf.startswith(".") else base + suf + ext
    m.tty(["ffmpeg", "-hide_banner", "-i", src] + ops + [dst]); m.say(f"Saved {dst}")
for name, ops, suf, what in VID:
    if _new(name): C(name, what, lambda m, a, ops=ops, suf=suf, name=name: _vid(m, a, ops, suf, name), group="Media", rank=730, example=f"{name} clip.mp4", changes="Creates a new file; the original is kept.", tech="ffmpeg " + " ".join(ops))
ARC = [("zip", ["zip", "-r"], ".zip"), ("tar.gz", ["tar", "czf"], ".tar.gz"), ("tar.xz", ["tar", "cJf"], ".tar.xz"), ("tar.zst", ["tar", "--zstd", "-cf"], ".tar.zst"), ("7z", ["7z", "a"], ".7z")]
def _pack(m, a, t, ext):
    src = a.strip().rstrip("/")
    if not src or not os.path.exists(os.path.expanduser(src)): raise MercuryError("Please name a file or folder that exists.", f"compress to {ext.lstrip('.')} Photos")
    src = os.path.expanduser(src); m.tty(t + [src + ext, src]); m.say(f"Saved {src + ext}")
for fmt, t, ext in ARC:
    n = f"compress to {fmt}"
    if _new(n): C(n, f"Packs a file or folder into a {ext} archive.", lambda m, a, t=t, ext=ext: _pack(m, a, t, ext), group="Files and folders", rank=725, example=f"{n} Photos", changes="Creates an archive; the original is kept.")
tool("archive contents", "Lists what's inside an archive.", ["bsdtar", "-tvf", "{}"], F, "archive contents photos.zip")
tool("test archive", "Checks an archive isn't damaged.", ["7z", "t", "{}"], F, "test archive photos.7z")
tool("extract here", "Unpacks an archive into this folder.", ["bsdtar", "-xvf", "{}"], F, "extract here photos.zip", False, "Creates files here.")

# ---- unit conversions: "km to miles 5"
UNITS = {
    "length": {"mm": .001, "cm": .01, "m": 1, "km": 1000, "inches": .0254, "feet": .3048, "yards": .9144, "miles": 1609.344, "nautical miles": 1852},
    "mass": {"mg": 1e-6, "g": .001, "kg": 1, "tonnes": 1000, "ounces": .028349523125, "pounds": .45359237, "stone": 6.35029318},
    "volume": {"ml": .001, "litres": 1, "teaspoons": .00492892159375, "tablespoons": .01478676478125, "cups": .2365882365, "fluid ounces": .0295735295625, "pints": .473176473, "quarts": .946352946, "gallons": 3.785411784},
    "data": {"bytes": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "tib": 1024 ** 4},
    "time": {"milliseconds": .001, "seconds": 1, "minutes": 60, "hours": 3600, "days": 86400, "weeks": 604800, "years": 31557600},
    "speed": {"m/s": 1, "km/h": 1 / 3.6, "mph": .44704, "knots": .514444},
    "area": {"cm2": 1e-4, "m2": 1, "km2": 1e6, "hectares": 1e4, "acres": 4046.8564224, "sq feet": .09290304, "sq miles": 2589988.110336},
    "energy": {"joules": 1, "kj": 1000, "calories": 4.184, "kcal": 4184, "wh": 3600, "kwh": 3.6e6},
    "pressure": {"pa": 1, "kpa": 1000, "bar": 1e5, "psi": 6894.757293168, "atm": 101325},
}
def _num(a, example):
    try: return float(a.strip().replace(",", "")) if a.strip() else 1.0
    except ValueError: raise MercuryError("Please give a number.", example)
def _fmt(x): return f"{x:,.6g}" if abs(x) < 1e15 else f"{x:.6e}"
for kind, us in UNITS.items():
    for u1, f1 in us.items():
        for u2, f2 in us.items():
            if u1 == u2: continue
            n = f"{u1} to {u2}"
            if _new(n): C(n, f"Converts {kind}: {u1} to {u2}.", lambda m, a, u1=u1, u2=u2, f1=f1, f2=f2, n=n: m.say(f"{_fmt(_num(a, n + ' 5'))} {u1} = {_fmt(_num(a, n + ' 5') * f1 / f2)} {u2}"),
                          group="Conversions", rank=800, example=f"{n} 5")
TEMP = {"celsius": (lambda c: c, lambda c: c), "fahrenheit": (lambda f: (f - 32) * 5 / 9, lambda c: c * 9 / 5 + 32), "kelvin": (lambda k: k - 273.15, lambda c: c + 273.15)}
for t1, (to_c, _) in TEMP.items():
    for t2, (_, from_c) in TEMP.items():
        if t1 == t2: continue
        n = f"{t1} to {t2}"
        if _new(n): C(n, f"Converts temperature: {t1} to {t2}.", lambda m, a, t1=t1, t2=t2, to_c=to_c, from_c=from_c, n=n: m.say(f"{_fmt(_num(a, n + ' 20'))}° {t1} = {_fmt(from_c(to_c(_num(a, n + ' 20'))))}° {t2}"), group="Conversions", rank=800, example=f"{n} 20")

# ---- world clock: "time in tokyo"
def _clock(m, a, zone):
    now = datetime.datetime.now(zoneinfo.ZoneInfo(zone)); here = datetime.datetime.now().astimezone()
    diff = (now.utcoffset() - here.utcoffset()).total_seconds() / 3600
    m.say(f"{now.strftime('%-I:%M %p, %A %B %-d')} in {zone.split('/')[-1].replace('_', ' ')} ({zone}); "
          + ("same time as here." if diff == 0 else f"{abs(diff):g} hour{'s' if abs(diff) != 1 else ''} {'ahead of' if diff > 0 else 'behind'} you."))
try: ZONES = sorted(z for z in zoneinfo.available_timezones() if "/" in z and z.split("/")[0] in ("Africa", "America", "Antarctica", "Asia", "Atlantic", "Australia", "Europe", "Indian", "Pacific") and not z.startswith("America/Argentina/ComodRivadavia"))
except Exception: ZONES = []
for z in ZONES:
    city = z.split("/")[-1].replace("_", " ").lower(); n = f"time in {city}"
    if _new(n): C(n, f"Shows the time in {city.title()}.", lambda m, a, z=z: _clock(m, a, z), group="World clock", rank=900, example=n)

# ---- every Settings page by name (apps open through the existing "open" command)
PAGES = ["personalization", "display", "sound", "network", "bluetooth", "devices", "storage", "applications", "accounts", "security", "privacy", "accessibility", "power", "updates", "datetime", "system", "recovery", "developer"]
for p in PAGES:
    nice = {"datetime": "date and time", "system": "system information", "developer": "developer"}.get(p, p)
    n = f"{nice} settings"
    if _new(n): C(n, f"Opens Settings at {nice.title()}.", lambda m, a, p=p: _launch_page(m, p), group="Settings", rank=660, example=n, takes_args=False)
def _launch_page(m, p):
    import subprocess; subprocess.Popen(["trident-settings", "--page", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True); m.say("Opening Settings.")

# ---- desktop settings from the terminal (the same files Settings writes)
import json, subprocess
_CFG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mercury")
def _jset(fname, **kw):
    p = os.path.join(_CFG, fname)
    try:
        with open(p) as f: d = json.load(f)
    except (OSError, ValueError): d = {}
    d.update(kw); os.makedirs(_CFG, exist_ok=True)
    with open(p + ".tmp", "w") as f: json.dump(d, f)
    os.replace(p + ".tmp", p); return d
def _shell_restart():
    subprocess.run(["pkill", "-f", "trident.shell"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)   # the session restarts the shell, which reads the new settings
def _s(name, what, fn, ex=None, note="Takes effect now.", restart=False):
    if not _new(name): return
    def run(m, a, fn=fn, restart=restart):
        fn(); m.say(note)
        if restart: _shell_restart()
    C(name, what, run, group="Settings", rank=610, example=ex or name, takes_args=False, changes="Your desktop settings.", reversible="Yes: change it back the same way or in Settings.")
for mode in ("full", "balanced", "lightweight", "automatic"):
    _s(f"performance mode {mode}", f"Uses the {mode} performance mode from your next sign-in.", lambda mode=mode: _jset("shell.json", performance="auto" if mode == "automatic" else mode), note="Saved. Sign out and back in to switch modes.")
for pct in (80, 90, 100, 110, 125, 150, 175, 200):
    _s(f"interface size {pct}%", f"Makes buttons and text {pct}% of normal size.", lambda pct=pct: _jset("shell.json", ui_size=pct / 100), note="Saved. Apps you open now use the new size.", restart=True)
for mins in (1, 2, 5, 10, 15, 30, 60):
    _s(f"lock after {mins} minute{'s' if mins > 1 else ''}", f"Locks the screen after {mins} minute{'s' if mins > 1 else ''} without use.", lambda mins=mins: _jset("shell.json", lock_minutes=mins), restart=True)
_s("never lock automatically", "Stops the screen locking by itself.", lambda: _jset("shell.json", lock_minutes=0), restart=True)
for key, label in (("ctrl_r_rotates", "ctrl r rotates the screen"), ("desktop_icons", "desktop icons"), ("start_recommended", "recommended in start"), ("start_story", "story of the day"), ("autohide_always", "always hide the taskbar")):
    _s(f"{label} on", f"Turns {label} on.", lambda key=key: _jset("shell.json", **{key: True}), restart=True)
    _s(f"{label} off", f"Turns {label} off.", lambda key=key: _jset("shell.json", **{key: False}), restart=True)
def _fx(k, on):
    d = _jset("shell.json"); fx = d.get("effects", {}); fx[k] = on; _jset("shell.json", effects=fx)
    subprocess.run(["kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", f"{k}Enabled", "true" if on else "false"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["dbus-send", "--session", "--type=method_call", "--dest=org.kde.KWin", "/Effects", "org.kde.kwin.Effects." + ("loadEffect" if on else "unloadEffect"), "string:" + k], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)   # one effect, not a whole-KWin reload
for k, label in (("wobblywindows", "wobbly windows"), ("mercuryfall", "break apart on close"), ("magiclamp", "magic lamp"), ("blur", "blur"), ("translucency", "translucent moving windows"),
                 ("diminactive", "dim inactive windows"), ("zoom", "screen zoom"), ("kwin4_effect_squash", "squash minimise"), ("sheet", "sheet dialogs"), ("slidingpopups", "sliding popups"),
                 ("glide", "glide windows"), ("kwin4_effect_scale", "scale windows"), ("mouseclick", "show mouse clicks"), ("trackmouse", "find the pointer"), ("shakecursor", "shake to find the pointer")):
    _s(f"{label} on", f"Turns the {label} effect on (Full mode).", lambda k=k: _fx(k, True), note="Done. Effects show in Full performance mode.")
    _s(f"{label} off", f"Turns the {label} effect off.", lambda k=k: _fx(k, False), note="Done.")
for g in (0, 20, 40, 50, 65, 80, 100):
    _s(f"glass {g}%", f"Sets how much glass surfaces show ({g}%: {'solid' if g == 0 else 'clearest' if g == 100 else 'in between'}).", lambda g=g: _jset("aquatica.json", glass=g), note="Saved. Open apps update when reopened.", restart=True)
ACCENTS = {"blue": "#0a84ff", "purple": "#bf5af2", "pink": "#ff375f", "red": "#ff453a", "orange": "#ff9f0a", "yellow": "#ffd60a", "green": "#30d158", "mint": "#63e6e2", "teal": "#40c8e0", "indigo": "#5e5ce6", "graphite": "#8e8e93"}
for n, hexv in ACCENTS.items():
    _s(f"accent {n}", f"Uses {n} as the accent colour.", lambda hexv=hexv: _jset("aquatica.json", accent=hexv), restart=True)
    _s(f"icons {n}", f"Tints the taskbar and start icons {n}.", lambda hexv=hexv: _jset("aquatica.json", icon_color=hexv), restart=True)
_s("icons original colours", "Shows icons in their own colours.", lambda: _jset("aquatica.json", icon_color="original"), restart=True)
_s("icons white", "Tints the taskbar and start icons white.", lambda: _jset("aquatica.json", icon_color="#ffffff"), restart=True)
_s("center taskbar icons", "Centres the taskbar icons.", lambda: _jset("aquatica.json", center_icons=True), restart=True)
_s("left taskbar icons", "Puts the taskbar icons on the left.", lambda: _jset("aquatica.json", center_icons=False), restart=True)
for p in ("performance", "balanced", "power-saver"):
    tool(f"power profile {p.replace('-', ' ')}", f"Switches the power profile to {p}.", ["powerprofilesctl", "set", p], "Power", changes="The power profile.", reversible="Yes: pick another profile.")
tool("power profile", "Shows the current power profile.", ["powerprofilesctl", "get"], "Power")
LAYOUTS = {"us": "US English", "gb": "UK English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese", "br": "Brazilian", "nl": "Dutch", "se": "Swedish", "no": "Norwegian",
           "dk": "Danish", "fi": "Finnish", "pl": "Polish", "ru": "Russian", "ua": "Ukrainian", "jp": "Japanese", "ch": "Swiss", "ca": "Canadian", "tr": "Turkish", "gr": "Greek", "cz": "Czech", "hu": "Hungarian", "kr": "Korean"}
for code, lang in LAYOUTS.items():
    tool(f"keyboard {lang.lower()}", f"Switches the keyboard layout to {lang} for this session.", ["setxkbmap", code], "Settings", changes="The keyboard layout until you sign out.", reversible="Yes: keyboard us english.")

# ---- number bases, text, maths and dates on typed input
import hashlib, html, math, statistics, urllib.parse, codecs, re as _re
def _calc(name, what, fn, ex, group):
    if not _new(name): return
    def run(m, a, fn=fn, ex=ex):
        if not a.strip(): raise MercuryError("Please say what to use it on.", ex)
        try: m.say(str(fn(a.strip())))
        except (ValueError, ArithmeticError, OverflowError) as e: raise MercuryError(f"That doesn't work here: {e}.", ex)
    C(name, what, run, group=group, rank=820, example=ex)
BASES = {"binary": 2, "octal": 8, "decimal": 10, "hex": 16}
FMT = {2: lambda n: bin(n)[2:] if n >= 0 else "-" + bin(n)[3:], 8: lambda n: oct(n).replace("0o", ""), 10: str, 16: lambda n: format(n, "x")}
for b1, r1 in BASES.items():
    for b2, r2 in BASES.items():
        if r1 != r2: _calc(f"{b1} to {b2}", f"Converts a {b1} number to {b2}.", lambda a, r1=r1, r2=r2: FMT[r2](int(a.replace(" ", "").removeprefix("0x").removeprefix("0b"), r1)), f"{b1} to {b2} {'1010' if r1 == 2 else '17' if r1 == 8 else '255' if r1 == 10 else 'ff'}", "Conversions")
T = "Text and editing"
TEXT = [("uppercase", "Shows text in CAPITALS.", str.upper), ("lowercase", "Shows text in lower case.", str.lower), ("title case", "Shows Text With Capitals.", str.title),
        ("reverse text", "Shows text backwards.", lambda s: s[::-1]), ("count characters", "Counts the characters in text.", len), ("count words", "Counts the words in text.", lambda s: len(s.split())),
        ("slugify", "Makes text into-a-web-address-friendly-slug.", lambda s: _re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")), ("url encode", "Encodes text for a web address.", urllib.parse.quote),
        ("url decode", "Decodes %-encoded text from a web address.", urllib.parse.unquote), ("html escape", "Escapes <, > and & for HTML.", html.escape), ("html unescape", "Turns &amp; and friends back into characters.", html.unescape),
        ("rot13", "Shifts letters 13 places (and back).", lambda s: codecs.encode(s, "rot13")), ("text to binary", "Shows text as bytes in binary.", lambda s: " ".join(format(b, "08b") for b in s.encode())),
        ("text to hex", "Shows text as bytes in hex.", lambda s: s.encode().hex(" ")), ("hex to text", "Turns hex bytes back into text.", lambda s: bytes.fromhex(s).decode(errors="replace")),
        ("md5 of text", "The MD5 hash of some text.", lambda s: hashlib.md5(s.encode()).hexdigest()), ("sha256 of text", "The SHA-256 hash of some text.", lambda s: hashlib.sha256(s.encode()).hexdigest()),
        ("sha1 of text", "The SHA-1 hash of some text.", lambda s: hashlib.sha1(s.encode()).hexdigest()), ("base64 of text", "Encodes some text as base64.", lambda s: codecs.encode(s.encode(), "base64").decode().strip()),
        ("spongebob case", "sHoWs TeXt LiKe ThIs.", lambda s: "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(s)))]
for n, w, fn in TEXT: _calc(n, w, fn, f"{n} hello world", T)
def _nums(s): return [float(x) for x in _re.split(r"[\s,]+", s) if x]
def _int(s): return int(float(s))
def _prime(n):
    n = _int(n)
    if n < 2: return f"{n} isn't prime."
    for p in range(2, math.isqrt(n) + 1):
        if n % p == 0: return f"{n} isn't prime: {p} × {n // p}."
    return f"{n} is prime."
def _factors(n):
    n = _int(n); out, p = [], 2
    if n < 2 or n > 10 ** 15: raise ValueError("give a whole number from 2 to 10^15")
    while p * p <= n:
        while n % p == 0: out.append(p); n //= p
        p += 1
    return " × ".join(map(str, out + ([n] if n > 1 else [])))
MATH = [("square root", "The square root of a number.", lambda s: _fmt(math.sqrt(float(s))), "square root 2"), ("cube root", "The cube root of a number.", lambda s: _fmt(math.copysign(abs(float(s)) ** (1 / 3), float(s))), "cube root 27"),
        ("factorial", "n! for a whole number up to 1000.", lambda s: math.factorial(_int(s)) if _int(s) <= 1000 else (_ for _ in ()).throw(ValueError("1000 is the limit")), "factorial 10"),
        ("is prime", "Says whether a whole number is prime.", _prime, "is prime 97"), ("prime factors", "Splits a whole number into primes.", _factors, "prime factors 360"),
        ("gcd of", "The greatest common divisor of whole numbers.", lambda s: math.gcd(*map(int, _nums(s))), "gcd of 12 18"), ("lcm of", "The least common multiple of whole numbers.", lambda s: math.lcm(*map(int, _nums(s))), "lcm of 4 6"),
        ("sum of", "Adds up numbers.", lambda s: _fmt(sum(_nums(s))), "sum of 3 4 5"), ("average of", "The mean of numbers.", lambda s: _fmt(statistics.mean(_nums(s))), "average of 3 4 5"),
        ("median of", "The middle value of numbers.", lambda s: _fmt(statistics.median(_nums(s))), "median of 1 9 3"), ("std dev of", "The standard deviation of numbers.", lambda s: _fmt(statistics.stdev(_nums(s))), "std dev of 2 4 4 4 5 5 7 9"),
        ("percent of", "x percent of y: percent of 15 200.", lambda s: _fmt(_nums(s)[0] * _nums(s)[1] / 100), "percent of 15 200"), ("percent change", "The % change from one number to another.", lambda s: f"{_fmt((_nums(s)[1] - _nums(s)[0]) / _nums(s)[0] * 100)}%", "percent change 80 100"),
        ("tip", "A 15%, 18% and 20% tip on an amount.", lambda s: "  ".join(f"{p}%: {float(s) * p / 100:.2f} (total {float(s) * (1 + p / 100):.2f})" for p in (15, 18, 20)), "tip 42.50"),
        ("round number", "Rounds a number to whole.", lambda s: round(float(s)), "round number 2.5")]
for n, w, fn, ex in MATH: _calc(n, w, fn, ex, "Maths")
def _date(s): return datetime.date.fromisoformat(s.strip())
DATES = [("days until", "Days from today until a date (YYYY-MM-DD).", lambda s: f"{(_date(s) - datetime.date.today()).days} days.", "days until 2027-01-01"),
         ("days since", "Days from a date (YYYY-MM-DD) until today.", lambda s: f"{(datetime.date.today() - _date(s)).days} days.", "days since 2000-01-01"),
         ("day of week", "The weekday of a date (YYYY-MM-DD).", lambda s: _date(s).strftime("%A"), "day of week 1969-07-20"),
         ("week number", "The ISO week number of a date (YYYY-MM-DD).", lambda s: f"Week {_date(s).isocalendar().week}", "week number 2026-11-09"),
         ("from unix time", "Turns a Unix timestamp into a date and time.", lambda s: datetime.datetime.fromtimestamp(float(s)).astimezone().strftime("%A %-d %B %Y, %H:%M:%S %Z"), "from unix time 1700000000"),
         ("leap year", "Says whether a year is a leap year.", lambda s: f"{_int(s)} {'is' if (_int(s) % 4 == 0 and _int(s) % 100 != 0) or _int(s) % 400 == 0 else 'is not'} a leap year.", "leap year 2028"),
         ("age from", "How old someone born on a date (YYYY-MM-DD) is.", lambda s: (lambda b, t: f"{t.year - b.year - ((t.month, t.day) < (b.month, b.day))} years old.")(_date(s), datetime.date.today()), "age from 2000-05-17")]
for n, w, fn, ex in DATES: _calc(n, w, fn, ex, "Date and time")
if _new("unix time"): C("unix time", "Shows the current Unix timestamp.", lambda m, a: m.say(str(int(datetime.datetime.now().timestamp()))), group="Date and time", rank=820, takes_args=False)

# ---- games
def _gaming_check(m, a):
    def ok(argv):
        try: return subprocess.run(argv, capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired): return None
    rows = []
    v = ok(["vulkaninfo", "--summary"]); gpus = _re.findall(r"deviceName\s*=\s*(.+)", v.stdout) if v and v.returncode == 0 else []
    hw = [g.strip() for g in gpus if not _re.search(r"llvmpipe|lavapipe|swiftshader", g, _re.I)]
    rows.append(("Vulkan (DXVK, VKD3D, Proton)", bool(hw), ", ".join(hw) if hw else "software only (llvmpipe): games will be very slow; check the graphics driver" if gpus else "not working: check the graphics driver"))
    arch = ok(["dpkg", "--print-foreign-architectures"]); rows.append(("32-bit support", bool(arch and "i386" in arch.stdout), "i386 enabled" if arch and "i386" in arch.stdout else "run: sudo dpkg --add-architecture i386"))
    rows.append(("Steam", bool(shutil.which("steam")), "installed" if shutil.which("steam") else "install steam"))
    w = ok(["wine", "--version"]); rows.append(("Wine", bool(w and w.returncode == 0), w.stdout.strip() if w and w.returncode == 0 else "install wine"))
    fr = ok(["flatpak", "remotes"]); rows.append(("Flathub", bool(fr and "flathub" in fr.stdout), "ready" if fr and "flathub" in fr.stdout else "add flathub"))
    fl = ok(["flatpak", "list", "--app", "--columns=application"]); apps = fl.stdout.split() if fl else []
    for name, app in (("Heroic (Epic, GOG)", "com.heroicgameslauncher.hgl"), ("Lutris", "net.lutris.Lutris"), ("Bottles", "com.usebottles.bottles")):
        rows.append((name, app in apps, "installed" if app in apps else f"install {name.split()[0].lower()}"))
    rows.append(("GameMode", bool(shutil.which("gamemoderun")), "installed" if shutil.which("gamemoderun") else "install gamemode"))
    for name, good, note in rows: m.say(f"  {'✓' if good else '·'} {name:<30} {note}")
    m.say("Games whose anti-cheat refuses Linux and Proton (for example Fortnite, Valorant, Rainbow Six Siege) can't run on Mercury. Check a game on protondb.com.")
C("gaming check", "Shows what's ready for games: Vulkan, 32-bit support, Steam, Wine, Flathub, Heroic, Lutris, Bottles and GameMode.", _gaming_check, group="Games", rank=600, takes_args=False, aliases=tuple(x for x in ("game check", "can i game", "games ready") if _new(x)))
# ---------------------------------------------------------------- Quicksilver (Handoff, tabs on other devices)
def _handoff():
    try: from trident import quicksilver_link as QL; return QL
    except ImportError: raise MercuryError("Quicksilver isn't available here.")
def _continue(m, a):
    QL = _handoff(); h = QL.handoff()
    if not h: m.say("Nothing to continue: no open Quicksilver tabs here or on your other signed-in devices."); return
    t, u, where = h[0]; QL.open_url(u); m.say(f"Opened {t} (from {where}) in Quicksilver.")
def _tabs(m, a):
    h = _handoff().handoff()
    m.say("\n".join(f"  {where}: {t}\n    {u}" for t, u, where in h) if h else "No open Quicksilver tabs here or on your other signed-in devices.")
for n, w, f, al in (("continue browsing", "Opens the last page you were on, here or on another device signed in to Cinnabar (Handoff).", _continue, ("handoff",)),
                    ("show my tabs", "Lists your open Quicksilver tabs on this computer and your other signed-in devices.", _tabs, ("my tabs", "tabs on my other devices"))):
    if _new(n): C(n, w, f, group="Internet", rank=300, takes_args=False, aliases=tuple(x for x in al if _new(x)))
# ---- Time Machine, revert updates, Erase All Content and Settings
def _tm(*args):
    def run(m, a):
        r = subprocess.run(["mercury-timemachine", *args], capture_output=True, text=True)
        if r.returncode: raise MercuryError(r.stderr.strip() or "Time Machine stopped.", "Settings → Time Machine")
        m.say(r.stdout.strip() and (f"Backed up: {r.stdout.strip()}" if args == ("backup",) else r.stdout.strip()) or "No backups yet.")
    return run
def _revert(m, a):
    if os.path.isdir("/var/lib/mercury/updates") and any(not x.endswith(".reverted") for x in os.listdir("/var/lib/mercury/updates")):
        m.sh(["/usr/lib/mercury/cinnabar-update", "revert"], root=True); return   # the newest update came from Cinnabar: put its files back
    from . import recovery
    pts = [p for p in recovery._rp_list() if "before-system-update" in os.path.basename(p)]
    if not pts: raise NotFound("There's no update to revert: no restore point was made before an update.", "show restore points")
    recovery.restore_point(m, os.path.basename(pts[-1]))
def _erase(m, a):
    m.say("This removes every account on this computer and everything in them, then restarts into setup like a new computer. Mercury and apps installed for everyone stay.")
    if m.ask("Type ERASE to erase all content and settings: ").strip() != "ERASE": raise Cancelled()
    m.sh(["/usr/lib/mercury/factory-reset", "ERASE"], root=True)
for n, w, f, kw in (("back up now", "Makes a Time Machine backup of your home folder now.", _tm("backup"), dict(aliases=("time machine backup",), changes="Adds a snapshot on the backup disk.", reversible="Delete it from the backup disk.")),
                    ("show time machine backups", "Lists Time Machine backups by date.", _tm("list"), dict(aliases=("time machine",))),
                    ("revert last update", "Puts system settings and packages back to how they were before the last system update.", _revert, dict(priv="limitless", aliases=("undo last update", "roll back update"), changes="System settings and packages.", reversible="Update again.", risk="Apps installed since the update are removed.")),
                    ("erase all content and settings", "Removes every account and its files, then restarts into setup.", _erase, dict(priv="limitless", aliases=("factory reset", "reset this computer"), changes="Deletes all accounts and their files.", reversible="Only from a Time Machine backup.", risk="Everything personal on this computer is erased."))):
    if _new(n): C(n, w, f, group="Boot and recovery", rank=310, takes_args=False, aliases=tuple(x for x in kw.pop("aliases", ()) if _new(x)), **kw)
# ---- Excursion (compressed memory)
def _excursion(m, a):
    r = subprocess.run(["/usr/lib/mercury/excursion", "status"], capture_output=True, text=True); m.say((r.stdout or r.stderr).strip() or "Excursion isn't installed.")
for n, al in (("excursion", ("excursion status", "compressed memory")),):
    if _new(n): C(n, "Shows Excursion, Mercury's compressed memory: how much it holds and the real compression ratio.", _excursion, group="System", rank=311, takes_args=False, aliases=tuple(x for x in al if _new(x)))
# ---- screen recording and Night Shift
def _rec(op):
    def run(m, a):
        r = subprocess.run(["/usr/lib/mercury/screen-record", op], capture_output=True, text=True); m.say((r.stdout or r.stderr).strip() or ("Recording the screen. Type: stop recording" if op == "start" else "Done."))
    return run
def _night(on):
    def run(m, a):
        p = os.path.expanduser("~/.config/mercury/shell.json")
        try: c = json.load(open(p))
        except (OSError, ValueError): c = {}
        ns = c.get("night_shift", {}); h, mi = (int(x) for x in ns.get("to", "07:00").split(":")); n = datetime.datetime.now(); end = n.replace(hour=h, minute=mi, second=0, microsecond=0)
        end += datetime.timedelta(days=end <= n)   # off stays off until the schedule's end time, same as the Control Center tile (trident.macos.pause_until)
        ns.update(on=on, paused="" if on else end.isoformat(timespec="minutes")); c["night_shift"] = ns; os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(c, open(p, "w"))
        m.say("Night Shift is on." if on else f"Night Shift is off. It comes back on at {ns.get('from', '20:00')} as scheduled." if ns.get("scheduled", True) else "Night Shift is off.")
    return run
for n, w, f, al in (("record screen", "Records the whole screen to your Videos folder (Ctrl+Print Screen).", _rec("start"), ("start recording", "screen recording")),
                    ("stop recording", "Stops the screen recording and saves it.", _rec("stop"), ()),
                    ("night shift on", "Warms the screen's colours until you turn it off.", _night(True), ("turn on night shift",)),
                    ("night shift off", "Turns Night Shift off.", _night(False), ("turn off night shift",))):
    if _new(n): C(n, w, f, group="Display and audio", rank=312, takes_args=False, aliases=tuple(x for x in al if _new(x)))

def _ask(m, a):
    q = " ".join(a) if isinstance(a, (list, tuple)) else str(a or "")
    if not q.strip(): m.say("Ask a question: ask how do I free up space"); return
    import sys as _s; subprocess.run([_s.executable, "-m", "trident.apps.assistant", "--ask", q])
C("ask", "Asks Mercury Assistant, the offline AI on this computer, and prints the answer here.", _ask, aliases=("assistant", "ai", "hey mercury"), example="ask how do I find big files")

def _cu(op):
    def run(m, a): m.sh(["/usr/lib/mercury/cinnabar-update", op], root=op == "apply", check=False)
    return run
C("check for mercury updates", "Asks Cinnabar whether a newer Mercury is out. Updates are only accepted when signed by Mercury's publisher.", _cu("check"), aliases=("mercury updates", "check mercury update"))
C("install mercury update", "Installs the newest signed Mercury update from Cinnabar. Every file it replaces is saved first: revert last update puts them back.", _cu("apply"), priv="limitless", aliases=("update mercury",), changes="System files from the update.", reversible="Yes: revert last update.")

def _candy(app, page, what, example):
    def run(m, a):
        q = (a or "").strip()
        if not q: raise MercuryError(f"Say {what}. For example: {example}")
        if not m.is_gui(): raise MercuryError(f"{app} needs the graphical desktop.")
        import urllib.parse
        m.detach(["quicksilver", "--app", app, f"quicksilver://cinnabar/{page}?app#q={urllib.parse.quote(q)}"]); m.say(f"Opening {app}: {q}")
    return run
for n, w, f, ex, al in (("play", "Finds a song, artist or album in EarCandy and starts there.", _candy("EarCandy", "earcandy.html", "which song, artist or album", "play blinding lights"), "play blinding lights", ("listen to", "play song", "play music")),
                        ("watch", "Searches EyeCandy for videos.", _candy("EyeCandy", "eyecandy.html", "what to watch", "watch cooking"), "watch cooking", ("find video",))):
    if _new(n): C(n, w, f, example=ex, aliases=tuple(x for x in al if _new(x)))
