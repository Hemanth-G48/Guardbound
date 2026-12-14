<#
.SYNOPSIS
Securely store a CommandCode Provider API key for the current Windows user.

.DESCRIPTION
Prompts for the key without echoing it, writes it to an owner-only file
(outside the repository by default), and loads it into the current process
environment. The key is never printed, logged, or written to shell history.

Use -PersistUserEnvironment to also store the key in the per-user environment
so new terminals/sessions inherit it. That writes the key to the user registry
environment; use it only if you accept that trade-off.

.PARAMETER Destination
Key file path. Default: %USERPROFILE%\.commandcode\provider_api_key

.PARAMETER KeyFile
Read the key from a file instead of prompting. Intended for controlled
automation; delete the source file after import.

.PARAMETER PersistUserEnvironment
Also set COMMANDCODE_API_KEY in the per-user environment (registry).

.PARAMETER Force
Replace an existing destination file.

.EXAMPLE
.\scripts\set_commandcode_key.ps1

.EXAMPLE
.\scripts\set_commandcode_key.ps1 -PersistUserEnvironment

.EXAMPLE
.\scripts\set_commandcode_key.ps1 -KeyFile C:\secure\key.txt -Force
#>
[CmdletBinding()]
param(
    [string]$Destination = (Join-Path ([Environment]::GetFolderPath("UserProfile")) ".commandcode\provider_api_key"),
    [string]$KeyFile,
    [switch]$PersistUserEnvironment,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "This script is for Windows. Use scripts/set_commandcode_key.sh on POSIX."
}

function ConvertFrom-SecureStringPlain {
    param([Security.SecureString]$Secure)
    $bstr = [IntPtr]::Zero
    try {
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    finally {
        if ($bstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
    }
}

if (-not $Destination) {
    throw "Could not resolve a destination path. Pass -Destination explicitly."
}

if (-not $Force -and (Test-Path -LiteralPath $Destination -PathType Leaf)) {
    throw "Key file already exists: $Destination. Re-run with -Force to replace it."
}

$key = $null
$temp = $null
$secure = $null

try {
    if ($KeyFile) {
        if (-not (Test-Path -LiteralPath $KeyFile -PathType Leaf)) {
            throw "Key file not found: $KeyFile"
        }
        $key = (Get-Content -LiteralPath $KeyFile -Raw -ErrorAction Stop)
    }
    else {
        $secure = Read-Host -Prompt "CommandCode API key" -AsSecureString
        $key = ConvertFrom-SecureStringPlain $secure
    }

    $key = $key.Trim().TrimStart([char]0xFEFF)
    if ([string]::IsNullOrWhiteSpace($key)) {
        throw "The key is empty."
    }
    if ($key.Length -lt 8) {
        throw "The key is too short to be a valid credential."
    }

    $directory = Split-Path -Parent $Destination
    if (-not $directory) {
        $directory = "."
    }
    if (-not (Test-Path -LiteralPath $directory -PathType Container)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }

    $temp = Join-Path $directory (".provider_api_key.$PID.tmp")
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($temp, $key, $utf8NoBom)

    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $grant = "${identity}:(R,W)"
    & icacls $temp /inheritance:r /grant:r $grant | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to apply an owner-only ACL to the key file."
    }

    Move-Item -LiteralPath $temp -Destination $Destination -Force
    $temp = $null

    $env:COMMANDCODE_API_KEY = $key
    if ($PersistUserEnvironment) {
        [Environment]::SetEnvironmentVariable(
            "COMMANDCODE_API_KEY", $key, "User")
    }

    Write-Host "Stored CommandCode API key: present (len=$($key.Length))"
    Write-Host "Location: $Destination"
    Write-Host "ACL: owner-only"
    if ($PersistUserEnvironment) {
        Write-Host "Persisted to the user environment (new processes inherit it)."
        Write-Host "If an existing terminal does not see it, open a new terminal."
    }
    else {
        Write-Host "Loaded into the current PowerShell session."
        Write-Host "For another session, run:"
        Write-Host "  . `"$PSScriptRoot\load_commandcode_key.ps1`""
    }
}
finally {
    if ($temp -and (Test-Path -LiteralPath $temp)) {
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
    }
    if ($secure) {
        $secure = $null
    }
    $key = $null
    [GC]::Collect()
}
