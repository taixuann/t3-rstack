# Codex's hooks file passes no runtime. Antigravity's, which the installer
# writes on Windows, passes `antigravity`.
param([ValidateSet('codex', 'antigravity')] [string] $Runtime = 'codex')
$ErrorActionPreference = 'Stop'

# One sheet per machine; fall back to the host config directory when missing.
$configRoot = $env:XDG_CONFIG_HOME
if (-not $configRoot) {
    $configRoot = Join-Path $env:USERPROFILE '.config'
}
$sheet = Join-Path $configRoot 't3-rstack\models.md'
if ($Runtime -eq 'codex' -and -not (Test-Path -LiteralPath $sheet -PathType Leaf)) {
    $sheetRoot = $env:CODEX_HOME
    if (-not $sheetRoot) {
        $sheetRoot = Join-Path $env:USERPROFILE '.codex'
    }
    $sheet = Join-Path $sheetRoot 't3-rstack-models.md'
}
# Only a session T3 Code started gets the routing text, by the markers
# session-start.sh checks.
$t3 = $env:T3CODE_THREAD_ID -or $env:T3_ACP_MCP_ENDPOINT -or
    $env:CLAUDE_CODE_ENTRYPOINT -ceq 't3-code' -or
    $env:CODEX_INTERNAL_ORIGINATOR_OVERRIDE -ceq 'T3 Code' -or
    $env:GEMINI_HOME -match '[\\/]providers[\\/]antigravity[\\/]'
$off = -not $t3
$lines = @()
if ($t3 -and (Test-Path -LiteralPath $sheet -PathType Leaf)) {
    # An unreadable sheet leaves the hook on, as session-start.sh does.
    try {
        $bytes = [System.IO.File]::ReadAllBytes($sheet)
        # Windows PowerShell 5.1's `>` writes UTF-16 LE with a byte-order mark.
        $encoding = if ($bytes.Length -ge 2 -and $bytes[0] -eq 0xFF -and $bytes[1] -eq 0xFE) { [System.Text.Encoding]::Unicode } else { [System.Text.UTF8Encoding]::new($false) }
        $lines = $encoding.GetString($bytes).TrimStart([char]0xFEFF) -split "`n" | ForEach-Object { $_ -replace "`r$", '' }
        $off = $lines -ccontains 'session hook: off'
    } catch { }
}
if ($off) {
    if ($Runtime -eq 'antigravity') {
        [Console]::Write("{}`n")
    }
    exit 0
}

[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$context = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot 'session-start-context.md'), [System.Text.Encoding]::UTF8)
# The sheet's role lines follow the context, with its defaults and budget, as
# session-start.sh writes them.
$shown = @($lines | Where-Object { $_ -cmatch '^# (defaults|budget):' -or $_ -cnotmatch '^(#|session hook:|[ \t]*$)' })
if (@($shown | Where-Object { $_ -cnotmatch '^#' }).Count) {
    $context += "`nModel sheet ($sheet):`n" + (($shown | ForEach-Object { "$_`n" }) -join '')
}
if ($Runtime -eq 'antigravity') {
    # Antigravity reads a JSON reply and injects each step's text as a system
    # message. Escaped as session-start.sh escapes it, so both write the same bytes.
    $text = $context.Replace('\', '\\').Replace('"', '\"').Replace("`t", '\t').Replace("`r", '\r').Replace("`n", '\n')
    $context = '{"injectSteps":[{"systemMessage":{"systemMessage":"' + $text + '"}}]}' + "`n"
}
[Console]::Write($context)
