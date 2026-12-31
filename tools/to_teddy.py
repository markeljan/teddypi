#!/usr/bin/env python3
"""Tony is called Teddy, and TonyPi TeddyPi, since December 28, 2026: his human wanted it so. This changes everything that
still has the old name, wherever it says so and in the same case (tonyd -> teddyd, TONYPI_PAN -> TEDDYPI_PAN).

    python3 tools/to_teddy.py carry             in a Git checkout of him, work that was begun under the old name: what is on
                                                this branch comes over to origin/main, under the new name
    python3 tools/to_teddy.py rename PATH...    any folder or file, with or without Git
    sudo python3 tools/to_teddy.py him          the robot: folders, services, settings. An update from a version with the
                                                old name does it by itself (provision/systemd/tonypi-*.service)
    sudo python3 tools/to_teddy.py him --back   and back: tools/update.sh does it before a version with the old name

What keeps the old name (KEEP): Hiwonder's product TonyPi with its licences and addresses, and "Tony" where he listens for
what people call him.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

NEW = {"tony": "teddy", "Tony": "Teddy", "TONY": "TEDDY"}
SPECIAL = {"TONYFED2": "TEDDYFD2"}  # exactly eight bytes in front of his shared memory
KEEP = re.compile("|".join((
    # Hiwonder's product, and pab47's model of it
    r"(?i:hiwonder|pab47)(?:'s)?[\s/-]+(?:(?:official|MIT|licensed)\s+)*TonyPi(?:[ _]Pro)?", r"projects/TonyPi(?:_Pro)?",
    r"TonyPi[ _]Pro", r"TonyPi model by PAB47", r"\(another TonyPi\)", r"(?:README says|labels its) TonyPi body",
    r"(?:that no|that every|where a) TonyPi has",
    # what he listens for, and what speech recognition makes of it
    r"\(\?:(?:tony|teddy)\|(?:toni|tony|tedd)[^\n]*", r"(?:HEY|HI|OK|A|HAY) TONY\b", r"\"TONY\", \"", r"HAYTONY",
    r"[Tt]eddy\", \"[Tt]ony\"", r"\btold tony\b", r"\"Hey, Tony\. Stop\.\"", r"Tony Toni Teddy", r"\"[Tt]ony\" (?:as|too|as well)\b",
    r"(?:to|and|or|say|says|said|hear|hears|heard) \"(?:hey )?[Tt]ony\"", r"(?:Teddy|usually|hears) (?:and|or|are|is) Tony\b", r"wake word \"Tony\"",
    r"only \"Tony\" woke", r"if \"Tony\" was said", r"Teddy Pie and Tony", r"usually Tony", r"means \"Tony\b", r"'Tony' heard as",
    r"\"hey tony\", \"haytony\"", r"\"hey tony\" heard", r"\"tony\" not", r"\"Tony (?:stop|walks on carpets only\.|is asleep(?: now\.)?)\"",
    r"“(?:Hey )?Tony,", r"quote: \"(?:OK )?Tony,", r"OK_TONY", r"\bteddy tony\b", r"\bteddy\|(?:then\|)?tony\b",
    # what he was called
    r"called Tony\b(?: and TonyPi \([^)]+\))?", r"answers? to Tony\b", r"name was Tony\b", r"\"TonyPi\" is Hiwonder's",
    r"\"teddypi\", \"tonypi\"", r", \"Teddy \(TonyPi\)\"",
    r"/teddypi/tonypi\}", r"with_name\(\"tonypi\"\)", r"TONYPI_(?:TELL|LIVE)=\$\{TEDDYPI_",  # tools/update.sh, there and back
)))
OLD = re.compile("tony", re.I)
AS_IT_IS = ("data/original/", "data/moves/")  # Hiwonder's own files, and moves that are checked to the letter
ME = Path(__file__).name
ABOUT_IT = (f"tools/{ME}", "tests/test_to_teddy.py")  # these say the old name on purpose


def signpost(unit: Path) -> bool:
    """One of the three services in provision/systemd that only lead from the old name to the new one."""
    return unit.name.startswith("tonypi-") and not unit.is_symlink() and unit.is_file() and ME in unit.read_text()


def renamed(text: str) -> str:
    kept = [m.span() for m in KEEP.finditer(text)]

    def one(m: re.Match) -> str:
        return m[0] if any(a <= m.start() < b for a, b in kept) else NEW.get(m[0], m[0])

    for old, new in SPECIAL.items():
        text = text.replace(old, new)
    return OLD.sub(one, text)


# ---- files and branches ----------------------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    if (root / ".git").exists():
        names = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        return [root / n for n in names if n and (root / n).is_file() and not n.startswith(AS_IT_IS + ABOUT_IT)
                and not signpost(root / n)]
    return [p for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()
            and not {".git", ".venv", "__pycache__"} & set(p.relative_to(root).parts)]


def locked(text: str) -> str:
    """uv.lock has its packages in the order of the alphabet."""
    head, *packages = re.split(r"(?m)^(?=\[\[package\]\]$)", text)
    packages.sort(key=lambda p: re.search(r'^name = "(.+)"', p, re.M)[1])
    return head + "\n".join(p.rstrip("\n") + "\n" for p in packages)


def gaits(root: Path) -> dict[Path, str]:
    """The digest of every move that comes from his gait. It covers the text of these three files (lab/moves.py)."""
    motion = next((p for p in (root / "src/teddypi/motion", root / "src/tonypi/motion") if (p / "gait.py").exists()), None)
    if not motion:
        return {}
    texts = [(motion / f"{name}.py").read_text() for name in ("gait", "balance", "body_model")]
    rows = {p: json.loads(p.read_text()) for p in sorted((root / "data/moves").glob("*.json"))}
    return {p: hashlib.sha256(json.dumps([row["gait"], *texts]).encode()).hexdigest()[:20]
            for p, row in rows.items() if "gait" in row}


def rename(root: Path) -> int:
    """Every file below it, what is in it and what it is called. How many it changed."""
    changed, left, was = 0, set(), gaits(root)
    for path in files(root):
        old = path.read_bytes()
        try:
            text = renamed(old.decode())
        except UnicodeDecodeError:  # a picture, a film
            new = old
        else:
            new = (locked(text) if path.name == "uv.lock" else text).encode()
            if new != old:
                path.write_bytes(new)
        to = path if path == root else root / renamed(str(path.relative_to(root)))
        if to != path:
            to.parent.mkdir(parents=True, exist_ok=True)
            path.rename(to)
            left.add(path.parent)
        changed += to != path or new != old
    for folder in sorted(left, key=lambda p: -len(p.parts)):  # what is empty now, but for what Python left there
        while folder != root and folder.is_dir():
            shutil.rmtree(folder / "__pycache__", ignore_errors=True)
            if any(folder.iterdir()):
                break
            folder.rmdir()
            folder = folder.parent
    for path, new in gaits(root).items():  # the same moves as before, and the check of them still counts
        path.write_text(path.read_text().replace(f'"digest": "{was[path]}"', f'"digest": "{new}"'))
    return changed


def carry(root: Path) -> None:
    """This branch began before the renaming. It takes in the last version that had the old name, all of it is renamed, and
    the result goes on top of the version that has the new one: what stays is this branch's own work, under the new name."""
    git(root, "fetch", "-q", "origin")
    with_new = git(root, "log", "--diff-filter=A", "--format=%H", "origin/main", "--", f"tools/{ME}").split()
    if not with_new:
        sys.exit("origin/main still has the old name. There is nothing to do yet.")
    with_new = with_new[-1]
    if subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", with_new, "HEAD"]).returncode == 0:
        sys.exit("This branch has the new name already. `git merge origin/main` as usual.")
    if git(root, "status", "--porcelain"):
        sys.exit("Commit everything first, new files too (git add -A && git commit). Then run this again.")
    if subprocess.run(["git", "-C", str(root), "merge", "-q", "--no-edit", with_new + "^"]).returncode:
        sys.exit("Your work and the last version with the old name do not fit together. Settle that as with every merge, "
                 "commit it, and run this again.")
    rename(root)
    git(root, "checkout", with_new, "--", f"tools/{ME}")
    git(root, "add", "-A")
    both = git(root, "commit-tree", git(root, "write-tree").strip(), "-p", "HEAD", "-p", with_new,
               "-m", "Carried over to his new name").strip()
    git(root, "reset", "-q", "--hard", both)
    print(git(root, "diff", "--stat", with_new, both) or "Nothing on this branch but what main had.")
    if subprocess.run(["git", "-C", str(root), "merge", "-q", "--no-edit", "origin/main"]).returncode:
        sys.exit("It has the new name now. What came to main since does not fit together with it: settle that as usual.")
    print("Done: this branch has the new name and all that is on main. Next: uv sync --all-extras, and your tests.\n"
          "The simulator's model is looked for in ~/.local/share/teddypi now: teddypi-sim install, or move the folder.")


# ---- the robot himself -----------------------------------------------------------------------------------------------

PI, UNITS = Path("/home/pi"), Path("/etc/systemd/system")
WORDS = (("tonypi", "teddypi"), ("tonyd", "teddyd"), ("TONYPI", "TEDDYPI"), ("TONYD", "TEDDYD"), ("TonyPi", "TeddyPi"))
LINKED = ("/home/pi/tonypi", "/home/pi/.local/share/tonypi", "/home/pi/.local/share/tonypi-phone", "/home/pi/.config/tonypi",
          "/home/pi/.config/tonypi-phone", "/usr/local/lib/tonypi", "/run/tonypi")  # the old name leads to the new one: a
#           program that runs on (the watchdog of his computer looks into /usr/local/lib/tonypi every few seconds, and his own
#           workshop looks how he is after it has brought him to another version) and what has a path written down
FOLDERS = (*LINKED, "/home/pi/.claude/projects/-home-pi-tonypi", "/etc/tonypi", "/var/log/tonypi", "/var/log/tonypi-provision.log",
           "/opt/tonypi-seed")
SET_UP = "/var/lib/tonypi"  # as long as this says so, his computer is not set up from the beginning when it starts
TEXTS = ("/etc/udev/rules.d/99-tonypi.rules", "/etc/systemd/journald.conf.d/tonypi.conf", "/etc/default/earlyoom",
         "/etc/systemd/system.conf.d/tonypi-watchdog.conf", "/etc/watchdog.conf",
         "/etc/systemd/system/homebridge.service.d/tonypi.conf", "/home/pi/CLAUDE.md",
         "/home/pi/.local/share/tonypi/brain/goals.json", "/home/pi/.local/share/tonypi/brain/curriculum.json")  # with commands in them
KEYS = ("/etc/tonypi/gemini.env", "/run/tonypi/voice.env", "/home/pi/tonypi/.env", "/home/pi/.local/share/tonypi/settings.json")


def run(*cmd: str, **more) -> str:
    done = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, **more)
    if done.returncode:
        raise RuntimeError(f"{' '.join(cmd[:4])}: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout.strip()


def says(*cmd: str) -> str:
    return subprocess.run(["systemctl", *cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()


def put(path: Path, text: str | bytes, like: Path | None = None) -> None:
    """All of it or nothing: he is switched off without warning. Whose it is and who may read it stays as it was."""
    tmp = path.with_name(path.name + ".new")
    st = (like or path).stat() if (like or path).exists() else None
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(text.encode() if isinstance(text, str) else text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, st.st_mode & 0o7777 if st else 0o644)
    if st:
        os.chown(tmp, st.st_uid, st.st_gid)
    tmp.replace(path)


class Him:
    """Moves what is on him, from the old name to the new one or back. Every step looks first whether it is done: when the
    power goes in the middle of it, the next start goes on from there."""

    def __init__(self, back: bool = False) -> None:
        self.back, self.words = back, [(new, old) for old, new in WORDS] if back else WORDS
        self.old, self.new = self.words[0]
        self.repo, self.wrong = PI / self.new, []

    def named(self, text: str) -> str:
        for old, new in self.words:
            text = text.replace(old, new)
        return text

    def path(self, path: str) -> Path:
        """One of the lists above, as it is called before this move."""
        return Path(path.replace("tonypi", self.old))

    def step(self, what, *args) -> None:
        try:
            what(*args)
        except Exception as e:  # one part that is wrong does not keep the others from coming back
            self.wrong.append(f"{what.__name__} {' '.join(map(str, args))[:80]}: {e}")
            print("WRONG", self.wrong[-1], flush=True)

    # ---- one thing at a time -----------------------------------------------------------------------------------------

    def folder(self, old: Path) -> None:
        """Moves it, and leaves a link where it was if somebody may still look for it there."""
        new = Path(self.named(str(old)))
        if old.exists() and not old.is_symlink():
            if new.is_symlink():  # from the way there
                new.unlink()
            elif new.exists():  # somebody has started a part of him too early: what he has lived with is in the old one
                aside = next(p for i in range(1, 99) if not (p := new.with_name(f"{new.name}.aside{i}")).exists())
                new.rename(aside)
                print(f"there was a {new} already, it is {aside} now", flush=True)
            try:
                old.rename(new)
            except OSError:  # it cannot be moved: then the new name leads to it, and he finds everything all the same
                new.symlink_to(old)
                raise
            print(f"{old} -> {new}", flush=True)
        if str(old).replace(self.old, "tonypi") in LINKED and new.exists() and not old.exists():
            old.symlink_to(new)
            os.lchown(old, new.stat().st_uid, new.stat().st_gid)
        os.sync()

    def set_up(self) -> None:
        """Both names have it until the old service that looks for it is gone, so that no start in between begins all over."""
        old = self.path(SET_UP)
        if old.is_dir() and not (new := Path(self.named(str(old)))).exists():
            shutil.copytree(old, part := new.with_name(new.name + ".new"), dirs_exist_ok=True)
            os.sync()
            part.rename(new)
            os.sync()

    def text(self, old: Path) -> None:
        """A file that has the name in it, and perhaps in what it is called."""
        path, new = next((p for p in (old, Path(self.named(str(old)))) if p.exists()), None), Path(self.named(str(old)))
        if path is None:
            return
        was = path.read_text()
        now = self.named(was) if self.back or str(old) in map(self.named, KEYS) else renamed(was)  # a key stays as it is
        if gone := [p for p in re.findall(r"(?m)^test-binary\s*=\s*(\S+)", now) if not os.access(p, os.X_OK)]:
            raise RuntimeError(f"left as it is: {gone} is not there, and without it his computer would start anew again and again")
        if path.resolve() != new.resolve() or now != was:
            put(new, now, like=path)
            if path.name != new.name:
                path.unlink()
            print(f"{new}: has the new name", flush=True)

    def unit(self, old: Path, on: bool) -> None:
        """A service or a timer of his, with what was set for it by hand."""
        new = UNITS / self.named(old.name)
        if old.is_symlink() and os.readlink(old) == "/dev/null":  # masked: he must never start it
            new.unlink(missing_ok=True)
            new.symlink_to("/dev/null")
        elif (made := self.made(new.name)) or not self.back:
            put(new, made.read_text() if made else self.named(old.read_text()), like=old)
        else:  # the older version does not have this part of him
            return self.gone(old)
        for extra in old.with_name(old.name + ".d").glob("*.conf"):
            folder = new.with_name(new.name + ".d")
            folder.mkdir(exist_ok=True)
            put(folder / self.named(extra.name), self.named(extra.read_text()), like=extra)
        if on:
            run("systemctl", "enable", "-q", new.name)
        if not signpost(old):  # else the update that is running starts it once more, and his next start takes it away
            self.gone(old)

    def made(self, name: str) -> Path | None:
        """The file of a service in the version he has now."""
        return next((p for folder in ("provision", "tools") if (p := self.repo / folder / "systemd" / name).exists()), None)

    @staticmethod
    def gone(unit: Path) -> None:
        subprocess.run(["systemctl", "disable", "-q", unit.name], capture_output=True)
        unit.unlink(missing_ok=True)
        shutil.rmtree(unit.with_name(unit.name + ".d"), ignore_errors=True)
        subprocess.run(["systemctl", "reset-failed", unit.name], capture_output=True)

    def programs(self) -> None:
        """What `uv sync` has written into .venv says where it stands. And of the old program only what Python left is there."""
        if (left := self.repo / "src" / self.old).is_dir() and not any(p.is_file() and p.suffix != ".pyc" for p in left.rglob("*")):
            shutil.rmtree(left)
        old, new = f"{PI / self.old}/".encode(), f"{PI / self.new}/".encode()
        venv = self.repo / ".venv"
        for path in [*(venv / "bin").iterdir(), *venv.glob("lib/python*/site-packages/*.pth"),
                     *venv.glob("lib/python*/site-packages/*.dist-info/direct_url.json")]:
            if path.is_file() and not path.is_symlink() and path.stat().st_size < 1 << 20:
                was = path.read_bytes()
                got = was.replace(old, new).replace(old[:-1] + b'"', new[:-1] + b'"').replace(old[:-1] + b"'", new[:-1] + b"'")
                if got != was:
                    put(path, got)

    def trees(self) -> None:
        """What he builds for himself (workshop/) lies in other working copies of the same repository."""
        if trees := [str(p) for p in (PI / ".local/share" / self.new / "workshop/trees").glob("*") if p.is_dir()]:
            run("runuser", "-u", "pi", "--", "git", "-C", str(self.repo), "worktree", "repair", *trees)

    def commands(self) -> None:
        for name in (self.old[:-2], f"{self.old}-chat", f"{self.old}-home"):
            link = Path("/usr/local/bin") / name
            if link.is_symlink():
                new = link.with_name(name.replace(self.old[:-2], self.new[:-2]))
                new.unlink(missing_ok=True)
                new.symlink_to(self.repo / ".venv/bin" / new.name)
                link.unlink()

    def scripts(self) -> None:
        for path in Path("/usr/local/lib", self.new).glob("*"):
            made = self.repo / "provision/files" / f"{self.new}-{path.name}"
            put(path, made.read_text() if made.exists() else self.named(path.read_text()))

    def counts(self) -> None:
        """How often his walks and turns have gone well: they are the same ones, only the text they were checked with is not."""
        git_ = ("runuser", "-u", "pi", "--", "git", "-C", str(self.repo))
        r = run(*git_, "log", "--all", "--diff-filter=A", "--format=%H", "--", f"tools/{ME}").split()[-1]
        file, pairs = PI / ".local/share" / self.new / "record.json", {}
        for name in run(*git_, "diff", "--name-only", f"{r}^", r, "--", "data/moves").split():
            old, new = (json.loads(run(*git_, "show", f"{at}:{name}"))["verified"]["digest"] for at in (f"{r}^", r))
            pairs |= {new: old} if self.back else {old: new}
        if file.exists() and pairs:
            was = file.read_text()
            put(file, re.sub(r'"digest": "(\w+)"', lambda m: f'"digest": "{pairs.get(m[1], m[1])}"', was))

    def claude(self) -> None:
        """Claude Code keeps by its path what it knows about a folder."""
        file = PI / ".claude.json"
        if file.exists() and (rows := (data := json.loads(file.read_text())).get("projects")):
            data["projects"] = {self.named(k): v for k, v in rows.items()}
            if list(data["projects"]) != list(rows):
                put(file, json.dumps(data, indent=2, ensure_ascii=False))

    def sign_in(self) -> None:
        """Hermes keeps the profile that renews his sign-in at ChatGPT as it is. The new name leads there."""
        for link in (PI / ".hermes/profiles/teddypi", PI / ".local/bin/teddypi"):
            if link.with_name("tonypi").exists() and not link.exists():
                link.symlink_to("tonypi")
                os.lchown(link, PI.stat().st_uid, PI.stat().st_gid)

    def socket(self) -> None:
        """His body program listens under its new name now. Until his computer starts anew the old one leads there too."""
        old, new = (Path("/run", self.new, f"{name}.sock") for name in self.words[1])
        old.unlink(missing_ok=True)
        if new.is_symlink():  # from the way back
            new.unlink()
        old.symlink_to(new.name)

    def phone(self) -> None:
        """The bridge to his human's phone is another repository (iPeripheral) and gets its new name by itself. Whichever it
        has, it finds him."""
        at = f"/run/{self.new}"
        for pi, body in ("tonypi", "tonyd"), ("teddypi", "teddyd"):
            if (unit := UNITS / f"{pi}-phone.service").exists():
                note = unit.with_name(unit.name + ".d") / "his-name.conf"
                note.parent.mkdir(exist_ok=True)
                put(note, f"[Service]\nEnvironment={body.upper()}_SOCK={at}/{self.words[1][1]}.sock "
                          f"{pi.upper()}_SOCK={at}/agent.sock {pi.upper()}_VOICE_SOCK={at}/voice.sock\n")

    def rest(self, units: list[str]) -> None:
        """All of them stop, also what his computer is only about to start. A renewal of his sign-in at ChatGPT counts
        once: one that is under way ends first."""
        run("systemctl", "stop", *(n for n in units if n.endswith(".timer")), f"{self.old}-voice.service")
        for _ in range(240):
            if says("is-active", f"{self.old}-chatgpt-share.service") not in ("active", "activating"):
                break
            time.sleep(0.5)
        me = Path("/proc/self/cgroup").read_text()
        run("systemctl", "stop", *(n for n in units if f"/{n}" not in me))

    # ---- all of it ---------------------------------------------------------------------------------------------------

    def go(self) -> int:
        units = [p for p in sorted(UNITS.glob(f"{self.old}-*"))
                 if p.suffix in (".service", ".timer") and p.stem != f"{self.old}-phone"]
        folders = [self.path(f) for f in FOLDERS]
        if all(map(signpost, units)) and not any(f.exists() and not f.is_symlink() for f in (*folders, self.path(SET_UP))):
            for unit in units:
                self.gone(unit)
            run("systemctl", "daemon-reload")
            print("Everything on him has the new name.")
            return 0

        phones = [p.name for p in UNITS.glob("*pi-phone.service")]
        names = [p.name for p in units] + phones
        up = {n for n in names if says("is-active", n) in ("active", "activating")}
        on = {n for n in names if says("is-enabled", n) == "enabled"}
        if says("is-system-running") in ("initializing", "starting"):  # else who is silent on purpose stays silent
            up |= on
        self.step(self.rest, [p.name for p in units if not p.is_symlink()] + phones)
        self.step(self.set_up)
        for folder in folders:
            self.step(self.folder, folder)
        for path in map(self.path, TEXTS + KEYS):
            self.step(self.text, Path(self.named(str(path.parent))) / path.name)
        for part in (self.programs, self.trees, self.commands, self.scripts, self.claude, self.sign_in, self.counts, self.socket,
                     self.phone):
            self.step(part)
        for unit in units:
            self.step(self.unit, unit, unit.name in on)
        always = set()  # like tools/update.sh, which does not know them all when it is from an older version
        for name in (f"{self.new}-{part}.service" for part in (self.words[1][1], "lab", "dream", "mcp", "abilities")):
            if (made := self.made(name)) and not (UNITS / name).is_symlink():
                self.step(put, UNITS / name, made.read_text())
                always.add(name)
        if Path(self.named(SET_UP) if not self.back else SET_UP).is_dir():
            shutil.rmtree(self.path(SET_UP), ignore_errors=True)
        lock = Path(f"/run/lock/{self.new}-robot.lock")
        if not lock.exists() and (was := lock.with_name(f"{self.old}-robot.lock")).exists():
            lock.symlink_to(was)  # whoever holds the one has the other too
        self.step(run, "systemctl", "daemon-reload")
        self.step(run, "systemctl", "enable", "-q", *always)
        self.step(run, "udevadm", "control", "--reload-rules")
        self.step(run, "systemctl", "try-restart", "earlyoom")  # it spares his programs by their names
        os.sync()
        # nobody waits for that here: the bridge to the phone starts after his body program, and as long as the update to
        # this version is running, this very script is what goes by that name
        up = {n if n in phones else self.named(n) for n in up} | always
        self.step(run, "systemctl", "start", "--no-block", *sorted(n for n in up if (UNITS / n).exists()))
        print(f"Done, but for {len(self.wrong)}: {'; '.join(self.wrong)}" if self.wrong else "It is done.", flush=True)
        return bool(self.wrong)


# ----------------------------------------------------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("carry").add_argument("repo", nargs="?", default=".", type=Path)
    sub.add_parser("rename").add_argument("path", nargs="+", type=Path)
    sub.add_parser("him").add_argument("--back", action="store_true")
    args = ap.parse_args()
    if args.what == "him":
        sys.exit(Him(args.back).go())
    if args.what == "carry":
        return carry(Path(git(args.repo, "rev-parse", "--show-toplevel").strip()))
    for path in args.path:
        print(f"{path}: {rename(path)} files")


if __name__ == "__main__":
    main()
