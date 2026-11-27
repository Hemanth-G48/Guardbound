<#
.SYNOPSIS
    Phase 125 - read-only verification of the dedicated non-admin test account.

.DESCRIPTION
    Emits the account-verification fragment consumed by
    ``cross_identity_evidence.py assemble --foreign-account``.

    Read-only on purpose: this script never creates, modifies, enables, disables
    or deletes an account, and never accepts, prompts for, displays or stores a
    password. Account creation is a separate, explicitly operator-authorised act
    documented in docs/audit/PHASE_125_OPERATOR_HANDOFF.md.

    Uses the supported LocalAccounts module (Get-LocalUser / Get-LocalGroupMember)
    rather than the deprecated ``wmic useraccount`` or localized ``net user`` text
    parsing, so the output does not depend on display language.

.PARAMETER Name
    The dedicated local account name, e.g. ``guardbound-foreign``.

.PARAMETER Out
    Path for the JSON fragment.

.EXAMPLE
    # Elevated PowerShell, after the operator created the account.
    .\scripts\verify_foreign_account.ps1 -Name guardbound-foreign -Out C:\Users\Public\p125\account.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $false)][string]$Out
)

$ErrorActionPreference = 'Stop'

function Fail([string]$Message) {
    [Console]::Error.WriteLine("verify_foreign_account: $Message")
    exit 2
}

# Get-LocalUser is the supported API. A missing account is a stop condition, not
# something to work around.
$user = Get-LocalUser -Name $Name -ErrorAction SilentlyContinue
if ($null -eq $user) {
    Fail "account '$Name' does not exist. Create it first (see the handoff doc)."
}

$sid = $user.SID.Value
if ([string]::IsNullOrWhiteSpace($sid)) {
    Fail "could not read the SID for '$Name'."
}

# Group membership. Enumerating local groups and matching the member SID is
# portable across PowerShell 5.1 and 7 and avoids ``-Member`` binding issues.
# Entries whose SID cannot be resolved are skipped: an orphan principal cannot be
# a membership of the account under test.
$groups = @()
$adminSid = 'S-1-5-32-544'
$isAdmin = $false
try {
    foreach ($group in (Get-LocalGroup -ErrorAction SilentlyContinue)) {
        if ($null -eq $group) { continue }
        $members = Get-LocalGroupMember -Group $group -ErrorAction SilentlyContinue
        foreach ($m in $members) {
            if ($null -eq $m -or $null -eq $m.SID) { continue }
            if ($m.SID.Value -eq $sid) {
                $groups += [string]$group.Name
                if ($group.SID.Value -eq $adminSid) { $isAdmin = $true }
            }
        }
    }
}
catch {
    Fail "group enumeration failed: $($_.Exception.Message)"
}
$groups = @($groups | Sort-Object -Unique)
$isAdmin = [bool]$isAdmin
if ($isAdmin) {
    Write-Warning "ACCOUNT '$Name' IS A MEMBER OF ADMINISTRATORS. It cannot serve as the non-admin principal for Conditions B and C."
}

if ($user.Enabled -eq $false) {
    Write-Warning "ACCOUNT '$Name' IS DISABLED. It cannot be logged on to, so Conditions B and C cannot run."
}

$payload = [ordered]@{
    name     = "$($env:COMPUTERNAME)\$Name"
    sid      = $sid
    is_admin = [bool]$isAdmin
    groups   = $groups
    source   = 'Get-LocalUser + Get-LocalGroupMember (LocalAccounts module)'
    # Recorded for review; the assembler only consumes the fields above.
    enabled  = [bool]$user.Enabled
    verified_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
}

$json = $payload | ConvertTo-Json -Depth 4
Write-Output $json
if (-not [string]::IsNullOrWhiteSpace($Out)) {
    $parent = Split-Path -Parent $Out
    if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $json | Out-File -FilePath $Out -Encoding utf8
    Write-Output "written: $Out"
}

if ($isAdmin -or -not $user.Enabled) {
    exit 3
}
exit 0
