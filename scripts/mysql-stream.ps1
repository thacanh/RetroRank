function Invoke-MySqlStream {
    param([string]$ProjectName, [string]$Command, [string]$File, [switch]$Restore)
    $startup = [Diagnostics.ProcessStartInfo]::new((Get-Command docker.exe).Source)
    $startup.UseShellExecute = $false
    $startup.RedirectStandardInput = $Restore.IsPresent
    $startup.RedirectStandardOutput = -not $Restore
    foreach ($item in @('compose', '-p', $ProjectName, 'exec', '-T', 'mysql', 'sh', '-ec', $Command)) {
        $startup.ArgumentList.Add($item)
    }
    $process = [Diagnostics.Process]::Start($startup)
    try {
        if ($Restore) {
            $stream = [IO.File]::OpenRead($File)
            try { $stream.CopyTo($process.StandardInput.BaseStream) }
            finally { $stream.Dispose(); $process.StandardInput.Close() }
        } else {
            $stream = [IO.File]::Open($File, [IO.FileMode]::CreateNew)
            try { $process.StandardOutput.BaseStream.CopyTo($stream) }
            finally { $stream.Dispose() }
        }
        $process.WaitForExit()
        if ($process.ExitCode) { throw "MySQL command failed ($($process.ExitCode))." }
    } finally {
        if (-not $process.HasExited) { $process.Kill() }
        $process.Dispose()
    }
}
