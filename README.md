# agent-pr-mapping

See every GitHub PR your coding agents opened, grouped by the [Rex](https://www.superlogical.com/rex/docs/what-is-rex) session and tab each conversation runs in, with the PRs that need you at the top.

If you keep many Claude Code conversations open at once, PRs pile up across tabs, and it's hard to remember which conversation opened which PR, or which ones are waiting on you. `agent-prs` reads your agents' local conversation logs, finds the PRs each conversation created, and shows their live status from GitHub next to your Rex tab names.

```
 payments-api                                           3 open · 1 needs you
─────────────────────────────────────────────────────────────────────────────
 ⚑ Needs you    1  │ ● Validate webhook signatures      ↺ changes    #2037
 Webhooks       2  │
 Retry logic    1  │
 Refunds        2  │
 PR review      –  │
                   │ ────────────────────────────────────────────────────────
                   │ webhook-signatures  ·  payments-api
                   │ in Webhooks  ·  changes requested  ·  updated 2h ago
 updated just now  ·  ? keys
```

*(Illustration. Colors follow your terminal theme.)*

## What it does

- **One list per conversation.** The left panel lists your Rex tabs with their open PR counts. The right panel shows the selected tab's PRs.
- **"Needs you" first.** Open PRs with changes requested, failing checks, unresolved review comments waiting on you, or approval and ready to merge, from every session, each labeled with the session and tab it came from. Press `g` to jump to that tab.
- **Live status.** Open or draft, checks, and review state from GitHub, refreshed every few minutes.
- **Your order.** Move tabs with `J`/`K`, or press `s` to sort them by open PRs.
- **One key away.** `Alt+Cmd+P` in Rex opens it for the session you're in.

It only counts a PR as a conversation's own if the conversation created it: the PR came out of `gh pr create` or a create-PR tool (subagents included), or Claude Code recorded it as the conversation's PR and you're its author on GitHub. PRs a conversation only mentioned are hidden unless you press `d`.

A review comment counts as waiting on you when its thread isn't resolved or outdated and someone else (a reviewer or a review bot) commented last. Once you reply, it stops counting.

## Requirements

- macOS or Linux with `python3` (3.9+, standard library only)
- [Rex](https://www.superlogical.com/rex/docs/installation) with its `rex` CLI on your `PATH`
- The [GitHub CLI](https://cli.github.com/) (`gh`), signed in with `gh auth login`
- [Claude Code](https://docs.claude.com/en/docs/claude-code/overview). Other agents are on the roadmap.

## Install

```sh
git clone https://github.com/kushkhamesra/agent-pr-mapping.git
cd agent-pr-mapping
./install.sh --rex --hook
rex config reload
```

- `--rex` adds the **Alt+Cmd+P** shortcut to `~/.config/rex/init.lua`. Leave it out to add the shortcut yourself. It's in [`rex/init.lua`](rex/init.lua).
- `--hook` adds a Claude Code hook to `~/.claude/settings.json` that links each Rex tab to the conversation running in it (see below). It keeps your other settings and saves a backup first.

Turn on **Remote Control** in Rex Settings › General so `g` can switch tabs.

## Use

Press **Alt+Cmd+P** in any Rex session, or run `agent-prs` in a Rex tab.

| Key | Does |
| --- | --- |
| `↑` `↓` | Move |
| `←` `→` / `Tab` | Switch panel |
| `Enter` | Open the PR in your browser |
| `g` | Go to the Rex tab the PR came from (needs **Remote Control** on in Rex Settings › General) |
| `J` / `K` | Move the selected tab down / up (saved) |
| `s` | Sort tabs by open PRs |
| `a` | All sessions / just the session it was opened from (remembered) |
| `m` | Include merged and closed PRs |
| `d` | Include PRs a conversation only discussed |
| `r` | Refresh now |
| `v` | Switch between two panels and a single list |
| `?` | Show keys |
| `q` | Quit |

Other ways to run it:

```sh
agent-prs --this-session   # only the Rex session you're in (default: every session)
agent-prs --plain     # print once, no interactive screen
agent-prs --debug     # show what Rex reports and which conversation each tab matched
```

If `g` doesn't take you to the right tab, run with `AGENT_PRS_DEBUG=1 agent-prs`. Each press of `g` is logged to `~/.cache/agent-prs/goto.log`.

## How tabs are matched to conversations

With the hook installed, each time Claude Code starts, resumes, clears or compacts a conversation inside Rex, the hook records the conversation's ID against that terminal (Rex sets `$REX_BLOCK` in each one) in `~/.config/agent-prs/blocks.json`. A tab then shows the PRs of every conversation that ran in it, including ones from before a `/clear`.

Conversations that were already open when you installed the hook are linked the next time they start or resume. Until then, `agent-prs` also looks for a conversation ID in what Rex reports about a tab, including the terminal's resume records (for example a tab running `claude --resume <id>`), and finally in `~/.config/agent-prs/links.json`:

```json
{ "Session name": { "Tab name": "<Claude Code conversation id>" } }
```

A conversation's ID is its log file's name under `~/.claude/projects/`. `agent-prs --debug` shows which tabs matched.

Tabs you've named keep their names. A tab that still has Rex's placeholder name (like "Window 1679687c") shows its terminal's title instead, as Rex's sidebar does.

The hook prints nothing and always exits successfully, so it can't affect Claude. To remove it, delete its entry under `hooks.SessionStart` in `~/.claude/settings.json`.

## Moving from herdr

`herdr-to-rex` recreates your [herdr](https://github.com/herdrdev/herdr) workspaces as Rex sessions. Each tab resumes the same conversation in the same folder, and it fills in `links.json` for you.

```sh
herdr-to-rex --dry-run   # see the plan
herdr-to-rex             # create the sessions and tabs
```

Quit the agents in herdr first, so no conversation is open in two places. Claude Code resume is tested. Codex, Pi and OpenCode use each tool's resume flag. Split panes come over as their first pane only.

## Settings

`~/.config/agent-prs/config.json` (the installer copies [`config.example.json`](config.example.json) there):

| Setting | Default | Meaning |
| --- | --- | --- |
| `refresh_seconds` | `180` | How often to re-check GitHub (minimum 30) |
| `claude_dir` | `~/.claude` | Where Claude Code keeps its logs (`$CLAUDE_CONFIG_DIR` also works) |
| `hide_repo_names` | `[]` | `"owner/repo"` entries whose name isn't shown on each row, such as your main repo |
| `needs_you` | all `true` | Which of `changes_requested`, `failing_checks`, `unresolved_comments`, `approved` put a PR in "Needs you" |
| `default_view` | `"panels"` | `"panels"` or `"list"` |
| `scope` | `"all"` | `"all"` sessions, or `"session"` for just the one it's opened from. Pressing `a` overrides this and is remembered |

Your tab order, last view and last `a` choice are saved in `~/.config/agent-prs/prefs.json`.

## Privacy

Everything runs on your machine. `agent-prs` reads your local conversation logs and asks GitHub, through your own `gh` login, about the PRs it finds, and sends nothing anywhere else. The hook only writes conversation IDs to a local file. A cache of the PR links and statuses it found is kept in `~/.cache/agent-prs/`.

## Development

```sh
python3 tests/run_tests.py
```

The tests use a fake `rex`, a fake `gh` and sample logs, so they need neither installed.

## Roadmap

- Codex, OpenCode and Pi conversation logs
- A narrow sidebar mode to keep beside an agent tab

## License

[MIT](LICENSE)
