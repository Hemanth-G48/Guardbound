# CommandCode API key setup

The CommandCode Provider API key is a billing credential. Treat it like a
password:

- never commit it, paste it into chat, or put it in a tracked file;
- never pass it on a command line (shell history);
- the scripts below store it outside the repository in an owner-only file and
  print only its length.

The application reads `COMMANDCODE_API_KEY` from the process environment.
`COMMAND_CODE_API_KEY` is accepted as a fallback.

---

## Windows (PowerShell)

### 1. Store the key

From the repository root:

```powershell
.\scripts\set_commandcode_key.ps1
```

You will be prompted without echo. The key is written to:

```
%USERPROFILE%\.commandcode\provider_api_key
```

with an owner-only ACL (`icacls /inheritance:r /grant:r <you>:(R,W)`), and
loaded into the current PowerShell process.

If PowerShell blocks the script:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\set_commandcode_key.ps1
```

### 2. Load it in the session that will run Guardbound

```powershell
. .\scripts\load_commandcode_key.ps1
```

Then run the live smoke test:

```powershell
$env:PYTHONPATH = "src"
$env:KMP_DUPLICATE_LIB_OK = "TRUE"
python scripts/commandcode_smoke_test.py
```

For a **new Command Code session**, start that session from the same terminal
after loading the key, or load it immediately after opening the session.

### 3. Optional: persist for all new processes

```powershell
.\scripts\set_commandcode_key.ps1 -PersistUserEnvironment
```

This also writes `COMMANDCODE_API_KEY` to the per-user environment (Windows
registry). New terminals inherit it; an already-open terminal may not until it
is restarted. The key is still stored in the owner-only file.

### Remove from the current session

```powershell
.\scripts\load_commandcode_key.ps1 -Unset
```

To remove a persisted user environment variable:

```powershell
[Environment]::SetEnvironmentVariable("COMMANDCODE_API_KEY", $null, "User")
```

Delete the key file when rotating:

```powershell
Remove-Item "$env:USERPROFILE\.commandcode\provider_api_key" -Force
```

### Non-interactive import

For controlled automation only:

```powershell
.\scripts\set_commandcode_key.ps1 -KeyFile C:\secure\key.txt -Force
```

The source file is not protected by this script; delete it after import.

---

## POSIX (bash)

### 1. Store the key

```bash
bash scripts/set_commandcode_key.sh
```

The key is written to `~/.commandcode/provider_api_key` with mode `600`.
Override the location with:

```bash
bash scripts/set_commandcode_key.sh --destination ~/.config/commandcode/key
```

### 2. Load it in the calling shell

The load script must be **sourced**:

```bash
. scripts/load_commandcode_key.sh
```

Then run:

```bash
PYTHONPATH=src python scripts/commandcode_smoke_test.py
```

### Remove/unset

```bash
. scripts/load_commandcode_key.sh --unset
```

### Non-interactive import

```bash
bash scripts/set_commandcode_key.sh --from-file /secure/key.txt --force
```

Then delete `/secure/key.txt`.

---

## Verify without revealing the key

```bash
python -c "import os; k=os.environ.get('COMMANDCODE_API_KEY'); print('present' if k else 'absent', len(k) if k else 0)"
```

Expected output is `present <length>`, never the key itself.

The smoke test reports:

```
credential : present (len=N)
```

If it says `absent`, the key was not loaded in that process. Remember that a
child session only inherits the environment of its parent.

---

## `.env` alternative

A local `.env` file is supported (it is git-ignored). The smoke harness and the
cloud evaluation scripts load it. Copy `.env.example` to `.env` and set:

```bash
COMMANDCODE_API_KEY=...
```

This is plaintext in the project directory, so the owner-only key file above is
preferred. Do not commit `.env`; the repository ignores it.

---

## Security notes

| Storage | Visibility | Recommendation |
|---|---|---|
| Owner-only key file | Current OS user (and administrators) | Recommended |
| Per-user environment (registry) | Current OS user and child processes | Convenient, explicit opt-in |
| `.env` in the repository | Anyone who can read the project directory | Only if the directory is protected |
| Command line / chat | Shell history, transcripts, logs | **Never** |

- The key is never printed by these scripts.
- Error messages and usage records pass through the existing credential
  redaction in `guardbound.llm.cloud_errors`.
- The scripts do not write to `.env.example`, tracked YAML, or Git.
- The default key path is outside the repository, so it cannot be committed by
  accident.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Key file not found` | Run `set_commandcode_key.ps1` / `set_commandcode_key.sh` first |
| Script blocked by execution policy | Use `powershell -ExecutionPolicy Bypass -File ...` |
| Key not visible in a new session | Load it in that session, or use `-PersistUserEnvironment` and open a new terminal |
| `credential : absent` | The command was run in a process that did not inherit the variable |
| `403 upgrade_required` | The CommandCode account/plan does not cover Provider API usage; add credits or upgrade |
| `401 authentication_error` | The key is invalid, revoked, or not a Provider API key |
