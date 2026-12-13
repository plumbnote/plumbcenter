# Launch smoke test: the exe must open its window and exit 0 on its own (--smoke-test).
param([Parameter(Mandatory)][string]$Exe, [Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = "Stop"
$env:PLUMBNOTE_HOME = Join-Path $env:TEMP ("plumbcenter-smoke-" + [guid]::NewGuid())
try {
$p = Start-Process -FilePath $Exe -ArgumentList "--smoke-test" -PassThru
if (-not $p.WaitForExit(60000)) { $p.Kill(); throw "Smoke test: exe still running after 60 s" }
if ($p.ExitCode -ne 0) { throw "Smoke test: exe exited with code $($p.ExitCode)" }
$v = (Get-Item -LiteralPath $Exe).VersionInfo
if ($v.ProductVersion -ne $Version) { throw "Smoke test: version metadata is '$($v.ProductVersion)', expected $Version" }
Write-Output "Smoke test OK ($Exe, version $($v.ProductVersion))"

# `PlumbCenter.exe mcp` answers an MCP initialize and `skill path` names the bundled SKILL.md.
function Invoke-Exe([string]$Arguments, [string]$Stdin) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo $Exe
    $psi.Arguments = $Arguments
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $proc = [System.Diagnostics.Process]::Start($psi)
    if ($Stdin) { $proc.StandardInput.WriteLine($Stdin) }
    $proc.StandardInput.Close()
    $out = $proc.StandardOutput.ReadToEnd()
    if (-not $proc.WaitForExit(60000)) { $proc.Kill(); throw "Smoke test: '$Arguments' still running after 60 s" }
    if ($proc.ExitCode -ne 0) { throw "Smoke test: '$Arguments' exited with code $($proc.ExitCode): $out" }
    return $out
}
$init = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}'
$reply = (Invoke-Exe "mcp" $init).Trim().Split("`n")[0] | ConvertFrom-Json
if ($reply.result.serverInfo.name -ne "plumbcenter") { throw "Smoke test: mcp initialize got $($reply | ConvertTo-Json -Compress)" }
$skill = (Invoke-Exe "skill path" "").Trim()
if (-not $skill.EndsWith("SKILL.md") -or -not (Test-Path -LiteralPath $skill)) { throw "Smoke test: skill path printed '$skill'" }
Write-Output "Smoke test OK (mcp initialize, skill path $skill)"
} finally {
    # The exe wrote its state there; leave no plumbcenter-smoke-* folders behind in %TEMP%.
    if (Test-Path -LiteralPath $env:PLUMBNOTE_HOME) { Remove-Item -Recurse -Force -LiteralPath $env:PLUMBNOTE_HOME -ErrorAction SilentlyContinue }
}
