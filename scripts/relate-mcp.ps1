# Host launcher only: no host Python, Node, Relate, or Bash required.
$ErrorActionPreference = 'Stop'
$packageDir = Split-Path -Parent $PSScriptRoot
$env:RELATE_TAP_CLIENT_CWD = (Get-Location).Path
# Hostname is connection metadata; UserName supplies the durable Host OS User.
$env:RELATE_TAP_CLIENT_HOST = [System.Net.Dns]::GetHostName()
$env:RELATE_TAP_CLIENT_USERNAME = [Environment]::UserName
if ([string]::IsNullOrWhiteSpace($env:RELATE_TAP_CLIENT_USERNAME)) { throw "Could not resolve Host OS User" }
$env:RELATE_TAP_CLIENT_ORIGIN = ''
$env:RELATE_TAP_CLIENT_GIT_DIR = ''
if (Get-Command git -ErrorAction SilentlyContinue) {
    try { $env:RELATE_TAP_CLIENT_ORIGIN = (git remote get-url origin 2>$null | Out-String).Trim() } catch { $env:RELATE_TAP_CLIENT_ORIGIN = '' }
    try { $env:RELATE_TAP_CLIENT_GIT_DIR = (git rev-parse --path-format=absolute --git-common-dir 2>$null | Out-String).Trim() } catch { $env:RELATE_TAP_CLIENT_GIT_DIR = '' }
}
$dockerBin = if ($env:RELATE_DOCKER_COMMAND) { $env:RELATE_DOCKER_COMMAND } else { 'docker' }
$forwardEnv = @()
foreach ($key in @('NEO4J_URI','NEO4J_USERNAME','NEO4J_PASSWORD','NEO4J_DATABASE','NEO4J_READ_ONLY','NEO4J_TELEMETRY','NEO4J_LOG_LEVEL','NEO4J_LOG_FORMAT','NEO4J_SCHEMA_SAMPLE_SIZE')) {
    if (Test-Path "Env:$key") { $forwardEnv += @('-e', $key) }
}
& $dockerBin compose --project-directory $packageDir -f "$packageDir/compose.yaml" exec -T `
    -e RELATE_TAP_CLIENT_CWD -e RELATE_TAP_CLIENT_HOST -e RELATE_TAP_CLIENT_USERNAME `
    -e RELATE_TAP_CLIENT_ORIGIN -e RELATE_TAP_CLIENT_GIT_DIR `
    @forwardEnv console python3 -m relate_tap.docker_mcp @args
exit $LASTEXITCODE
