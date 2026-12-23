import os, re, json, shutil, subprocess, threading, tkinter as tk
APP_VERSION = "2.7"
from tkinter import filedialog
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES, DND_TEXT
    ROOT, DND = TkinterDnD.Tk, True
except Exception:
    ROOT, DND = tk.Tk, False

# ---------- look ----------
BG, PANEL, PANEL2, FG, DIM, ACC, OK, ERR = "#121212", "#1c1c1c", "#262626", "#f2f2f2", "#8a8a8a", "#e8c766", "#6fcf97", "#eb5757"
F = lambda size, w="normal": ("Helvetica", size, w)
MONO = ("Menlo", 11)
CFG = os.path.expanduser("~/Library/Application Support/MotionGrab/config.json")
URL_RE = re.compile(r"https?://\S+")
PLACEHOLDER = "Paste links here — Instagram, YouTube, TikTok. One per line or all at once.\n\nGot a batch plan? Paste it here (Video 1 | link, Video 2 | link) and it saves each into its own Video folder."
PLAN_RE = re.compile(r"^\s*video\s*(\d+)\s*[|:]\s*(.+?)\s*$", re.I)

def which(x): return shutil.which(x)
def load_cfg():
    try: return json.load(open(CFG))
    except Exception: return {}
def save_cfg(d):
    try: os.makedirs(os.path.dirname(CFG), exist_ok=True); json.dump(d, open(CFG, "w"))
    except Exception: pass
def clean(u):
    u = u.rstrip(",.;:)]>'\"").split("#")[0]
    m = re.search(r"[?&]v=([\w-]+)", u)
    if "youtube.com/watch" in u and m: u = "https://www.youtube.com/watch?v=" + m.group(1)
    else: u = u.split("?")[0]
    u = re.sub(r"instagram\.com/reels/", "instagram.com/reel/", u)
    return u.rstrip("/") + ("/" if "instagram.com" in u else "")
def short(u):
    u = re.sub(r"^https?://(www\.)?", "", u).rstrip("/")
    return u if len(u) <= 48 else u[:45] + "…"
def parse_plan(text):
    """Lines like  'Video 3 | https://instagram…'  or  'Video 4 | song: Artist - Title'  ->  jobs (target, subfolder, label, raw)."""
    jobs = []
    for line in text.splitlines():
        m = PLAN_RE.match(line)
        if not m: continue
        n, rest = int(m.group(1)), m.group(2)
        sub = f"Video {n}"
        u = URL_RE.search(rest)
        if u: jobs.append((clean(u.group(0)), sub, f"{sub} · {short(u.group(0))}", line.strip())); continue
        q = re.sub(r"^(song|audio|music)\s*[:\-]\s*", "", rest, flags=re.I).strip()
        if q: jobs.append(("ytsearch1:" + q, sub, f"{sub} · {q[:40]}", line.strip()))
    return jobs
AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus", ".aif", ".aiff")
def video_dir(dest, sub):
    """Folder-aware: reuse a folder that's already there for this video (Video 3, video 03, Video 3 - name…), else dest/Video N."""
    n = int(sub.split()[-1])
    pat = re.compile(rf"^video[\s_\-]*0*{n}(?!\d)", re.I)
    try: hits = sorted(d for d in os.listdir(dest) if pat.match(d) and os.path.isdir(os.path.join(dest, d)))
    except Exception: hits = []
    exact = [d for d in hits if d.lower() == sub.lower()]
    return os.path.join(dest, (exact or hits or [sub])[0])
def has_audio(folder):
    """Name of an audio file already in the folder ('' if none). Ignores hidden and half-downloaded files."""
    try: return next((f for f in sorted(os.listdir(folder)) if not f.startswith(".") and f.lower().endswith(AUDIO_EXT)), "")
    except Exception: return ""
def audio_files(folder):
    """Names of the finished audio files in a folder."""
    try: return {f for f in os.listdir(folder) if not f.startswith(".") and f.lower().endswith(AUDIO_EXT)}
    except Exception: return set()
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
def has_video(folder, url):
    """Name of this link's own video if it's already in the folder ('' if not). Other videos in there, like footage, don't count."""
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|tv)/([\w-]+)|[?&]v=([\w-]+)|youtu\.be/([\w-]+)|/shorts/([\w-]+)|tiktok\.com/.*/video/(\d+)", url)
    if not m: return ""
    tag = "[" + next(g for g in m.groups() if g) + "]"
    try: return next((f for f in sorted(os.listdir(folder)) if not f.startswith(".") and tag in f and f.lower().endswith(VIDEO_EXT)), "")
    except Exception: return ""
def needs_update(err):
    """True when the failure is the kind an out-of-date downloader causes (sites change, the downloader has to keep up)."""
    e = (err or "").lower()
    return "error 403" in e or "forbidden" in e or "requested format is not available" in e or "nsig" in e or "signature" in e
JUNK_EXT = (".part", ".ytdl")
def clear_leftovers(folder, before):
    """Remove the unfinished, unplayable pieces a failed download leaves behind. Only files that appeared during this download."""
    try:
        for f in set(os.listdir(folder)) - before:
            if f.endswith(JUNK_EXT) or ".part-Frag" in f:
                try: os.remove(os.path.join(folder, f))
                except Exception: pass
    except Exception: pass
def last_line(err):
    lines = [l for l in (err or "").strip().splitlines() if l.strip()]
    errs = [l for l in lines if l.startswith("ERROR")]
    return ((errs or lines or ["failed"])[-1]).replace("ERROR: ", "")[:140]
def reason(err, url=""):
    """What went wrong, in plain English. The technical line is shown small underneath for anyone who needs it."""
    e = (err or "").lower(); insta = "instagram.com" in url
    if "unable to obtain file audio codec" in e or "does not contain audio" in e or "no audio" in e: return "No audio in this post (music that Instagram adds on top can't be downloaded)"
    if "no video formats" in e or "no video" in e or "no media" in e: return "Nothing to download here, this post is photos only"
    if "no space left" in e or "disk full" in e: return "The drive is full"
    if "permission denied" in e or "read-only file system" in e or "operation not permitted" in e: return "Can't save into that folder, pick a different one"
    if "requested format is not available" in e: return "YouTube wouldn't hand this one over. The downloader needs updating: run  brew upgrade yt-dlp  in Terminal"
    if "private" in e: return "This post is private"
    if "unsupported url" in e or "is not a valid url" in e: return "This link isn't one MotionGrab can read, check it's the full link"
    if "error 429" in e or "too many requests" in e: return "The site says too many requests. Wait a few minutes, then press Retry failed"
    if "unable to download webpage" in e or "network" in e or "resolve" in e or "timed out" in e or "connection" in e: return "No internet, or the site can't be reached right now"
    if insta and ("login" in e or "cookies" in e or "rate-limit" in e or "not available" in e): return "Instagram wants you logged in. Sign into Instagram in Chrome, then press Retry failed"
    if "sign in" in e or "confirm you" in e or "not a bot" in e: return "YouTube wants you signed in. Sign into YouTube in Chrome, then press Retry failed"
    if "error 404" in e or "not found" in e: return "Link not found, it may have a typo or the post was deleted"
    if "video unavailable" in e or "not available" in e or "removed" in e: return "This video has been removed, made private, or is blocked in this country"
    if "error 403" in e or "forbidden" in e: return "The site blocked this download. Wait a few minutes, then press Retry failed"
    if "postprocess" in e or "ffmpeg" in e or "ffprobe" in e: return "Downloaded, but it couldn't be turned into an MP3"
    return "Couldn't download this one"

# ---------- installed-app housekeeping (does nothing when the file is run on its own) ----------
LAUNCHER_VERSION = "2"
LAUNCH_SH = '#!/bin/bash\n# MotionGrab start-up steps. Kept here (not inside the app) so they can be updated without reinstalling.\n# $1 = the folder inside MotionGrab.app that holds its launcher.\nexport PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"\nAPPDIR="$HOME/Library/Application Support/MotionGrab"\nLOG="$APPDIR/last_run.log"\nMACOS="${1:-}"\nPY="$(cat "$APPDIR/python_path" 2>/dev/null)"\n[ -x "$PY" ] || PY="$(command -v python3)"\nif [ -z "$PY" ] || [ ! -f "$APPDIR/MotionGrab_app.py" ]; then\n  osascript -e \'display dialog "MotionGrab needs installing again. Run Install_MotionGrab.command once more." buttons {"OK"} default button 1 with title "MotionGrab"\' >/dev/null 2>&1\n  exit 1\nfi\n"$PY" "$APPDIR/updater.py" > "$LOG" 2>&1\n"$PY" -c "import tkinterdnd2" 2>/dev/null || "$PY" -m pip install --quiet --break-system-packages tkinterdnd2 >> "$LOG" 2>&1 || "$PY" -m pip install --quiet tkinterdnd2 >> "$LOG" 2>&1\nHAVE_DND=0\n"$PY" -c "import tkinterdnd2" 2>/dev/null && HAVE_DND=1\n\n# Preferred start: run as MotionGrab itself, so the Dock shows ONE icon called MotionGrab (not a separate "Python").\n# How: Python\'s own app program is linked into MotionGrab.app and started from there.\n# If that start ever fails, the marker file below is left behind and the standard start is used from then on.\nLINK="$MACOS/MotionGrab-python"\nMARK="$APPDIR/single_app_attempt"\nif [ -n "$MACOS" ] && [ -d "$MACOS" ] && [ ! -f "$MARK" ]; then\n  PYAPP="${MOTIONGRAB_PYAPP:-}"\n  if [ -z "$PYAPP" ]; then\n    PYAPP="$("$PY" -c \'import os,sys; p=os.path.join(sys.base_prefix,"Resources","Python.app","Contents","MacOS","Python"); print(p if os.path.isfile(p) else "")\' 2>/dev/null)"\n  fi\n  if [ -n "$PYAPP" ]; then\n    if [ "$(readlink "$LINK" 2>/dev/null)" != "$PYAPP" ]; then ln -sf "$PYAPP" "$LINK" 2>>"$LOG"; fi\n    if [ -x "$LINK" ] && "$LINK" -c "import tkinter" >/dev/null 2>&1; then\n      if [ "$HAVE_DND" = "0" ] || "$LINK" -c "import tkinterdnd2" >/dev/null 2>&1; then\n        : > "$MARK"\n        echo "start: as MotionGrab (single app)" >> "$LOG"\n        export MOTIONGRAB_SINGLE=1\n        exec "$LINK" "$APPDIR/MotionGrab_app.py" >> "$LOG" 2>&1\n      fi\n    fi\n  fi\n  echo "start: single-app route not available with this Python" >> "$LOG"\nfi\n[ -f "$MARK" ] && echo "start: single-app route failed before, using the standard start" >> "$LOG"\nnohup /bin/bash "$APPDIR/run.sh" "$PY" "$APPDIR/MotionGrab_app.py" "$LOG" >/dev/null 2>&1 &\nexit 0\n'
STUB_SH = '#!/bin/bash\n# MotionGrab.app: hands over to the start-up steps in Application Support, which can update themselves.\nD="$(cd "$(dirname "$0")" && pwd)"\nL="$HOME/Library/Application Support/MotionGrab/launch.sh"\nif [ -f "$L" ]; then exec /bin/bash "$L" "$D"; fi\nosascript -e \'display dialog "MotionGrab needs installing again. Run Install_MotionGrab.command once more." buttons {"OK"} default button 1 with title "MotionGrab"\' >/dev/null 2>&1\nexit 1\n'
def _self_setup():
    """One-time switch of the installed app to the single-icon start. Returns True if MotionGrab is reopening itself.
    Only touches MotionGrab's own files. If anything can't be written, the app carries on exactly as before."""
    appdir = os.path.dirname(CFG); vfile = os.path.join(appdir, "launcher_version")
    if not os.path.isfile(os.path.join(appdir, "updater.py")): return False      # not an installed copy
    try:
        if open(vfile).read().strip().endswith(LAUNCHER_VERSION): return False     # already done (or already tried)
    except Exception: pass
    done = []
    try:
        with open(os.path.join(appdir, "launch.sh"), "w") as f: f.write(LAUNCH_SH)
        for b in ("/Applications/MotionGrab.app", os.path.expanduser("~/Applications/MotionGrab.app")):
            exe = os.path.join(b, "Contents", "MacOS", "MotionGrab")
            if not os.path.isfile(exe): continue
            try:
                with open(exe + ".new", "w") as f: f.write(STUB_SH)
                os.chmod(exe + ".new", 0o755); os.replace(exe + ".new", exe); done.append(b)
            except Exception: pass
    except Exception: pass
    try:
        with open(vfile, "w") as f: f.write(LAUNCHER_VERSION if done else "tried " + LAUNCHER_VERSION)
    except Exception: return False
    if done and os.environ.get("MOTIONGRAB_SINGLE") != "1":
        try: subprocess.Popen(["/usr/bin/open", done[0]]); return True               # reopen through the new start
        except Exception: return False
    return False
def _started_ok():
    """The window is up: clear the single-app marker so that start keeps being used."""
    if os.environ.get("MOTIONGRAB_SINGLE") == "1":
        try: os.remove(os.path.join(os.path.dirname(CFG), "single_app_attempt"))
        except Exception: pass


class Btn(tk.Label):
    """Label styled as a button — macOS Tk won't colour real buttons."""
    def __init__(self, master, text, cmd, bg, fg, hover=None, **kw):
        super().__init__(master, text=text, bg=bg, fg=fg, cursor="hand2", **kw)
        self.cmd, self.on, self.c = cmd, True, (bg, fg, hover or bg)
        self.bind("<Button-1>", lambda e: self.on and self.cmd())
        self.bind("<Enter>", lambda e: self.on and self.config(bg=self.c[2])); self.bind("<Leave>", lambda e: self.on and self.config(bg=self.c[0]))
    def set(self, text=None, on=None, bg=None, fg=None):
        if text is not None: self.config(text=text)
        if bg or fg: self.c = (bg or self.c[0], fg or self.c[1], bg or self.c[2])
        if on is not None: self.on = on
        self.config(bg=self.c[0] if self.on else "#3a3a3a", fg=self.c[1] if self.on else "#8a8a8a")

class App(ROOT):
    def __init__(self):
        super().__init__()
        cfg = load_cfg()
        self.title("MotionGrab  " + APP_VERSION); self.configure(bg=BG); self.geometry(cfg.get("geom", "660x700")); self.minsize(600, 600)
        try: self._icon = tk.PhotoImage(file=os.path.join(os.path.dirname(CFG), "icon.png")); self.iconphoto(True, self._icon)   # Dock icon
        except Exception: pass
        self.after(1500, _started_ok)
        self.dest = cfg.get("dest") or os.path.expanduser("~/Downloads"); self.mode = cfg.get("mode", "mp3")
        self.running = False; self.stop = False; self.proc = None; self.failed = []
        self.build(); self.set_dest(self.dest, quiet=True); self.set_mode(self.mode)
        if DND:
            def reg(w):
                try:
                    w.drop_target_register(DND_FILES, DND_TEXT); w.dnd_bind("<<Drop>>", self.on_drop)
                    w.dnd_bind("<<DragEnter>>", lambda e: self.drag(True)); w.dnd_bind("<<DragLeave>>", lambda e: self.drag(False))
                except Exception: pass
                for c in w.winfo_children(): reg(c)
            reg(self)
        self.bind("<Command-Return>", lambda e: self.start()); self.protocol("WM_DELETE_WINDOW", self.quit_app)

    # ---------- layout ----------
    def build(self):
        P = dict(padx=28)
        hdr = tk.Frame(self, bg=BG); hdr.pack(fill="x", pady=(24, 14), **P)
        tk.Label(hdr, text="MotionGrab", bg=BG, fg=FG, font=F(22, "bold")).pack(side="left")
        self.status = tk.Label(hdr, text="", bg=BG, fg=DIM, font=F(12)); self.status.pack(side="right")

        # 1 · links
        card = tk.Frame(self, bg=PANEL); card.pack(fill="both", expand=True, **P)
        top = tk.Frame(card, bg=PANEL); top.pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(top, text="LINKS", bg=PANEL, fg=DIM, font=F(10, "bold")).pack(side="left")
        self.count = tk.Label(top, text="", bg=PANEL, fg=DIM, font=F(11)); self.count.pack(side="right")
        self.clear_btn = Btn(top, "Clear", self.clear, PANEL, DIM, font=F(11)); self.clear_btn.pack(side="right", padx=(0, 12))
        self.links = tk.Text(card, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", font=("Menlo", 12), wrap="word", padx=14, pady=8, height=7, highlightthickness=0)
        self.links.pack(fill="both", expand=True)
        self.links.tag_config("ph", foreground=DIM); self.ph = True; self.links.insert("1.0", PLACEHOLDER, "ph")
        self.links.bind("<FocusIn>", lambda e: self.clear_ph()); self.links.bind("<Key>", lambda e: self.clear_ph())
        self.links.bind("<<Modified>>", self.on_change); self.links.bind("<Command-a>", lambda e: (self.links.tag_add("sel", "1.0", "end-1c"), "break")[1])
        self.links.bind("<FocusOut>", lambda e: self.restore_ph())

        # 2 · folder (drop zone)
        self.zone = tk.Frame(self, bg=PANEL, highlightthickness=2, highlightbackground=PANEL, highlightcolor=PANEL); self.zone.pack(fill="x", pady=(12, 0), **P)
        z = tk.Frame(self.zone, bg=PANEL); z.pack(fill="x", padx=14, pady=12)
        tk.Label(z, text="📁", bg=PANEL, font=F(26)).pack(side="left", padx=(0, 12))
        txt = tk.Frame(z, bg=PANEL); txt.pack(side="left", fill="x", expand=True)
        self.dest_name = tk.Label(txt, text="", bg=PANEL, fg=FG, font=F(14, "bold"), anchor="w"); self.dest_name.pack(fill="x")
        self.dest_path = tk.Label(txt, text="", bg=PANEL, fg=DIM, font=F(11), anchor="w"); self.dest_path.pack(fill="x")
        Btn(z, "Change…", self.pick, PANEL2, FG, "#303030", font=F(12), padx=14, pady=6).pack(side="right")
        self.drop_hint = tk.Label(self, text="Drop a folder from Finder anywhere on this window to change where files save." if DND else "Use Change… to pick a folder.", bg=BG, fg=DIM, font=F(11), anchor="w")
        self.drop_hint.pack(fill="x", pady=(6, 0), **P)

        # 3 · format + download
        row = tk.Frame(self, bg=BG); row.pack(fill="x", pady=(18, 0), **P)
        seg = tk.Frame(row, bg=PANEL2); seg.pack(side="left")
        self.seg = {}
        for key, txt in (("mp3", "Audio · MP3"), ("mp4", "Video · MP4")):
            b = Btn(seg, txt, lambda k=key: self.set_mode(k), PANEL2, DIM, font=F(12), padx=14, pady=6); b.pack(side="left", padx=2, pady=2); self.seg[key] = b
        self.btn = Btn(row, "Download", self.start, ACC, "#141414", "#f0d47e", font=F(14, "bold"), padx=30, pady=10); self.btn.pack(side="right")
        self.stop_btn = Btn(row, "Stop", self.do_stop, PANEL2, FG, "#303030", font=F(12), padx=14, pady=8)
        self.bar = tk.Canvas(self, bg=PANEL2, height=4, highlightthickness=0); self.bar.pack(fill="x", pady=(12, 0), **P)
        self.bar_fill = self.bar.create_rectangle(0, 0, 0, 4, fill=ACC, width=0)

        # results
        self.log = tk.Text(self, bg=BG, fg=DIM, relief="flat", font=MONO, wrap="word", padx=0, pady=8, height=7, state="disabled", highlightthickness=0, spacing1=3)
        self.log.pack(fill="both", expand=True, pady=(6, 0), **P)
        for tag, col in (("ok", OK), ("err", ERR), ("acc", ACC), ("fg", FG), ("dim", DIM)): self.log.tag_config(tag, foreground=col)
        foot = tk.Frame(self, bg=BG); foot.pack(fill="x", pady=(4, 18), **P)
        self.open_btn = Btn(foot, "Open folder", lambda: subprocess.run(["open", self.dest]), BG, DIM, font=F(11)); self.open_btn.pack(side="left")
        self.retry_btn = Btn(foot, "Retry failed", self.retry, BG, ACC, font=F(11, "bold"))

        missing = [t for t in ("yt-dlp", "ffmpeg") if not which(t)]
        if missing: self.status.config(text="⚠ missing " + ", ".join(missing), fg=ERR); self.say(f"Install first:  brew install {' '.join(missing)}", "err")
        else: self.status.config(text="Ready", fg=OK)
        try:   # say so once after an update has been picked up
            flag = os.path.join(os.path.dirname(CFG), "just_updated")
            if os.path.exists(flag): self.say("Updated to version " + open(flag).read().strip(), "acc"); os.remove(flag)
        except Exception: pass

    # ---------- helpers ----------
    def say(self, msg, tag="fg"):
        if threading.current_thread() is not threading.main_thread(): self.after(0, lambda: self.say(msg, tag)); return
        self.log.configure(state="normal"); self.log.insert("end", msg + "\n", tag); self.log.see("end"); self.log.configure(state="disabled")
    def clear_log(self):
        self.log.configure(state="normal"); self.log.delete("1.0", "end"); self.log.configure(state="disabled")
    def progress(self, i, n):
        self.after(0, lambda: self.bar.coords(self.bar_fill, 0, 0, self.bar.winfo_width() * (i / n if n else 0), 4))
    def clear_ph(self):
        if self.ph: self.links.delete("1.0", "end"); self.ph = False
    def restore_ph(self):
        if not self.links.get("1.0", "end").strip(): self.links.delete("1.0", "end"); self.links.insert("1.0", PLACEHOLDER, "ph"); self.ph = True
    def urls(self):
        if self.ph: return []
        return list(dict.fromkeys(clean(u) for u in URL_RE.findall(self.links.get("1.0", "end"))))
    def jobs(self):
        if self.ph: return []
        plan = parse_plan(self.links.get("1.0", "end"))
        return plan if plan else [(u, "", short(u), u) for u in self.urls()]
    def on_change(self, _=None):
        self.links.edit_modified(False); n = len(self.jobs()); self.count.config(text=(f"{n} link{'s' if n != 1 else ''}" if n else ""))
    def clear(self): self.links.delete("1.0", "end"); self.ph = False; self.restore_ph(); self.on_change()
    def set_links(self, lst):
        self.links.delete("1.0", "end"); self.ph = False
        if lst: self.links.insert("1.0", "\n".join(lst))
        else: self.restore_ph()
        self.on_change()
    def set_mode(self, k):
        self.mode = k
        for key, b in self.seg.items(): b.set(bg=(ACC if key == k else PANEL2), fg=("#141414" if key == k else DIM))
        save_cfg({**load_cfg(), "mode": k})
    def set_dest(self, d, quiet=False):
        self.dest = d; self.dest_name.config(text=os.path.basename(d.rstrip("/")) or d); self.dest_path.config(text=d)
        save_cfg({**load_cfg(), "dest": d})
        if not quiet: self.say("Save to → " + d, "acc")
    def drag(self, on):
        c = ACC if on else PANEL; self.zone.config(highlightbackground=c, highlightcolor=c); self.drop_hint.config(fg=ACC if on else DIM)
    def pick(self):
        d = filedialog.askdirectory(initialdir=self.dest if os.path.isdir(self.dest) else os.path.expanduser("~"), title="Save downloads to…")
        if d: self.set_dest(d)
    def on_drop(self, e):
        self.drag(False); data = e.data.strip()
        try: paths = [p for p in self.tk.splitlist(data) if os.path.exists(p)]
        except Exception: paths = []
        folders = [p for p in paths if os.path.isdir(p)]
        if folders: self.set_dest(folders[0]); return
        if paths: self.say("That's a file — drop a folder to set where downloads save.", "err"); return
        found = [clean(u) for u in URL_RE.findall(data)]
        if found: self.set_links(self.urls() + found)
    def drive_ok(self):
        if self.dest.startswith("/Volumes/"):
            vol = "/Volumes/" + self.dest.split("/")[2]
            if not os.path.ismount(vol): self.say(f"Drive not connected: {vol}", "err"); return False
        try: os.makedirs(self.dest, exist_ok=True); return True
        except Exception as ex: self.say(f"Can't use that folder: {ex}", "err"); return False
    def quit_app(self):
        save_cfg({**load_cfg(), "geom": self.geometry()}); self.stop = True
        if self.proc:
            try: self.proc.terminate()
            except Exception: pass
        self.destroy()

    # ---------- run ----------
    def start(self):
        if self.running: return
        urls = self.jobs()
        if not urls: self.say("Paste some links first.", "err"); return
        if not which("yt-dlp") or not which("ffmpeg"): self.say("Install first:  brew install yt-dlp ffmpeg", "err"); return
        if not self.drive_ok(): return
        self.running = True; self.stop = False; self.clear_log(); self.retry_btn.pack_forget()
        self.btn.set(f"0 / {len(urls)}", False); self.stop_btn.pack(side="right", padx=(0, 10)); self.status.config(text="Downloading…", fg=ACC)
        threading.Thread(target=self.run, args=(urls,), daemon=True).start()
    def do_stop(self):
        self.stop = True; self.status.config(text="Stopping after this one…", fg=DIM)
        if self.proc:
            try: self.proc.terminate()
            except Exception: pass
    def retry(self): self.set_links(self.failed); self.start()
    def update_downloader(self):
        """Bring the downloader up to date. Returns True if something changed, so the link is worth another go."""
        if getattr(self, "dl_updated", False): return False
        self.dl_updated = True
        brew = which("brew")
        if not brew: return False
        def ver():
            try: return subprocess.run([which("yt-dlp"), "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
            except Exception: return ""
        self.say("     The site refused it. Updating the downloader (about a minute), then trying again…", "acc")
        self.after(0, lambda: self.status.config(text="Updating downloader…", fg=ACC))
        old = ver(); changed = False
        try:
            subprocess.run([brew, "upgrade", "yt-dlp"], capture_output=True, text=True, timeout=600)
            if not which("deno") and not which("node"):      # YouTube downloads need one of these alongside the downloader
                subprocess.run([brew, "install", "deno"], capture_output=True, text=True, timeout=600); changed = bool(which("deno"))
        except Exception: pass
        new = ver(); changed = changed or (bool(new) and new != old)
        self.say("     Downloader updated, trying again…" if changed else "     Downloader is already up to date.", "dim")
        self.after(0, lambda: self.status.config(text="Downloading…", fg=ACC))
        return changed

    def run(self, jobs):
        ok = 0; self.failed = []; n = len(jobs); self.skipped = 0; self.failed_names = []
        try:
            ytdlp = which("yt-dlp")
            subs = list(dict.fromkeys(j[1] for j in jobs if j[1]))
            dirs = {s_: video_dir(self.dest, s_) for s_ in subs}
            aud = lambda t: self.mode == "mp3" or t.startswith("ytsearch")   # MP3/MP4 switch decides; "song:" lines are always audio
            had = {(t, s_): (has_audio(dirs[s_]) if aud(t) else has_video(dirs[s_], t)) for t, s_, *_ in jobs if s_}      # checked once, before anything downloads
            what = "audio" if self.mode == "mp3" else "their video"
            if subs:
                there = sum(1 for d in dirs.values() if os.path.isdir(d)); full = sum(1 for s_ in subs if all(v for k, v in had.items() if k[1] == s_))
                self.say(f"Folder check: {there} of {len(subs)} Video folders already here, {full} already with {what}. Downloading the other {len(subs) - full}.", "acc")
            for i, (target, sub, label, raw) in enumerate(jobs, 1):
                if self.stop: break
                self.after(0, lambda i=i: self.btn.set(f"{i} / {n}")); self.progress(i - 1, n)
                out_dir = dirs[sub] if sub else self.dest
                if sub and had[(target, sub)]:
                    self.say(f"✓  {os.path.basename(out_dir)}  ›  already has {'audio' if aud(target) else 'this video'}, skipped   ({had[(target, sub)]})", "dim")
                    ok += 1; self.skipped += 1; self.progress(i, n); continue
                os.makedirs(out_dir, exist_ok=True)
                before = audio_files(out_dir)
                try: files_before = set(os.listdir(out_dir))
                except Exception: files_before = set()
                base = [ytdlp, "--no-playlist", "--no-warnings", "--newline", "-o", os.path.join(out_dir, "%(title).60s [%(id)s].%(ext)s")]
                audio = aud(target)
                fmt = ["-x", "--audio-format", "mp3", "--audio-quality", "0"] if audio else ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]
                done = False; first_err = ""; err = ""
                attempts = [(fmt, [])]
                if audio: attempts.append((["-f", "bv*+ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"], []))   # same route that works in Terminal
                if not target.startswith("ytsearch"): attempts.append((fmt, ["--cookies-from-browser", "chrome"]))
                for round_ in (1, 2):
                    for f_, extra in attempts:
                        if self.stop: break
                        self.proc = subprocess.Popen(base + f_ + extra + [target], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                        out, err = self.proc.communicate(); rc = self.proc.returncode; self.proc = None
                        if rc == 0:
                            pre = (os.path.basename(out_dir) + "  ›  ") if sub else ""
                            if "has already been downloaded" in out:
                                t = next((l.split("[download] ")[-1].split(" has already")[0] for l in out.splitlines() if "has already been downloaded" in l), "")
                                self.say(f"✓  {pre}{os.path.basename(t)}   (already there)", "dim")
                            else:
                                d = [l.split("Destination: ")[-1] for l in out.splitlines() if "Destination: " in l]
                                self.say(f"✓  {pre}" + (os.path.basename(d[-1]) if d else label), "ok")
                            ok += 1; done = True; break
                        if not first_err and "cookies" not in (err or "").lower(): first_err = err
                    if done or self.stop or round_ == 2 or not needs_update(first_err or err) or not self.update_downloader(): break
                    first_err = ""
                got = sorted(audio_files(out_dir) - before) if (audio and not done and not self.stop) else []
                if got:   # the site reported a problem, but the audio did arrive: that is not a failure
                    pre = (os.path.basename(out_dir) + "  ›  ") if sub else ""
                    more = f"  (+{len(got) - 1} more)" if len(got) > 1 else ""
                    self.say(f"✓  {pre}{got[0]}{more}   (saved; the site also reported a problem with part of this post)", "ok")
                    ok += 1
                elif not done and not self.stop:
                    shown = first_err or err
                    self.say(f"✗  {label}  —  {reason(shown, target)}", "err")
                    raw_line = last_line(shown)
                    if raw_line and raw_line != "failed" and raw_line not in reason(shown, target): self.say("     technical detail: " + raw_line, "dim")
                    self.failed.append(raw); self.failed_names.append(f"{label}  —  {reason(shown, target)}")
                if not done and not got: clear_leftovers(out_dir, files_before)
                self.progress(i, n)
        except Exception as ex:
            self.say(f"Something went wrong: {ex}", "err")
        finally:
            self.after(0, lambda: self.finish(ok, n))

    def finish(self, ok, n):
        self.running = False; self.stop_btn.pack_forget(); self.btn.set("Download", True); self.progress(0, 1)
        if self.stop: self.status.config(text=f"Stopped — {ok} done", fg=DIM); self.say(f"Stopped. {ok} of {n} downloaded.", "dim")
        elif self.failed:
            for name in getattr(self, "failed_names", []): self.say("Failed:  " + name, "err")   # so it is still on screen at the end
            self.status.config(text=f"{ok} of {n} done, {len(self.failed)} failed", fg=ACC); self.say(f"{ok} of {n} downloaded. Failed ones are back in the box — Retry failed to try again" + (" (be signed into Instagram in Chrome)." if any("instagram.com" in f for f in self.failed) else "."), "acc")
        elif getattr(self, "skipped", 0): self.status.config(text=f"All {n} done", fg=OK); self.say(f"Done. {ok - self.skipped} downloaded, {self.skipped} already there.", "ok")
        else: self.status.config(text=f"All {n} done", fg=OK); self.say(f"All {n} downloaded.", "ok")
        self.set_links(self.failed)
        if self.failed: self.retry_btn.pack(side="right")
        if ok: subprocess.run(["open", self.dest])

if not _self_setup(): App().mainloop()
