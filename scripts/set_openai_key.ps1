<#
.SYNOPSIS
    Prompts for the OpenAI API key and stores it as an environment variable.

.DESCRIPTION
    Reads the key without echoing it to the console, validates its shape, and
    stores it as a user-scope environment variable so it survives new shells.

    The key is never written to a file, never printed, and never passed on a
    command line. Only its length and a masked preview are shown.

    IMPORTANT - this script cannot modify the environment of the shell that
    launched it, because it runs as a child process. Two ways to get the key
    into the shell you are working in:

        1. Dot-source it, so it runs inside the current shell:
               . .\scripts\set_openai_key.ps1

        2. Run it normally, then open a new shell. New processes inherit the
           user-scope variable automatically.

    Run once; after that every new shell already has it.

.PARAMETER Name
    Variable name to set. Default OPENAI_API_KEY, matching `cloud.api_key_env`
    in configs/paper_reproduction_r1_gpt4o.yaml.

.PARAMETER Scope
    User (default) persists for all future processes of this account.
    Process sets it for this script's process only and persists nothing, which
    is only useful when dot-sourced for a throwaway session.

.PARAMETER Clear
    Remove the variable instead of setting it.

.PARAMETER Verify
    Run scripts/preflight_r1.py afterwards and print its verdict, confirming the
    key is visible to the R1 tooling. Read-only; spends nothing.

.EXAMPLE
    . .\scripts\set_openai_key.ps1
    Prompts for the key, stores it, and makes it available in this shell.

.EXAMPLE
    .\scripts\set_openai_key.ps1 -Verify
    Stores the key and then runs the R1 preflight to confirm it is picked up.

.EXAMPLE
    .\scripts\set_openai_key.ps1 -Clear
    Removes the stored key.

.NOTES
    Where the value lives: user-scope environment variables are stored in the
    registry under HKCU\Environment. They are readable by your account and by
    local administrators, and they are NOT encrypted. That is the normal
    tradeoff for a shell-visible credential. If you need encryption at rest, use
    a real secret store (Windows Credential Manager, DPAPI, or a vault) and
    inject the value at run time instead.
#>
[CmdletBinding()]
param(
    [string]$Name = "OPENAI_API_KEY",

    [ValidateSet("User", "Process")]
    [string]$Scope = "User",

    [switch]$Clear,

    [switch]$Verify
)

$ErrorActionPreference = "Stop"

function Write-Step {
    param([string]$Message)
    Write-Host "  $Message"
}

function Get-MaskedPreview {
    param([string]$Value)
    if ([string]::IsNullOrEmpty($Value)) { return "(empty)" }
    if ($Value.Length -le 12) { return ("*" * $Value.Length) }
    $head = $Value.Substring(0, 7)
    $tail = $Value.Substring($Value.Length - 4)
    return "$head...$tail"
}

function Read-KeySecurely {
    <#
        Prefers a non-echoing prompt. PowerShell 5.1 has no -MaskInput, so a
        SecureString prompt is the only way to keep the key off the screen.
        Falls back to reading a redirected stream so the script stays usable
        from automation without ever putting the key in shell history.
    #>
    $redirected = $false
    try { $redirected = [Console]::IsInputRedirected } catch { $redirected = $false }

    if ($redirected) {
        $line = [Console]::In.ReadLine()
        if ([string]::IsNullOrWhiteSpace($line)) {
            throw ("No key was provided on standard input. Run the script " +
                   "interactively, or pipe the key in.")
        }
        return $line.Trim()
    }

    $secure = Read-Host -Prompt "  Paste the $Name value (input is hidden)" -AsSecureString
    if ($null -eq $secure -or $secure.Length -eq 0) {
        throw "No key entered."
    }

    $bstr = [IntPtr]::Zero
    try {
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim()
    }
    finally {
        if ($bstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
        $secure.Dispose()
    }
}

function Test-KeyShape {
    <#
        Shape only. This cannot tell a valid key from an invalid one - that
        requires a paid request. It catches the mistakes that actually happen:
        a truncated paste, a trailing newline, or the wrong string entirely.
    #>
    param([string]$Key)

    $problems = @()

    if ($Key -match '\s') {
        $problems += "contains whitespace or a newline (paste was probably split)"
    }
    if (-not $Key.StartsWith("sk-")) {
        $problems += "does not start with 'sk-' as OpenAI keys do"
    }
    if ($Key.Length -lt 20) {
        $problems += "is only $($Key.Length) characters, which looks truncated"
    }
    if ($Key.Length -gt 512) {
        $problems += "is $($Key.Length) characters, which is longer than any OpenAI key"
    }
    if ($Key -match '[\u2018\u2019\u201c\u201d]') {
        $problems += "contains smart quotes, usually introduced by a rich-text editor"
    }

    return $problems
}

# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

Write-Host ""
Write-Host "OpenAI API key setup" -ForegroundColor Cyan
Write-Host ("-" * 62)
Write-Step "variable : $Name"
Write-Step "scope    : $Scope"
Write-Host ""

if ($Clear) {
    $existing = [Environment]::GetEnvironmentVariable($Name, $Scope)
    if (-not $existing) {
        Write-Step "No value was set in scope '$Scope'; nothing to clear."
        Write-Host ""
        exit 0
    }

    [Environment]::SetEnvironmentVariable($Name, $null, $Scope)
    if ($Scope -eq "Process") {
        Remove-Item -Path "Env:\$Name" -ErrorAction SilentlyContinue
    }

    $remaining = [Environment]::GetEnvironmentVariable($Name, $Scope)
    if ($remaining) {
        Write-Host "  FAILED: the value is still present after clearing." -ForegroundColor Red
        exit 1
    }

    Write-Host ("  Cleared $Name from scope '$Scope'.") -ForegroundColor Green
    Write-Host ""
    exit 0
}

# --- read ------------------------------------------------------------------ #

$key = $null
try {
    $key = Read-KeySecurely
}
catch {
    Write-Host "  ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ""
    exit 1
}

# --- validate -------------------------------------------------------------- #

$problems = @(Test-KeyShape -Key $key)
if ($problems.Count -gt 0) {
    Write-Host ""
    Write-Host "  Refusing to store this value - it does not look like an API key:" -ForegroundColor Red
    foreach ($problem in $problems) {
        Write-Host "    - $problem" -ForegroundColor Red
    }
    Write-Host ""
    Write-Step ("Received $($key.Length) characters: " + (Get-MaskedPreview -Value $key))
    Write-Host "  Nothing was saved." -ForegroundColor Yellow
    Write-Host ""
    exit 1
}

# --- store ----------------------------------------------------------------- #

try {
    [Environment]::SetEnvironmentVariable($Name, $key, $Scope)
}
catch {
    Write-Host "  ERROR: could not write the variable: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ""
    exit 1
}

# Also set it in this process. When dot-sourced this updates the caller's
# session immediately; when run as a child process it only affects the script,
# which is harmless.
Set-Item -Path "Env:\$Name" -Value $key -ErrorAction SilentlyContinue

# --- verify the write actually landed -------------------------------------- #

$stored = [Environment]::GetEnvironmentVariable($Name, $Scope)
if ([string]::IsNullOrEmpty($stored)) {
    Write-Host "  FAILED: the value did not persist in scope '$Scope'." -ForegroundColor Red
    Write-Host ""
    exit 1
}
if ($stored -ne $key) {
    Write-Host "  FAILED: the stored value differs from the value entered." -ForegroundColor Red
    Write-Host ("    This usually means the key exceeded a length limit. " +
                "Stored length: $($stored.Length), entered: $($key.Length)") -ForegroundColor Red
    Write-Host ""
    exit 1
}

Write-Host ("  Saved $Name to scope '$Scope'.") -ForegroundColor Green
Write-Step ("length  : $($stored.Length)")
Write-Step ("preview : " + (Get-MaskedPreview -Value $stored))
Write-Host ""

# --- tell the truth about visibility in the current shell ------------------ #

$invokedInCurrentShell = $MyInvocation.InvocationName -eq "."
if (-not $invokedInCurrentShell) {
    Write-Host "  This shell will NOT see the new value." -ForegroundColor Yellow
    Write-Step "The script ran as a child process, so it cannot change its parent."
    Write-Host ""
    Write-Host "  Open a new PowerShell window, or load it into this one with:" -ForegroundColor Yellow
    Write-Host "      `$env:$Name = [Environment]::GetEnvironmentVariable('$Name','User')"
    Write-Host ""
    Write-Host "  Or dot-source the script next time so it applies immediately:" -ForegroundColor Yellow
    Write-Host "      . .\scripts\set_openai_key.ps1"
    Write-Host ""
}

# --- optional read-only confirmation --------------------------------------- #

if ($Verify) {
    $repoRoot = Split-Path -Parent $PSScriptRoot
    $preflight = Join-Path $repoRoot "scripts\preflight_r1.py"

    if (-not (Test-Path -LiteralPath $preflight)) {
        Write-Host "  Skipping verify: $preflight not found." -ForegroundColor Yellow
        Write-Host ""
        exit 0
    }

    Write-Host ("-" * 62)
    Write-Host "Running the R1 preflight (read-only, spends nothing)" -ForegroundColor Cyan
    Write-Host ""

    # A child process inherits the user-scope variable, so the check is
    # meaningful even though this shell cannot see it yet.
    $env:PYTHONPATH = "$repoRoot;$repoRoot\src;$repoRoot\scripts"
    $env:KMP_DUPLICATE_LIB_OK = "TRUE"

    & python $preflight --config (Join-Path $repoRoot "configs\paper_reproduction_r1_gpt4o.yaml")
    $preflightExit = $LASTEXITCODE

    Write-Host ""
    if ($preflightExit -eq 0) {
        Write-Host "  Preflight reported GO." -ForegroundColor Green
    }
    else {
        Write-Host ("  Preflight still reports blockers (see above). " +
                    "The API key is only one of them.") -ForegroundColor Yellow
    }
    Write-Host ""
}

exit 0
