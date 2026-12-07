#!/usr/bin/env python3
"""End-to-end tests for agent-prs and herdr-to-rex, using a fake `rex`, a fake
`gh` and sample Claude Code logs in a throwaway home folder. No network, no
real Rex needed.  Run: python3 tests/run_tests.py"""
import json
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_PRS = os.path.join(ROOT, "bin", "agent-prs")
HERDR = os.path.join(ROOT, "bin", "herdr-to-rex")
HOOK = os.path.join(ROOT, "bin", "agent-prs-hook")

C1 = "aaaaaaaa-1111-4111-8111-111111111111"  # opens #101 and infra#7 (via a subagent), mentions #50
C2 = "bbbbbbbb-2222-4222-8222-222222222222"  # opens #90 (merged) and #120 (failing checks)
C3 = "cccccccc-3333-4333-8333-333333333333"  # linked only through links.json
S1 = "session:01aa0000-0000-7000-8000-000000000001"
S2 = "session:01aa0000-0000-7000-8000-000000000002"
S3 = "session:01aa0000-0000-7000-8000-000000000003"  # "Overview": no agent tabs

FAKE_REX = textwrap.dedent(f'''\
    #!/usr/bin/env python3
    import json, os, sys
    a = sys.argv[1:]
    log = os.path.join(os.environ["HOME"], "rex-calls.log")
    open(log, "a").write(json.dumps(a) + "\\n")
    client = None
    if a[:1] == ["-C"]:
        client, a = a[1], a[2:]
    def out(x): print(json.dumps(x))
    if a[:1] == ["ls"]:
        out({{"sessions": [{{"session_id": "{S1}", "label": "Payments"}},
                           {{"session_id": "{S2}", "label": "Docs"}},
                           {{"session_id": "{S3}", "label": "Overview"}}]}})
    elif a[:2] == ["window", "ls"]:
        s = a[a.index("-s") + 1]
        if s == "{S3}":
            wins = [("window:01aa-w9", "zsh", "block:01aa-b9"),
                    ("window:01aa-w8", "Window 1679687c", "block:01aa-b8")]
        elif s == "{S1}":
            wins = [("window:01aa-w1", "Webhooks", "block:01aa-b1"), ("window:01aa-w2", "Refunds", "block:01aa-b2")]
        else:
            wins = [("window:01aa-w3", "Guides", "block:01aa-b3")]
        out({{"session_id": s, "windows": [{{"window_id": w, "label": l,
             "layers": [{{"blocks": [{{"block_id": b, "label": "shell", "owner": "client:01aa-app"}}]}}]}} for w, l, b in wins]}})
    elif a[:2] == ["block", "ls"]:
        w = a[a.index("-w") + 1]
        out([{{"block_id": w.replace("w", "b"), "label": "shell"}}])
    elif a[:2] == ["block", "inspect"]:
        out({{"block_id": a[2]}})
    elif a[:2] == ["block", "call"]:
        method, b = a[2], a[a.index("-b") + 1]
        if method == "title":
            out({{"title": "⠂ AXI-1150 selective traversal" if b.endswith("b8") else "✳ Some task"}})
        elif method == "program_resume_records":
            convs = {{"b1": "{C1}", "b2": "{C2}"}}
            hit = [c for k, c in convs.items() if b.endswith(k)]
            out({{"records": [{{"program": "claude", "argv": ["claude", "--resume", c]}} for c in hit]}})
        else:
            sys.stderr.write("unknown method\\n"); sys.exit(1)
    elif a[:1] == ["new"]:
        out({{"session_id": "session:new-" + a[1].replace(" ", "-")}})
    elif a[:2] == ["window", "new"]:
        out({{"window_id": "window:new"}})
    elif a[:1] == ["actions"]:
        # the shape real Rex returns (from `rex -C <client> actions --json`)
        out([{{"name": "session.select", "kind": "client", "title": "Go to Session",
              "args": {{"type": "object", "required": ["session_id"], "properties": {{
                  "session_id": {{"type": "string"}}, "window_id": {{"type": "string"}}}}}}}},
             {{"name": "client.tab.goto", "kind": "client",
              "args": {{"type": "object", "properties": {{"index": {{"type": "integer"}}}}}}}}])
    elif a[:2] == ["do", "session.select"]:
        if client != "client:01aa-app" or not a[2].startswith("session_id=session:"):
            sys.stderr.write("unknown argument " + a[2] + "\\n"); sys.exit(1)
    elif a[:2] == ["do", "client.tab.goto"]:
        pass
    elif a[:1] == ["open"]:
        open(os.path.join(os.environ["HOME"], "opened.log"), "a").write(a[1] + "\\n")
    ''')

FAKE_GH = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, re, sys
    q = " ".join(sys.argv[1:])
    import os, time
    open(os.path.join(os.environ["HOME"], "gh-queries.log"), "a").write(q + "\\n")
    time.sleep(float(os.environ.get("FAKE_GH_SLEEP", "0")))
    st = {"101": ("OPEN", False, "SUCCESS", "REVIEW_REQUIRED"), "7": ("OPEN", True, "PENDING", None),
          "90": ("MERGED", False, "SUCCESS", "APPROVED"), "50": ("OPEN", False, "FAILURE", "CHANGES_REQUESTED"),
          "120": ("OPEN", False, "FAILURE", None), "130": ("OPEN", False, "SUCCESS", "APPROVED"),
          "140": ("OPEN", False, "FAILURE", "REVIEW_REQUIRED"), "150": ("OPEN", False, "SUCCESS", None)}
    data, cur = {"viewer": {"login": "me"}}, None
    others = {"150"}  # PRs written by someone else
    def thread(last, resolved=False, outdated=False):
        return {"isResolved": resolved, "isOutdated": outdated,
                "comments": {"nodes": [{"author": {"login": last}}]}}
    # #101: only the first thread is waiting on you
    threads = {"101": [thread("reviewer"), thread("me"), thread("reviewer", resolved=True),
                       thread("ai-review-bot", outdated=True)]}
    for m in re.finditer(r'(r\\d+): repository|p(\\d+): pullRequest', q):
        if m.group(1):
            cur = m.group(1); data[cur] = {}
        else:
            n = m.group(2); s = st.get(n, ("OPEN", False, "SUCCESS", None))
            data[cur]["p" + n] = {"number": int(n), "title": "PR %s title" % n, "url": "https://github.com/o/r/pull/" + n,
                "state": s[0], "isDraft": s[1], "reviewDecision": s[3], "headRefName": "branch-" + n,
                "baseRefName": "main", "updatedAt": "2026-01-01T00:00:00Z",
                "author": {"login": "teammate" if n in others else "me"},
                "reviewThreads": {"nodes": threads.get(n, [])},
                "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": s[2]}}}]}}
    print(json.dumps({"data": data}))
    ''')


def tool_use(i, cmd):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": "Bash", "input": {"command": cmd}}]}}


def tool_result(i, text):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": text}]}}


def write_jsonl(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


def setup():
    home = tempfile.mkdtemp(prefix="agent-prs-test-")
    bin_dir = os.path.join(home, "bin")
    os.makedirs(bin_dir)
    for name, body in (("rex", FAKE_REX), ("gh", FAKE_GH)):
        p = os.path.join(bin_dir, name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)
    proj = os.path.join(home, ".claude", "projects", "-Users-me-code")
    write_jsonl(os.path.join(proj, C1 + ".jsonl"), [
        {"type": "user", "message": {"role": "user", "content": "see https://github.com/o/r/pull/50"}},
        tool_use("t1", "gh pr create --fill"), tool_result("t1", "https://github.com/o/r/pull/101\n"),
    ])
    write_jsonl(os.path.join(proj, C1, "subagents", "agent-1.jsonl"), [
        tool_use("s1", "cd ../infra && gh pr create --draft"),
        tool_result("s1", [{"type": "text", "text": "https://github.com/o/infra/pull/7"}]),
    ])
    write_jsonl(os.path.join(proj, C2 + ".jsonl"), [
        tool_use("t2", "gh pr create"), tool_result("t2", "https://github.com/o/r/pull/90"),
        tool_use("t3", "gh pr create"), tool_result("t3", "https://github.com/o/r/pull/120"),
        # created with output hidden, then confirmed with `gh pr view`
        tool_use("t5", "gh pr create --draft >/dev/null"), tool_result("t5", ""),
        tool_use("t6", "gh pr view my-branch --json url"), tool_result("t6", "140 https://github.com/o/r/pull/140"),
        {"type": "pr-link", "prUrl": "https://github.com/o/r/pull/140"},
        {"type": "pr-link", "prUrl": "https://github.com/o/r/pull/150"},
    ])
    write_jsonl(os.path.join(proj, C3 + ".jsonl"), [
        tool_use("t4", "gh pr create"), tool_result("t4", "https://github.com/o/r/pull/130"),
    ])
    cfg = os.path.join(home, ".config", "agent-prs")
    os.makedirs(cfg)
    with open(os.path.join(cfg, "links.json"), "w") as f:
        json.dump({"Docs": {"Guides": C3}}, f)
    env = dict(os.environ, HOME=home, PATH=bin_dir + os.pathsep + os.environ["PATH"],
               XDG_CONFIG_HOME="", XDG_CACHE_HOME="", REX_BIN=os.path.join(bin_dir, "rex"))
    env.pop("CLAUDE_CONFIG_DIR", None)
    env.pop("REX_SESSION", None)
    return home, env


def run(env, *args):
    out = subprocess.run([sys.executable, AGENT_PRS, *args], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout


PASSED = []


def check(name, cond, detail=""):
    if not cond:
        print(f"FAIL  {name}\n{detail}")
        sys.exit(1)
    PASSED.append(name)
    print(f"ok    {name}")


def test_plain(env):
    out = run(env, "--plain", "--session", "Payments")
    check("shows every session by default, wherever it's opened", "== Payments ==" in out and "== Docs ==" in out, out)
    out = run(env, "--plain", "--session", "Payments", "--this-session")
    check("scopes to one session", "== Payments ==" in out and "Docs" not in out, out)
    check("opened PRs found, incl. subagent", "#101" in out and "#7 " in out, out)
    check("tab matched from Rex's resume records", "Webhooks" in out and "Refunds" in out and "#101" in out and "#120" in out, out)
    check("merged hidden by default", "#90" not in out, out)
    check("PR Claude Code linked and you wrote counts as opened", "#140" in out, out)
    check("PR Claude Code linked but someone else wrote stays hidden", "#150" not in out, out)
    check("discussed hidden by default", "#50" not in out, out)
    out = run(env, "--plain", "--all", "--closed", "--discussed")
    check("--all shows every session", "Docs" in out and "Guides" in out, out)
    check("links.json fallback works", "#130" in out, out)
    check("--closed and --discussed", "#90" in out and "#50" in out and "(discussed)" in out, out)
    check("someone else's linked PR shows as discussed", "#150" in out, out)


def test_scope_setting_and_memory(env, home):
    cfg = os.path.join(home, ".config", "agent-prs")
    json.dump({"scope": "session"}, open(os.path.join(cfg, "config.json"), "w"))
    out = run(env, "--plain", "--session", "Payments")
    check("scope setting can make one session the default", "== Payments ==" in out and "== Docs ==" not in out, out)
    os.remove(os.path.join(cfg, "config.json"))
    json.dump({"scope": "session"}, open(os.path.join(cfg, "prefs.json"), "w"))
    out = run(env, "--plain", "--session", "Payments")
    check("remembers the last a choice", "== Docs ==" not in out, out)
    out = run(env, "--plain", "--session", "Payments", "--all")
    check("--all overrides the remembered choice", "== Docs ==" in out, out)
    os.remove(os.path.join(cfg, "prefs.json"))


def test_tab_titles(env, home):
    # A tab still named "Window 1679687c" takes its terminal's title, minus Claude's spinner.
    blocks = os.path.join(home, ".config", "agent-prs", "blocks.json")
    json.dump({"block:01aa-b8": {"conversations": [C3]}}, open(blocks, "w"))
    out = run(env, "--plain", "--all", "--closed")
    check("placeholder tab names use the terminal title", "AXI-1150 selective traversal" in out and "Window 1679687c" not in out, out)
    check("tabs you named keep their name", "Webhooks" in out and "Some task" not in out, out)
    os.remove(blocks)


def test_overview_shows_everything(env):
    out = run(env, "--plain", "--session", "Overview")
    check("a session with no agent tabs shows every session", "== Payments ==" in out and "== Docs ==" in out, out)


def test_unresolved_comments(env):
    from importlib.machinery import SourceFileLoader
    mod = SourceFileLoader("agent_prs", AGENT_PRS).load_module()
    mod.VIEWER["login"] = "me"

    def t(last, resolved=False, outdated=False):
        return {"isResolved": resolved, "isOutdated": outdated, "comments": {"nodes": [{"author": {"login": last}}]}}
    base = {"state": "OPEN", "isDraft": False, "reviewDecision": "REVIEW_REQUIRED",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}}
    pr = dict(base, reviewThreads={"nodes": [t("reviewer"), t("me"), t("bot", resolved=True), t("bot", outdated=True)]})
    check("only threads waiting on you count", mod.waiting_comments(pr) == 1, mod.waiting_comments(pr))
    check("unresolved comments put a PR in Needs you", mod.needs_reason(pr) == "1 unresolved comment", mod.needs_reason(pr))
    check("comment count shows on the row", mod.badge(pr)[0] == "◇ 1 comment", mod.badge(pr))
    failing = dict(pr, commits={"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]})
    check("reasons combine", mod.needs_reason(failing) == "checks failing · 1 unresolved comment", mod.needs_reason(failing))
    approved = dict(base, reviewDecision="APPROVED", reviewThreads={"nodes": [t("reviewer")]})
    check("approved with open comments isn't 'ready to merge'", mod.needs_reason(approved) == "1 unresolved comment", mod.needs_reason(approved))
    replied = dict(base, reviewThreads={"nodes": [t("me")]})
    check("your reply clears it", mod.needs_reason(replied) is None, mod.needs_reason(replied))


def test_only_live_prs_rechecked(env, home):
    run(env, "--plain", "--all", "--closed")              # fills the cache
    cache = os.path.join(home, ".cache", "agent-prs", "statuses.json")
    data = json.load(open(cache))
    data["time"] = 0                                       # make it due for a refresh
    json.dump(data, open(cache, "w"))
    log = os.path.join(home, "gh-queries.log")
    open(log, "w").close()
    run(env, "--plain", "--all", "--closed")
    q = open(log).read()
    check("timed refresh re-checks open PRs", "p101:" in q, q[:300])
    check("timed refresh skips merged PRs", "p90:" not in q, q[:300])


def test_refresh_does_not_freeze(env, home):
    slow = dict(env, FAKE_GH_SLEEP="5")
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.clear()
        os.environ.update(slow, TERM="xterm-256color", COLUMNS="110", LINES="20")
        os.execvp(sys.executable, [sys.executable, AGENT_PRS, "--session", "Payments"])
    buf = b""

    def read(t):
        nonlocal buf
        end = time.time() + t
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.05)
            if r:
                try:
                    buf += os.read(fd, 65536)
                except OSError:
                    return

    read(3)                       # cache is warm, so the first screen is quick
    os.write(fd, b"r")            # forces a refresh that takes ~5s
    read(0.8)
    before = len(buf)
    started = time.time()
    os.write(fd, b"v")            # keys must still work during the refresh: switch view
    read(0.8)
    text = buf[before:].decode(errors="ignore")
    shown = buf.decode(errors="ignore")
    check("footer shows refresh progress", "Checking" in shown or "Refreshing" in shown, shown[-300:])
    check("keys still work during a slow refresh", "m:merged" in text and time.time() - started < 3, text[-300:])
    os.write(fd, b"q")
    read(1)


def test_config(env, home):
    with open(os.path.join(home, ".config", "agent-prs", "config.json"), "w") as f:
        json.dump({"hide_repo_names": ["o/infra"]}, f)
    out = run(env, "--plain", "--session", "Payments", "--this-session")
    check("hide_repo_names hides the repo label", "[infra]" not in out and "#7 " in out, out)
    os.remove(os.path.join(home, ".config", "agent-prs", "config.json"))


def test_debug(env):
    out = run(env, "--debug", "--session", "Payments")
    check("--debug reports matches", C1 in out and "timings:" in out, out)


def test_interactive(env, home):
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.clear()
        os.environ.update(env, TERM="xterm-256color", COLUMNS="100", LINES="20")
        os.execvp(sys.executable, [sys.executable, AGENT_PRS, "--session", "Payments"])
    buf = b""

    def read(t=1.0):
        nonlocal buf
        end = time.time() + t
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.05)
            if r:
                try:
                    buf += os.read(fd, 65536)
                except OSError:
                    return

    def alive():
        return os.waitpid(pid, os.WNOHANG) == (0, 0)

    read(3)
    text = buf.decode(errors="ignore")
    check("two-panel view draws", "Needs you" in text and "Webhooks" in text, text[-500:])
    for key in (b"\x1b[B", b"\x1bOB", b"\x1b", b"\x1b[A"):
        os.write(fd, key)
        read(0.5)
    check("arrow keys and Esc don't close it", alive())
    # arrows above leave Webhooks selected (Needs you -> Webhooks -> Refunds -> back up)
    os.write(fd, b"J")        # move it below Refunds
    read(0.8)
    prefs = json.load(open(os.path.join(home, ".config", "agent-prs", "prefs.json")))
    check("J reorders and saves", prefs.get("tab_order", {}).get("Payments", [])[:2] == ["Refunds", "Webhooks"], prefs)
    os.write(fd, b"\t")
    read(0.5)
    os.write(fd, b"\r")       # open the highlighted PR
    read(0.8)
    opened = open(os.path.join(home, "opened.log")).read() if os.path.exists(os.path.join(home, "opened.log")) else ""
    check("Enter opens the PR through rex open", "github.com" in opened, opened)
    os.write(fd, b"v")
    read(0.8)
    check("v switches view without quitting", alive())
    os.write(fd, b"q")
    read(1)
    check("q quits", not alive())


def test_needs_you_and_go_to(env, home):
    # Started in the Docs session: "Needs you" still lists Payments' failing PR,
    # labeled with where it came from, and g focuses that tab.
    os.makedirs(os.path.join(home, ".config", "agent-prs"), exist_ok=True)
    with open(os.path.join(home, ".config", "agent-prs", "prefs.json"), "w") as f:
        json.dump({"view": "panels"}, f)
    open(os.path.join(home, "rex-calls.log"), "w").close()
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.clear()
        os.environ.update(env, TERM="xterm-256color", COLUMNS="110", LINES="20")
        os.execvp(sys.executable, [sys.executable, AGENT_PRS, "--session", "Docs"])
    buf = b""

    def read(t=1.0):
        nonlocal buf
        end = time.time() + t
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.05)
            if r:
                try:
                    buf += os.read(fd, 65536)
                except OSError:
                    return

    read(3)
    text = buf.decode(errors="ignore")
    check("Needs you includes other sessions", "Payments › Refunds" in text, text[-800:])
    check("PR with a waiting comment is in Needs you", "PR 101 title" in text, text[-800:])
    os.write(fd, b"\t")
    read(0.5)
    # first Needs-you row is #101 from Payments › Webhooks (a review comment waits on you)
    os.write(fd, b"g")
    read(1.0)
    calls = [json.loads(l) for l in open(os.path.join(home, "rex-calls.log"))]
    selects = [c for c in calls if "session.select" in c]
    check("g shows that session and tab in the app",
          ["-C", "client:01aa-app", "do", "session.select", "session_id=" + S1, "window_id=window:01aa-w1"] in selects, selects)
    check("g doesn't count tabs by position", not any("client.tab.goto" in c for c in calls), calls[-5:])
    check("g shows where it switched", "Switched to" in buf.decode(errors="ignore"))
    os.write(fd, b"q")
    read(1)


def test_wide_layout_and_block_detection(env, home):
    # A very wide terminal: status and number must sit right after the titles,
    # and with no --session the tool finds its session from $REX_BLOCK.
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.clear()
        os.environ.update(env, TERM="xterm-256color", REX_BLOCK="block:01aa-b2")
        os.execvp(sys.executable, [sys.executable, AGENT_PRS, "--this-session"])
    import fcntl, struct, termios
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 20, 300, 0, 0))
    buf = b""
    end = time.time() + 3
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.05)
        if r:
            try:
                buf += os.read(fd, 65536)
            except OSError:
                break
    os.write(fd, b"q")
    time.sleep(0.5)
    text = buf.decode(errors="ignore")
    check("REX_BLOCK picks the session", "Payments" in text and "All sessions" not in text, text[-400:])
    # the needs-you row: find "PR 120 title" then the badge shortly after it
    import re
    plain = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", " ", text)
    m = re.search(r"PR 120 title.{0,40}?✗ checks", plain)
    check("status sits right after the title on wide screens", bool(m), plain[-600:])


def test_hook_links_new_tabs(env, home):
    def hook(block, sid, extra=None):
        e = dict(env, **(extra or {}))
        if block:
            e["REX_BLOCK"] = block
        else:
            e.pop("REX_BLOCK", None)
        return subprocess.run([sys.executable, HOOK], env=e, capture_output=True, text=True,
                              input=json.dumps({"session_id": sid, "cwd": "/code", "hook_event_name": "SessionStart",
                                                "source": "startup"}))
    blocks = os.path.join(home, ".config", "agent-prs", "blocks.json")
    r = hook(None, C1)
    check("hook does nothing outside Rex", r.returncode == 0 and not os.path.exists(blocks))
    r = hook("block:01aa-b9", C1)
    check("hook prints nothing (its output would go into Claude's context)", r.returncode == 0 and r.stdout == "" and r.stderr == "", r)
    hook("block:01aa-b9", C2)      # e.g. after /clear in the same tab
    data = json.load(open(blocks))
    check("hook remembers each conversation a tab ran", data["block:01aa-b9"]["conversations"] == [C1, C2], data)
    r = subprocess.run([sys.executable, HOOK], env=dict(env, REX_BLOCK="block:x"), input="not json",
                       capture_output=True, text=True)
    check("hook never fails Claude's startup", r.returncode == 0 and r.stdout == "")
    out = run(env, "--plain", "--all", "--closed")
    check("a tab with no link shows its PRs once the hook saw it", "== Overview ==" in out and "zsh" in out
          and "#101" in out.split("== Overview ==")[1] and "#120" in out.split("== Overview ==")[1], out)


def test_install_hook(home):
    h = os.path.join(home, "install-home")
    os.makedirs(os.path.join(h, ".claude"))
    settings = os.path.join(h, ".claude", "settings.json")
    existing = {"model": "opus", "hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "echo hi"}]}],
                                           "Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}
    json.dump(existing, open(settings, "w"))
    e = dict(os.environ, HOME=h, XDG_CONFIG_HOME="", PATH="/usr/bin:/bin")
    e.pop("CLAUDE_CONFIG_DIR", None)
    for _ in range(2):
        out = subprocess.run(["sh", os.path.join(ROOT, "install.sh"), "--hook"], env=e, capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
    data = json.load(open(settings))
    starts = data["hooks"]["SessionStart"]
    ours = [g for g in starts if any(x.get("command", "").endswith("/agent-prs-hook") for x in g["hooks"])]
    check("install --hook adds the hook once", len(ours) == 1, starts)
    check("install --hook keeps your other settings and hooks",
          data["model"] == "opus" and starts[0]["hooks"][0]["command"] == "echo hi" and "Stop" in data["hooks"], data)
    check("install --hook backs up settings first", os.path.exists(settings + ".bak-agent-prs"))
    check("install puts the hook on disk", os.access(os.path.join(h, ".local", "bin", "agent-prs-hook"), os.X_OK))


def test_herdr(env, home):
    hdir = os.path.join(home, ".config", "herdr")
    os.makedirs(hdir)
    with open(os.path.join(hdir, "session.json"), "w") as f:
        json.dump({"workspaces": [
            {"custom_name": "Work", "identity_cwd": "/code", "tabs": [
                {"custom_name": "API", "root_pane": 1, "panes": {"1": {"cwd": "/code/api", "agent_session": {"agent": "claude", "kind": "id", "value": C1}}}},
                {"custom_name": None, "root_pane": 2, "panes": {"2": {"cwd": "/code"}}},
            ]},
        ]}, f)
    out = subprocess.run([sys.executable, HERDR, "--dry-run"], env=env, capture_output=True, text=True).stdout
    check("herdr dry run plans tabs", "API: claude --resume " + C1 in out and "Tab 2: shell" in out, out)
    open(os.path.join(home, "rex-calls.log"), "w").close()
    out = subprocess.run([sys.executable, HERDR], env=env, capture_output=True, text=True).stdout
    calls = [json.loads(l) for l in open(os.path.join(home, "rex-calls.log"))]
    check("herdr import creates session then tab",
          calls[0][:2] == ["new", "Work"] and calls[1][:2] == ["window", "new"] and "Done." in out, (out, calls))
    links = json.load(open(os.path.join(home, ".config", "agent-prs", "links.json")))
    check("herdr import writes links.json", links.get("Work", {}).get("API") == C1, links)


def main():
    home, env = setup()
    try:
        test_plain(env)
        test_overview_shows_everything(env)
        test_scope_setting_and_memory(env, home)
        test_tab_titles(env, home)
        test_unresolved_comments(env)
        test_only_live_prs_rechecked(env, home)
        test_config(env, home)
        test_debug(env)
        test_interactive(env, home)
        test_needs_you_and_go_to(env, home)
        test_wide_layout_and_block_detection(env, home)
        test_refresh_does_not_freeze(env, home)
        test_hook_links_new_tabs(env, home)
        test_install_hook(home)
        test_herdr(env, home)
    finally:
        shutil.rmtree(home, ignore_errors=True)
    print(f"\nAll {len(PASSED)} checks passed.")


if __name__ == "__main__":
    main()
