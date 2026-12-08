"""Mercury Assistant's voice: Piper speaks offline on this computer (no text leaves it). Personalities shape how it writes.
speak(text, voice) plays it and returns the process, so a new answer can cut off the old one."""
import json, os, re, subprocess

PIPER = "/usr/lib/mercury/piper/piper"
VOICES = {"amy": "Amy", "ryan": "Ryan"}   # /usr/share/mercury/voices/<id>.onnx
VDIR = "/usr/share/mercury/voices"
CONF = os.path.expanduser("~/.config/mercury/assistant.json")
PERSONALITIES = {
    "friendly": ("Friendly", "Warm and encouraging, like a helpful friend."),
    "professional": ("Professional", "Clear, precise and to the point."),
    "playful": ("Playful", "Upbeat, a little witty, still helpful."),
    "calm": ("Calm", "Gentle, patient and reassuring."),
}
PROMPT = {
    "friendly": "Be warm, friendly and encouraging.",
    "professional": "Be precise and professional. No small talk.",
    "playful": "Be upbeat and a little witty, but always helpful and kind.",
    "calm": "Be calm, gentle and patient. Reassure people when something goes wrong.",
}

def conf():
    try: return json.load(open(CONF))
    except (OSError, ValueError): return {}

def save(**kw):
    c = conf(); c.update(kw); os.makedirs(os.path.dirname(CONF), exist_ok=True)
    json.dump(c, open(CONF + ".tmp", "w")); os.replace(CONF + ".tmp", CONF)

def system_prompt(base, c=None):
    c = conf() if c is None else c
    return f"{base} {PROMPT.get(c.get('personality'), PROMPT['friendly'])}"

def available():
    return [v for v in VOICES if os.path.exists(f"{VDIR}/{v}.onnx")] if os.access(PIPER, os.X_OK) else []

def clean(text):
    """What is said out loud: no Markdown, no code blocks, at most ~600 characters."""
    t = re.sub(r"```.*?```", " ", text, flags=re.S); t = re.sub(r"[`*_#>]+", "", t); t = re.sub(r"\s+", " ", t).strip()
    return t[:600]

def speak(text, voice=None):
    """Plays text in the chosen voice. None when the voice is off or not installed."""
    voice = voice or conf().get("voice", "off")
    t = clean(text)
    if voice not in available() or not t: return None
    rate = json.load(open(f"{VDIR}/{voice}.onnx.json")).get("audio", {}).get("sample_rate", 22050)
    play = ["paplay", "--raw", f"--rate={rate}", "--format=s16le", "--channels=1"] if subprocess.run(["which", "paplay"], capture_output=True).returncode == 0 else ["aplay", "-q", "-r", str(rate), "-f", "S16_LE", "-t", "raw", "-"]
    # One shell pipeline in its own process group, so stop() silences both halves. The text goes in on stdin, never on a command line.
    p = subprocess.Popen(["sh", "-c", f'"{PIPER}" --model "$0" --output-raw 2>/dev/null | "$@"', f"{VDIR}/{voice}.onnx", *play],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, text=True)
    try: p.stdin.write(t + "\n"); p.stdin.close()
    except OSError: pass
    return p

def stop(p):
    if p and p.poll() is None:
        try: os.killpg(p.pid, 15)
        except OSError: pass

if __name__ == "__main__":
    assert clean("**Hi** `x`\n```rm -rf```  there") == "Hi x there"
    assert "patient" in system_prompt("Base.", {"personality": "calm"}) and "warm" in system_prompt("Base.", {})
    assert speak("hello", "nobody") is None
    print("voice selftest ok")
