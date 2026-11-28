# Preview by default. Pass --apply to back up and update installed agent settings.
$ErrorActionPreference = 'Stop'
$packageDir = Split-Path -Parent $PSScriptRoot
$runOptions = @('--rm')
if (Test-Path "$packageDir/.env") { $runOptions += @('--env-file', "$packageDir/.env") }
& docker run @runOptions --entrypoint python3 `
    --mount "type=bind,source=$HOME,target=/host-home" `
    relate-tap:local -m relate_tap.agent_setup --home /host-home `
    --checkout $packageDir --platform windows @args
exit $LASTEXITCODE
