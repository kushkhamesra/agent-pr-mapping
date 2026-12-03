-- agent-prs for Rex: Alt+Cmd+P opens a tab with the PRs from this session's
-- agent conversations. Add this to ~/.config/rex/init.lua (install.sh --rex does
-- it for you), then run `rex config reload`.

rex.action{
  name  = "agent_prs",
  title = "Show PRs for This Session",
  run   = function(ctx, args)
    local w, err = rex.session.new_window{
      layout = rex.layout.block{
        flavor  = "com.superlogical.terminal.shell",
        options = { command = { os.getenv("HOME") .. "/.local/bin/agent-prs", "--session", ctx.session_id } },
      },
    }
    if err ~= nil then error(err, 0) end
    return { window_id = w.window_id }
  end,
}
rex.bind("alt+cmd+p", "agent_prs")
