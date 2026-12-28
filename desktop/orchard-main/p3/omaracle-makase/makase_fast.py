"""Warm local Makase + App Launcher fast-path for Omaracle.

Handles two categories locally in < 200 ms without spinning up a heavy cloud
agent (like opencode):
  1. App launching: "open foot terminal", "launch brave", "open settings", etc.
     Parsed directly from installed .desktop entries (~2 ms).
  2. Desktop settings/actions: routed through a persistent `makase session`
     (~1-180 ms on CPU), ignoring low-confidence guesses (`unsure`).

Anything else falls back to Omaracle's configured agent transparently.
"""
import json
import os
import re
import select
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

UNDO_RE = re.compile(
    r"^(?:(?:hey|ok|okay|please)\s+)?"
    r"(?:(?:ask|tell|use|open)\s+(?:the\s+)?(?:makas[ei]y?|omakase)\s+(?:plugin\s+)?(?:to|and)\s+)?"
    r"(?:(?:makas[ei]y?|omakase)\s+)?"
    r"(?:undo(?:\s+(?:that|it|last(?:\s+change)?))?|revert(?:\s+(?:that|it|last(?:\s+change)?))?)$",
    re.IGNORECASE,
)

PREFIX_RE = re.compile(
    r"^(?:(?:hey|ok|okay|please)\s+)*"
    r"(?:(?:open|launch|use|ask|tell)\s+(?:the\s+)?(?:makas[ei]y?|omakase)\s+(?:plugin\s+)?(?:to|and)\s+|"
    r"(?:makas[ei]y?|omakase)[,:\s]+)"
    r"(?:please\s+)?",
    re.IGNORECASE,
)

OPEN_APP_RE = re.compile(
    r"^(?:(?:hey|ok|okay|please|can you|could you)\s+)*"
    r"(?:open|launch|start|run)\s+"
    r"(?:up\s+)?(?:the\s+|a\s+|an\s+)?"
    r"(.+?)"
    r"(?:\s+(?:app|application|window|program))?$",
    re.IGNORECASE,
)

APP_ALIASES = {
    "foot": "foot",
    "foot terminal": "foot",
    "terminal": "foot",
    "console": "foot",
    "shell": "foot",
    "brave": "brave-browser",
    "brave browser": "brave-browser",
    "browser": "brave-browser",
    "web browser": "brave-browser",
    "firefox": "firefox",
    "ladybird": "org.ladybird.Ladybird",
    "settings": "org.omarchy.settings",
    "system settings": "org.omarchy.settings",
    "omarchy settings": "org.omarchy.settings",
    "camera": "org.orchardlinux.camera",
    "calc": "omacalc",
    "calculator": "omacalc",
    "omacalc": "omacalc",
    "activity": "omactivity",
    "activity monitor": "omactivity",
    "task manager": "omactivity",
    "omactivity": "omactivity",
    "folio": "folio",
    "notes": "folio",
    "mpv": "mpv",
    "video player": "mpv",
    "superwhisper": "superwhisper",
    "omaweb": "org.orchardlinux.omaweb",
    "vela": "vela",
    "findings": "findings",
}

DESKTOP_DIRS = (
    Path.home() / ".local/share/applications",
    Path("/usr/share/omarchy/applications"),
    Path("/usr/share/applications"),
)

FIELD_CODES = {"%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"}


def find_makase():
    for candidate in (
        Path.home() / ".local/bin/makase",
        Path.home() / ".config/omarchy/plugins/io.github.itsthecsguy.makase/bin/makase",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("makase")


def makase_env():
    env = os.environ.copy()
    env.setdefault("OMARCHY_PATH", "/usr/share/omarchy")
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    extra = str(Path.home() / ".local/bin")
    if extra not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = f"{extra}{os.pathsep}{env.get('PATH', '')}"
    return env


def _parse_desktop(path):
    """Parse Name, Exec, Terminal from [Desktop Entry] section only."""
    in_entry = False
    name = exec_line = ""
    terminal = False
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("["):
                if in_entry:
                    break
                in_entry = line == "[Desktop Entry]"
                continue
            if not in_entry or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key == "Name" and not name:
                name = val.strip()
            elif key == "Exec" and not exec_line:
                exec_line = val.strip()
            elif key == "Terminal":
                terminal = val.strip().lower() == "true"
    except OSError:
        return None
    if not exec_line:
        return None
    try:
        argv = [tok for tok in shlex.split(exec_line) if tok not in FIELD_CODES]
    except ValueError:
        return None
    if not argv:
        return None
    if terminal:
        argv = ["foot", "-e", *argv]
    return {"id": path.stem, "name": name or path.stem, "argv": argv}


def _load_apps():
    apps = {}
    for d in DESKTOP_DIRS:
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.desktop")):
            if p.stem in apps:
                continue
            entry = _parse_desktop(p)
            if entry:
                apps[p.stem] = entry
    return apps


def find_app(text):
    """If text is an 'open/launch <app>' command matching an installed app, return its entry."""
    s = (text or "").strip().strip(".!?,;:")
    m = OPEN_APP_RE.match(s)
    if not m:
        return None
    target = re.sub(r"\s+", " ", m.group(1).strip().lower())
    if not target or len(target) > 48:
        return None
    # Don't intercept "open the makase plugin and ..."
    if any(w in target for w in ("makase", "makasi", "omakase")):
        return None
    apps = _load_apps()
    alias_id = APP_ALIASES.get(target)
    if alias_id and alias_id in apps:
        return apps[alias_id]
    # Exact stem or Name match (case-insensitive)
    for stem, entry in apps.items():
        if stem.lower() == target or entry["name"].lower() == target:
            return entry
    # Match last dotted segment of reverse-DNS id (e.g. org.omarchy.settings -> settings)
    for stem, entry in apps.items():
        tail = stem.rsplit(".", 1)[-1].lower()
        if tail == target:
            return entry
    return None


def launch_app(entry):
    """Spawn a desktop app detached in the Wayland session."""
    try:
        subprocess.Popen(
            entry["argv"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=makase_env(),
            start_new_session=True,
        )
        return True, f"Opening {entry['name']}."
    except OSError as e:
        return False, f"Could not open {entry['name']}: {e}"


def normalize(text):
    """Return ('undo', ''), ('ask', cleaned), or (None, '')."""
    s = (text or "").strip().strip(".!?,;:")
    if not s or len(s) > 160:
        return None, ""
    if UNDO_RE.match(s):
        return "undo", ""
    cleaned = PREFIX_RE.sub("", s).strip().strip(".!?,;:")
    if not cleaned:
        return None, ""
    return "ask", cleaned


class MakaseFastPath:
    def __init__(self):
        self.binary = find_makase()
        self._lock = threading.Lock()
        self._proc = None
        self._seq = 0
        if self.binary:
            threading.Thread(target=self.warm, daemon=True).start()

    def available(self):
        if not self.binary:
            self.binary = find_makase()
        return bool(self.binary)

    def _ensure(self):
        if self._proc and self._proc.poll() is None:
            return True
        self._close_locked()
        if not self.available():
            return False
        try:
            self._proc = subprocess.Popen(
                [self.binary, "session"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                env=makase_env(),
                start_new_session=True,
            )
            return True
        except OSError:
            self._proc = None
            return False

    def _close_locked(self):
        proc = self._proc
        self._proc = None
        if not proc:
            return
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write('{"op":"quit"}\n')
                proc.stdin.flush()
                proc.wait(timeout=0.5)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass

    def close(self):
        with self._lock:
            self._close_locked()

    def warm(self):
        """Load the GGUF model and KV prefix in the background at startup."""
        try:
            self._query("tokyo night", timeout=5.0)
        except Exception:
            pass

    def _query(self, text, timeout=2.0):
        with self._lock:
            if not self._ensure():
                return None
            self._seq += 1
            seq = self._seq
            try:
                self._proc.stdin.write(json.dumps({"op": "ask", "seq": seq, "text": text}) + "\n")
                self._proc.stdin.flush()
                ready, _, _ = select.select([self._proc.stdout], [], [], timeout)
                if not ready:
                    self._close_locked()
                    return None
                line = self._proc.stdout.readline()
                if not line:
                    self._close_locked()
                    return None
                return json.loads(line)
            except Exception:
                self._close_locked()
                return None

    def plan(self, text):
        """Classify text. Returns dict for local actions, or None to fall back to agent."""
        # 1. Instant local app launcher ("open foot terminal", "launch brave", etc.)
        app = find_app(text)
        if app:
            return {"kind": "launch", "app": app, "summary": f"Opening {app['name']}."}

        # 2. Local Makase desktop control
        if not self.available():
            return None
        kind, cleaned = normalize(text)
        if kind == "undo":
            return {"kind": "undo", "summary": "Undone."}
        if kind != "ask":
            return None
        reply = self._query(cleaned)
        if not isinstance(reply, dict) or reply.get("event") != "proposal":
            return None
        # Never hijack low-confidence guesses (e.g. "Open Foot Terminal" -> "Make foot default")
        if reply.get("unsure"):
            return None
        tier = reply.get("tier")
        plan_id = reply.get("id")
        summary = str(reply.get("summary") or "").strip()
        detail = str(reply.get("detail") or "").strip()
        if tier not in ("apply", "confirm") or not plan_id:
            return None
        return {
            "kind": tier,
            "id": str(plan_id),
            "summary": summary or cleaned,
            "detail": detail,
        }

    def run_action(self, plan_id=None, undo=False, app=None):
        """Execute app launch, `makase apply <id>`, or `makase undo`. Returns (ok, message)."""
        if app is not None:
            return launch_app(app)
        if not self.available():
            return False, "makase is not installed"
        argv = [self.binary, "undo"] if undo else [self.binary, "apply", str(plan_id)]
        try:
            done = subprocess.run(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30,
                env=makase_env(),
            )
        except Exception as e:
            return False, str(e)
        out = (done.stdout or "").strip()
        err = (done.stderr or "").strip()
        if done.returncode != 0:
            return False, (err or out or f"makase exited {done.returncode}")[:240]
        for line in reversed(out.splitlines()):
            try:
                ev = json.loads(line)
                if isinstance(ev, dict):
                    if ev.get("event") == "error":
                        return False, str(ev.get("message") or "makase error")[:240]
                    if undo:
                        return True, "Undone."
                    msg = ev.get("summary") or ev.get("message")
                    if msg:
                        return True, str(msg)
            except ValueError:
                pass
        return True, "Undone." if undo else "Done."
