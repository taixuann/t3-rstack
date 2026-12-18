#!/bin/sh
set -eu

# Each runtime's hooks file passes its own name.
# Literal plugin paths, so a static reader of the hooks files can follow them.
# A runtime that reads a JSON reply sets the text around the context string.
script_root=$(cd "$(dirname "$0")/.." && pwd)
reply_head=
reply_tail=
case "${1:-}" in
  claude)
    home_sheet="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/rules/t3-rstack-models.md"
    [ -f "$home_sheet" ] || home_sheet="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/t3-rstack-models.md"
    reader="${CLAUDE_PLUGIN_ROOT:-$script_root}/skills/setup-research/scripts/read-sheet.sh"
    context="${CLAUDE_PLUGIN_ROOT:-$script_root}/hooks/session-start-context.md"
    ;;
  codex)
    home_sheet="${CODEX_HOME:-$HOME/.codex}/t3-rstack-models.md"
    reader="${CLAUDE_PLUGIN_ROOT:-$script_root}/skills/setup-research/scripts/read-sheet.sh"
    context="${CLAUDE_PLUGIN_ROOT:-$script_root}/hooks/session-start-context.md"
    ;;
  antigravity)
    home_sheet=
    reader="${PLUGIN_ROOT:-$script_root}/skills/setup-research/scripts/read-sheet.sh"
    context="${PLUGIN_ROOT:-$script_root}/hooks/session-start-context.md"
    # Antigravity injects each step's text as a system message.
    reply_head='{"injectSteps":[{"systemMessage":{"systemMessage":'
    reply_tail='}}]}'
    ;;
  devin)
    home_sheet=
    reader="${CLAUDE_PLUGIN_ROOT:-$script_root}/skills/setup-research/scripts/read-sheet.sh"
    context="${CLAUDE_PLUGIN_ROOT:-$script_root}/hooks/session-start-context.md"
    # Devin injects SessionStart context only from this JSON on stdout.
    reply_head='{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":'
    reply_tail='}}'
    ;;
  kiro)
    # Kiro names no plugin root, so the installer's hooks file passes it.
    home_sheet=
    kiro_root="${2:-$script_root}"
    reader="$kiro_root/skills/setup-research/scripts/read-sheet.sh"
    context="$kiro_root/hooks/session-start-context.md"
    ;;
  *)
    echo "session-start.sh: unknown runtime '${1:-}' (expected claude, codex, antigravity, devin, or kiro)" >&2
    exit 2
    ;;
esac

# One sheet per machine; fall back to the host config directory when missing.
sheet="${XDG_CONFIG_HOME:-$HOME/.config}/t3-rstack/models.md"
[ -f "$sheet" ] || sheet=$home_sheet

# A sheet that cannot be decoded counts as missing, so injection stays on.
if ! { [ -n "$sheet" ] && [ -f "$sheet" ] && [ -r "$sheet" ] && normalized=$(sh "$reader" "$sheet"); }; then
  normalized=
fi

# The routing text names T3's tools, so only a session T3 Code started gets it.
# T3 sets T3CODE_THREAD_ID and CLAUDE_CODE_ENTRYPOINT=t3-code for Claude Code,
# CODEX_INTERNAL_ORIGINATOR_OVERRIDE for Codex, T3CODE_THREAD_ID and
# T3_ACP_MCP_ENDPOINT for an ACP agent such as Kiro, and a GEMINI_HOME in its
# state directory for Antigravity. A plain terminal and another app set none.
t3=false
if [ -n "${T3CODE_THREAD_ID:-}" ] || [ -n "${T3_ACP_MCP_ENDPOINT:-}" ] ||
  [ "${CLAUDE_CODE_ENTRYPOINT:-}" = t3-code ] ||
  [ "${CODEX_INTERNAL_ORIGINATOR_OVERRIDE:-}" = 'T3 Code' ]; then
  t3=true
fi
case "${GEMINI_HOME:-}" in
  */providers/antigravity/*) t3=true ;;
esac

off=false
if ! $t3 || printf '%s\n' "$normalized" | grep -qx 'session hook: off'; then
  off=true
fi

# The sheet's role lines follow the context, with its defaults and budget, so
# a chat has its targets before it picks a tool for its first subagent. Other
# comments, blank lines, and the `session hook:` line stay out, and a sheet
# with no role line adds nothing.
sheet_lines() {
  printf '%s\n' "$normalized" | sheet=$sheet awk '
    /^# (defaults|budget):/ { lines = lines $0 "\n" }
    !/^(#|session hook:|[ \t]*$)/ { lines = lines $0 "\n"; roles++ }
    END { if (roles) printf "\nModel sheet (%s):\n%s", ENVIRON["sheet"], lines }'
}

if [ -n "$reply_head" ]; then
  if $off; then
    echo '{}'
  else
    sheet_lines | awk -v head="$reply_head" -v tail="$reply_tail" 'BEGIN { printf "%s\"", head }
      { gsub(/\\/, "\\\\"); gsub(/"/, "\\\""); gsub(/\t/, "\\t"); gsub(/\r/, "\\r"); printf "%s\\n", $0 }
      END { print "\"" tail }' "$context" -
  fi
elif ! $off; then
  cat "$context"
  if [ "$1" = kiro ]; then
    printf '\n%s%s%s\n' \
      "On Kiro, t3-rstack's skills have bare names. \`t3-rstack:<name>\` is the \`<name>\` skill, and \`/t3-rstack:<name>\` is \`/<name>\`. \`<plugin root>\` is \`" \
      "$kiro_root" \
      "\`. Kiro reaches each skill through a link, so a skill's path does not lead there. T3's tools come from the \`t3-code\` MCP server, and Kiro can defer MCP tools. Load \`delegate_task\` and each other T3 tool with the tool-loading tool before its first call."
  fi
  sheet_lines
fi
