<#
.SYNOPSIS
Load a stored CommandCode Provider API key into the current PowerShell session.

.DESCRIPTION
Reads the owner-only key file created by set_commandcode_key.ps1 and sets
COMMANDCODE_API_KEY for this process. It prints only the key length, never the
key itself. Use -Unset to remove the variable from the current session.

.EXAMPLE
. .\scripts\load_commandcode_key.ps1

.EXAMPLE
.\scripts\load_commandcode_key.ps1 -Unset
#>
[CmdletBinding()]
param(
    [string]$Path = (Join-Path ([Environment]::GetFolderPath("UserProfile")) ".commandcode\provider_api_key"),
    [switch]$Unset
)

$ErrorActionPreference = "Stop"

if ($Unset) {
    Remove-Item Env:COMMANDCODE_API_KEY -ErrorAction SilentlyContinue
    Write-Host "CommandCode API key removed from the current session."
    return
}

if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    throw "Key file not found: $Path. Run scripts/set_commandcode_key.ps1 first."
}

$key = (Get-Content -LiteralPath $Path -Raw -ErrorAction Stop)
try {
    $key = $key.Trim().TrimStart([char]0xFEFF)
    if ([string]::IsNullOrWhiteSpace($key)) {
        throw "The key file is empty: $Path"
    }
    $env:COMMANDCODE_API_KEY = $key
    Write-Host "Loaded CommandCode API key: present (len=$($key.Length))"
}
finally {
    $key = $null
    [GC]::Collect()
}
