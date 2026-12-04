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
./install.sh --rex      # installs to ~/.local/bin and adds the Alt+Cmd+P shortcut
rex config reload
```

Leave out `--rex` if you'd rather add the shortcut yourself. It's in [`rex/init.lua`](rex/init.lua).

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
| `a` | This session / all sessions |
| `m` | Include merged and closed PRs |
| `d` | Include PRs a conversation only discussed |
| `r` | Refresh now |
| `v` | Switch between two panels and a single list |
| `?` | Show keys |
| `q` | Quit |

Other ways to run it:

```sh
agent-prs --all       # every session
agent-prs --plain     # print once, no interactive screen
agent-prs --debug     # show what Rex reports and which conversation each tab matched
```

If `g` doesn't take you to the right tab, run with `AGENT_PRS_DEBUG=1 agent-prs`. Each press of `g` is logged to `~/.cache/agent-prs/goto.log`.

## How tabs are matched to conversations

`agent-prs` searches what Rex reports about each tab for a conversation ID (for example, a tab running `claude --resume <id>`). When Rex doesn't report one, it falls back to `~/.config/agent-prs/links.json`:

```json
{ "Session name": { "Tab name": "<Claude Code conversation id>" } }
```

You'll find a conversation's ID as the log file name under `~/.claude/projects/`. `agent-prs --debug` shows which tabs matched.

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

Your tab order and last view are saved in `~/.config/agent-prs/prefs.json`.

## Privacy

Everything runs on your machine. `agent-prs` reads your local conversation logs and asks GitHub, through your own `gh` login, about the PRs it finds. It sends nothing anywhere else. A cache of the PR links and statuses it found is kept in `~/.cache/agent-prs/`.

## Development

```sh
python3 tests/run_tests.py
```

The tests use a fake `rex`, a fake `gh` and sample logs, so they need neither installed.

## Roadmap

- Codex, OpenCode and Pi conversation logs
- A narrow sidebar mode to keep beside an agent tab
- Matching new Rex tabs to conversations automatically, without `links.json`

## License

[MIT](LICENSE)
