"""`teddy`: Teddy's memory, goals and autonomy from the shell (for the brain's own threads and for us).

  teddy memory                                   the snapshot a new thread gets
  teddy recall QUESTION [--limit N]              search everything he remembers; times work too ("the rug last Tuesday")
  teddy remember [--kind K] [--about WHO] [--replaces nID] [--at TIME --say WORDS [--every day] [--wake]] TEXT
                                                K: owner (default), home, body, lesson; --at makes it a reminder
  teddy forget WORDS [--sure]                    delete for good
  teddy journal [--kind K] TEXT                  something I did: task goal learn code note
  teddy history [--today] [--days N]             what happened, in order
  teddy diary [--days N]                         one line for each day
  teddy sleep                                    read what is new and tidy the memory now (happens by itself at night)
  teddy goal list [--all] | show ID | add TITLE [...] | update ID [...] | note ID TEXT | done ID [EVIDENCE]
            | drop ID [WHY] | block ID REASON | activate ID | pause ID
  teddy inbox [add TEXT | take]
  teddy say TEXT                                 speak through teddypi-voice
  teddy volume [softer | louder | whisper | normal | PERCENT]   how loud, 50 is normal
  teddy autonomy status | wander [MIN] | dream | stop | now | pause [MIN] | resume | body-pause [MIN]
  teddy settings [WORDS]                         what can be set about him, and how it is now: limits, safeties, habits,
                                                every constant in his code. Without words: what was changed
  teddy set NAME VALUE [--why TEXT]              change one while he runs: a number, on, off, "no limit", default
  teddy set NAME VALUE --default                 and he is made like that from now on: in his code, ten minutes later on GitHub.
                                                In a copy of his code (his workshop): only there
  teddy unset [NAME]                             take the last change back, or the last one of NAME
  teddy do [NAME [ARG=VALUE ...]]                something he has taught himself; without a name: all of it
  teddy build WISH                               a coding agent builds it into him: on a branch, tried, live, published
  teddy build --status | --more TEXT | --keep | --undo | --redo | --show   [--name WHICH, if not the latest]
  teddy build --branches | --branch BRANCH       which other versions of him there are; run one of them ("main": back)
  teddy live WHAT                                what you have just changed by hand in his running code: tries it, puts it to
                                                work, takes it back when it breaks him, commits and publishes it
  teddy search QUESTION                          the web, in a few seconds: two or three sentences and where they are from
  teddy models                                   which model does which job, and what is missing
  teddy accounts                                 what is left of the plans and credits they run on
  teddy credit NAME USD [--day N]                the owner's word: so many free dollars a month come with this API key, new
                                                on day N (anthropic, openai, gemini). 0: it is never used, as without this
  teddy login NAME [CODE]                        sign in with codex (ChatGPT), antigravity (Google) or claude: says what your
                                                human has to do, and with CODE hands on what the page has shown at the end
Add --json (after the subcommand) for machine output where it applies.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from teddypi.brain import store
from teddypi.mind import tools
from teddypi.mind.memory import memory, tell

# What the brain can file with `teddy remember`: kind, about, and what it rests on.
KINDS = {"owner": ("fact", "human", "owner"), "fact": ("fact", "human", "owner"), "home": ("fact", "home", "seen"),
         "body": ("fact", "self", "felt"), "lesson": ("lesson", "self", "felt")}


def _ts(t: float) -> str:
    return time.strftime("%m-%d %H:%M", time.localtime(t)) if t else "-"


def _out(args, data, text: str) -> None:
    print(json.dumps(data, ensure_ascii=False) if getattr(args, "json", False) else text)


def _goal_detail(g: dict) -> str:
    lines = [store.goal_line(g)]
    for k in ("why", "success", "next_step", "blocked_on"):
        if g.get(k):
            lines.append(f"  {k}: {g[k]}")
    lines.append(f"  attempts: {g.get('attempts', 0)}  last_worked: {_ts(g.get('last_worked', 0))}"
                 + (f"  rung: {g['rung']}" if g.get("rung") else ""))
    if g.get("evidence"):
        lines.append("  evidence: " + "; ".join(map(str, g["evidence"])))
    lines += [f"  note {_ts(n.get('t', 0))}: {n.get('text', '')}" for n in g.get("notes") or []]
    return "\n".join(lines)


def cmd_goal(args) -> int:
    a = args.action
    if a == "list":
        goals = store.list_goals(None if args.all else ("active", "proposed", "paused", "blocked"))
        _out(args, goals, "\n".join(store.goal_line(g) for g in goals) or "no goals")
        return 0
    if a == "add":
        gid = store.add_goal(" ".join(args.text), why=args.why or "", origin="owner" if args.owner else "self",
                             priority=args.priority, success=args.success or "", next_step=args.next_step or "",
                             needs_body=args.body, **({"state": args.state} if args.state else {}))
        _out(args, {"id": gid}, gid)
        return 0
    if not args.text:
        print("goal id needed", file=sys.stderr)
        return 2
    gid, rest = args.text[0], " ".join(args.text[1:])
    if a == "show":
        g = store.get_goal(gid)
        if g is None:
            print(f"no goal {gid}", file=sys.stderr)
            return 1
        _out(args, g, _goal_detail(g))
        return 0
    if a == "note":
        g = store.note_goal(gid, rest)
    elif a == "update":
        fields = {k: getattr(args, k) for k in ("title", "why", "success", "next_step", "state", "priority",
                                                "blocked_on", "evidence") if getattr(args, k) is not None}
        if args.body is not None:
            fields["needs_body"] = args.body
        if not fields:
            print("nothing to update", file=sys.stderr)
            return 2
        g = store.update_goal(gid, **fields)
    else:
        state = {"done": "done", "drop": "dropped", "block": "blocked", "activate": "active", "pause": "paused"}[a]
        fields = {"state": state}
        if a == "block":
            fields["blocked_on"] = rest or "unspecified"
        elif rest and a == "done":
            fields["evidence"] = rest
        if rest and a in ("drop", "pause"):
            store.note_goal(gid, f"{a}: {rest}")
        g = store.update_goal(gid, **fields)
    _out(args, g, store.goal_line(g))
    return 0


def cmd_autonomy(args) -> int:
    now = time.time()
    a = args.action
    if a == "pause":
        store.set_autonomy(paused_until=now + 60 * (args.minutes or 60), run_now=False)
    elif a == "resume":
        with store.locked():
            if store.autonomy_state()["dream_mode"] == "until-stop":
                store.set_autonomy(paused_until=0)  # resuming simulations must leave his body paused
            else:
                store.set_autonomy(paused_until=0, body_paused_until=0)
    elif a == "now":
        store.set_autonomy(paused_until=0, run_now=True)
    elif a == "wander":
        store.set_autonomy(paused_until=0, run_now=True, wander_until=now + 60 * (args.minutes or store.WANDER_MIN))
    elif a == "dream":  # local simulations, instead of a timed wander. A pause stays as it is
        store.set_autonomy(dream_mode="until-stop", run_now=False, wander_until=0, stop_at=now)
    elif a == "stop":  # the wandering, or when he does not wander, the dreams
        st = store.autonomy_state()
        wanders = st["run_now"] or st["wander_until"] > now
        store.set_autonomy(dream_mode=st["dream_mode"] if wanders else "off", run_now=False, wander_until=0, stop_at=now)
    elif a == "body-pause":
        store.set_autonomy(body_paused_until=now + 60 * (args.minutes or 30))
    if a in ("dream", "stop", "pause", "resume"):
        from teddypi.core import bus

        bus.publish("dream.control")
    st = store.autonomy_state()

    def left(k: str) -> int:
        return max(0, int((st.get(k, 0) - now) / 60))

    text = (f"dreams: {st['dream_mode']}  wander: {left('wander_until')} min  "
            f"paused: {left('paused_until')} min  body paused: {left('body_paused_until')} min  "
            f"run_now: {st['run_now']}  today: {st['sessions_today']} sessions, {st['tokens_today'] // 1000}k tokens  "
            f"last end: {_ts(st['last_session_end'])}")
    _out(args, st, text)
    return 0


def cmd_say(args) -> int:
    from teddypi.voice.client import VoiceClient

    try:
        said = VoiceClient(timeout=6).say(" ".join(args.text).strip())
    except (OSError, RuntimeError) as e:
        print(f"not said: {e}", file=sys.stderr)
        return 1
    print("ok" if said else "not yet: he says it as soon as nobody is talking")
    return 0


def cmd_volume(args) -> int:
    from teddypi.voice.client import VoiceClient

    to = args.to.rstrip("%")
    if not (to.isdigit() or to in ("", "softer", "louder", "whisper", "normal")):
        print(f"error: {args.to}: softer, louder, whisper, normal or a number", file=sys.stderr)
        return 1
    try:
        now = VoiceClient(timeout=6).call("volume", **({"percent": int(to)} if to.isdigit() else {"to": to}))
    except (OSError, RuntimeError) as e:
        print(f"no answer: {e}", file=sys.stderr)
        return 1
    print(f"{now['percent']} percent" + (f", before {now['was']}" if now["was"] != now["percent"] else ""))
    return 0


def cmd_remember(args) -> int:
    text = " ".join(args.text)
    if args.at:
        said = tools.call("remember", {"text": text, "about": args.about or "human", "remind_at": args.at,
                                       "say": args.say or ("" if args.do else text),
                                       "every": args.every, "wake": args.wake, "do": args.do})
        print(said)
        return int(not said.startswith("Noted"))
    kind, about, source = KINDS[args.kind]
    print(f"n{memory().note(text, kind, args.about or about, weight=4, source=source,
                            replaces=[int(x.lstrip('n')) for x in args.replaces])}")
    return 0


def cmd_history(args) -> int:
    midnight = time.mktime((*time.localtime()[:3], 0, 0, 0, 0, 0, -1))
    events = memory().events(since=midnight - 86400 * (0 if args.today else max(1, args.days) - 1), n=args.limit)
    _out(args, events, "\n".join(f"{_ts(e['t'])} [{e['kind']}] {e['text'][:400]}" for e in events) or "nothing yet")
    return 0


def cmd_sleep(args) -> int:
    from teddypi.mind import observer

    while (read := observer.observe()) is not None:
        print("read:", json.dumps(read))
    print("slept:", json.dumps(observer.sleep(), ensure_ascii=False))
    return 0


def cmd_models(args) -> int:
    """As the voice service sees it: it has the keys and knows what failed lately. Else as this shell does."""
    from teddypi.mind import accounts, models
    from teddypi.voice.client import VoiceClient

    try:
        got = VoiceClient(timeout=40).call("models")
    except (OSError, RuntimeError):
        accounts.look()
        got = {"jobs": models.status(), "accounts": accounts.table()}
    if args.cmd == "accounts":
        _out(args, got["accounts"], "\n".join(f"{a['account']:12s} " + (
            a["missing"] or ", ".join(filter(None, (a["resting"], a["left"]))) or "nothing known yet") for a in got["accounts"]))
        return 0
    jobs = got["jobs"]

    def line(r: dict) -> str:
        state = r["missing"] or (f"rests: {r['resting']}" if r["resting"] else f"{r['seconds']:.1f} s" if r["seconds"] else "")
        return r["route"] + (f" ({state})" if state else "")
    _out(args, jobs, "\n".join(f"{j['job']:6s} " + ", ".join(map(line, j["routes"])) for j in jobs))
    return 0


def cmd_settings(args) -> int:
    from teddypi.core import settings

    if args.cmd == "settings":
        rows = settings.find(" ".join(args.words), 12) if args.words or not args.all else settings.all()
        _out(args, rows, "\n".join(f"{r['name']}: {settings.spoken(r['value'], r.get('unit', ''))}"
                                   + (f" (made as {settings.spoken(r['default'])})" if "default" in r else "") + f". {r['says']}"
                                   for r in rows) or ("nothing fits" if args.words else "nothing was changed"))
        return 0
    if args.cmd == "set" and args.default and settings.a_copy():
        got = settings.write(args.name, args.value)
        _out(args, got, f"{got['name']}: {settings.spoken(got['is'], got['unit'])} in {', '.join(got['files'])}, before it was "
             f"{settings.spoken(got['was'])}" + "".join(f"\n  {line}" for line in ["This may still speak of that:"] * bool(got["still"])
                                                      + got["still"]))
        return 0
    if args.cmd == "unset":
        got = settings.undo(" ".join(args.name))
    else:
        how = {"why": args.why, "default": args.default}
        got = settings.change(args.name, args.value, **how)
        if "ask" in got and sys.stdin.isatty() and input(f"{got['ask']} (yes or no) ").strip().lower() in ("y", "yes"):
            got = settings.change(args.name, args.value, **how, sure=True)
    _out(args, got, got.get("ask") or f"{got['name']}: {settings.spoken(got['is'], got.get('unit', ''))}, before it was "
         f"{settings.spoken(got['was'])}" + (f". After a new start of {' and '.join(got['after'])}" if got.get("after") else "")
         + (f". {got['default']}" if got.get("default") else ""))
    return 0 if got["ok"] else 1


def cmd_do(args) -> int:
    from teddypi import abilities

    if not args.name:
        got = abilities.ask("list")
        _out(args, got, "\n".join([f"{a['name']}({', '.join(a['takes'].get('properties', {}))}): {a['says'].partition(chr(10))[0]}"
                                   for a in got["abilities"]] + [f"{k} can't be used: {v}" for k, v in got["wrong"].items()])
             or "nothing yet: teddy build WISH")
        return 0
    plain = [a for a in args.given if "=" not in a]
    got = abilities.do(args.name, " ".join(plain) if plain else dict(a.split("=", 1) for a in args.given))
    says = got.get("says", got.get("why"))
    _out(args, got, says if isinstance(says, str) else json.dumps(says, ensure_ascii=False, indent=1))
    return 0 if got["ok"] else 1


def cmd_build(args) -> int:
    from teddypi import workshop

    if args.cmd == "live":
        name = workshop.start(" ".join(args.what), by_hand=True)["name"]
        print(workshop.wait(name))
        return 0
    if args.branches:
        print(workshop.branches())
    elif args.branch:
        print(workshop.branch(args.branch)["says"])
    elif args.more:
        print(workshop.more(args.more, args.name))
    elif args.keep:
        print(workshop.keep(args.name, sure=sys.stdin.isatty()))
    elif args.undo or args.redo or args.show:
        print((workshop.undo if args.undo else workshop.redo if args.redo else workshop.show)(args.name))
    elif args.status or not args.wish:
        print(workshop.status(args.name))
    else:
        print("{says} ({name})".format(**workshop.start(" ".join(args.wish))))
    return 0


def cmd_login(args) -> int:
    """For a brain with a shell as much as for people: without a terminal it does not wait."""
    from teddypi.mind import signin
    from teddypi.mind.accounts import NAMES

    if args.code:
        signin.answer(args.name, args.code)
    elif (now := signin.start(args.name))["state"] == "waiting":
        print(now["says"], now["url"] if now["wants"] else "", sep="\n", flush=True)
        if now["wants"] and sys.stdin.isatty():
            signin.answer(args.name, input(f"{now['wants']}: "))
        elif now["wants"]:
            print(f"Then: teddy login {args.name} '{now['wants']}'")
    if args.code or sys.stdin.isatty():
        now = signin.finish(args.name, 90 if args.code else signin.WAITS_S)
    print({"done": f"He is signed in with {NAMES[args.name]}.", "failed": f"It did not work: {now.get('why')}"}.get(
        now["state"], "It waits for that in the background for 15 minutes."))
    return now["state"] == "failed"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="teddy", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    js = argparse.ArgumentParser(add_help=False)
    js.add_argument("--json", action="store_true")

    sub.add_parser("memory", help="print the memory snapshot").add_argument("--max-chars", type=int, default=8000)
    r = sub.add_parser("remember", help="keep a fact, or set a reminder")
    r.add_argument("--kind", choices=KINDS, default="owner")
    r.add_argument("--about", help="human, self, home, or the name of a person, place or thing")
    r.add_argument("--replaces", nargs="*", default=[], help="ids (n12) of memories this makes untrue")
    r.add_argument("--at", default="", help="reminder: \"18:30\", \"tomorrow 08:00\", 2026-12-31T18:00, or \"10 minutes\"")
    r.add_argument("--every", default="", help="a reminder that comes again: day, weekday, week or \"2 hours\"")
    r.add_argument("--say", default="", help="reminder: the sentence to say then")
    r.add_argument("--do", default="", help="what he does then by himself: a move, a song, or an ability and what it takes")
    r.add_argument("text", nargs="+")
    r.add_argument("--wake", action="store_true", help="an alarm: he calls until somebody answers")
    f = sub.add_parser("forget", help="delete memories for good")
    f.add_argument("--sure", action="store_true", help="also when many match")
    f.add_argument("text", nargs="+")
    j = sub.add_parser("journal", help="add a journal line")
    j.add_argument("--kind", default="note")
    j.add_argument("text", nargs="+")

    g = sub.add_parser("goal", parents=[js], help="the goal ledger")
    g.add_argument("action", choices=["list", "show", "add", "update", "note", "done", "drop", "block", "activate",
                                      "pause"])
    g.add_argument("text", nargs="*", help="TITLE for add; ID [TEXT] otherwise")
    g.add_argument("--all", action="store_true", help="list: include done and dropped")
    g.add_argument("--owner", action="store_true", help="add: the owner asked for it (starts active)")
    g.add_argument("--body", action=argparse.BooleanOptionalAction, default=None, help="needs the body")
    g.add_argument("--priority", type=int, default=None, help="1 (highest) to 5")
    g.add_argument("--state", choices=store.STATES)
    for opt in ("--title", "--why", "--success", "--next-step", "--blocked-on", "--evidence"):
        g.add_argument(opt)

    rc = sub.add_parser("recall", parents=[js], help="search everything he remembers")
    rc.add_argument("query", nargs="+")
    rc.add_argument("--limit", type=int, default=8)

    ib = sub.add_parser("inbox", parents=[js], help="things to tell the owner")
    ib.add_argument("action", nargs="?", choices=["list", "add", "take"], default="list")
    ib.add_argument("text", nargs="*")

    sy = sub.add_parser("say", help="speak through the voice service")
    sy.add_argument("text", nargs="+")

    vo = sub.add_parser("volume", help="how loud he talks and plays")
    vo.add_argument("to", nargs="?", default="", help="softer, louder, whisper, normal, or percent (50 is normal)")

    au = sub.add_parser("autonomy", parents=[js], help="the autonomy scheduler's switches")
    au.add_argument("action", nargs="?", default="status",
                    choices=["status", "wander", "dream", "stop", "now", "pause", "resume", "body-pause"])
    au.add_argument("minutes", nargs="?", type=float)

    h = sub.add_parser("history", parents=[js], help="what happened, in order")
    h.add_argument("--today", action="store_true")
    h.add_argument("--days", type=int, default=2)
    h.add_argument("--limit", type=int, default=60)
    dy = sub.add_parser("diary", help="one line for each day")
    dy.add_argument("--days", type=int, default=14)
    sub.add_parser("sleep", help="read what is new and tidy the memory now")
    se = sub.add_parser("settings", parents=[js], help="what can be set about him, and how it is now")
    se.add_argument("words", nargs="*")
    se.add_argument("--all", action="store_true", help="every one that has a name of its own")
    st = sub.add_parser("set", parents=[js], help="change a setting while he runs")
    st.add_argument("name")
    st.add_argument("value")
    st.add_argument("--why", default="")
    st.add_argument("--default", action="store_true", help="and he is made like that from now on")
    sub.add_parser("unset", parents=[js], help="take a change back").add_argument("name", nargs="*")
    do = sub.add_parser("do", parents=[js], help="something he has taught himself")
    do.add_argument("name", nargs="?", default="")
    do.add_argument("given", nargs="*")
    bu = sub.add_parser("build", help="a coding agent builds something into him")
    bu.add_argument("wish", nargs="*")
    for flag in ("status", "keep", "undo", "redo", "show", "branches"):
        bu.add_argument(f"--{flag}", action="store_true")
    for flag in ("more", "branch", "name"):
        bu.add_argument(f"--{flag}", default="")
    sub.add_parser("live", help="what was changed by hand in his running code goes to work").add_argument("what", nargs="+")
    sub.add_parser("search", help="look something up on the web").add_argument("question", nargs="+")
    ho = sub.add_parser("how", help="how something of him works, from his own papers")
    ho.add_argument("question", nargs="+")
    ho.add_argument("--code", action="store_true", help="also the places in his code")
    sub.add_parser("models", parents=[js], help="which model does which job")
    sub.add_parser("accounts", parents=[js], help="what is left of the plans and credits")
    lo = sub.add_parser("login", help="sign in with a provider")
    lo.add_argument("name", choices=["codex", "antigravity", "pi", "claude"])
    lo.add_argument("code", nargs="?", default="")
    cr = sub.add_parser("credit", help="how many free dollars a month come with an API key")
    cr.add_argument("name", help="anthropic, openai or gemini")
    cr.add_argument("usd", type=float)
    cr.add_argument("--day", type=int, default=1, help="of the month, on which it is new")

    args = p.parse_args(argv)
    try:
        if args.cmd == "memory":
            print(store.memory_snapshot(args.max_chars))
        elif args.cmd == "remember":
            return cmd_remember(args)
        elif args.cmd == "forget":
            print(tools.delete(" ".join(args.text), args.sure))
        elif args.cmd == "journal":
            store.journal(args.kind, " ".join(args.text))
            print("ok")
        elif args.cmd == "goal":
            if args.action == "add" and args.priority is None:
                args.priority = 2 if args.owner else 3
            return cmd_goal(args)
        elif args.cmd == "recall":
            hits = memory().recall(" ".join(args.query), args.limit, touch=True)
            _out(args, hits, "\n".join(map(tell, hits)) or "no matches")
        elif args.cmd == "inbox":
            if args.action == "add":
                n = store.inbox_add(" ".join(args.text))
                _out(args, {"queued": n}, f"{n} queued")
            else:
                items = store.inbox_take() if args.action == "take" else store.inbox_list()
                _out(args, items, "\n".join(f"- {x}" for x in items) or "inbox empty")
        elif args.cmd == "say":
            return cmd_say(args)
        elif args.cmd == "volume":
            return cmd_volume(args)
        elif args.cmd == "autonomy":
            return cmd_autonomy(args)
        elif args.cmd in ("settings", "set", "unset"):
            return cmd_settings(args)
        elif args.cmd == "do":
            return cmd_do(args)
        elif args.cmd == "search":
            from teddypi.mind.models import search

            print(search(" ".join(args.question)))
        elif args.cmd == "how":
            from teddypi.mind import myself

            print(myself.how(" ".join(args.question), 6 if args.code else 3, args.code) or "nothing about that in his papers")
        elif args.cmd in ("build", "live"):
            return cmd_build(args)
        elif args.cmd == "diary":
            days = memory().notes(("day",))[-args.days:]
            print("\n".join(f"{time.strftime('%a %d %b', time.localtime(d['t']))}: {d['text']}" for d in days) or "empty")
        elif args.cmd == "credit":
            from teddypi.mind import accounts

            accounts.allow(args.name, args.usd, args.day)
            print(accounts.says(args.name) if args.usd else f"{accounts.NAMES[args.name]} is not used.")
        elif args.cmd == "login":
            return cmd_login(args)
        elif args.cmd in ("history", "sleep", "models", "accounts"):
            return {"history": cmd_history, "sleep": cmd_sleep}.get(args.cmd, cmd_models)(args)
    except (KeyError, ValueError, RuntimeError) as e:
        print(f"error: {e.args[0] if e.args else e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
