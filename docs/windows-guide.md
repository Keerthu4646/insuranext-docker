# Running on Windows (PowerShell)

All commands run in **PowerShell** from the project folder. The scripts are in `scripts\windows\`.

## 0. One-time: allow local scripts in this PowerShell window
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```
(This applies only to the current window. Run it again in each new window.)

## Option A: Docker Desktop (recommended)
1. Install **Docker Desktop** with the WSL 2 backend, then start it.
2. ```powershell
   cd C:\path\to\insurance-platform
   .\scripts\windows\docker-up.ps1
   ```
3. Open http://localhost:3000. Admin login: `admin@insuranext.example` / `ChangeMe-Admin1` (from `.env`).
4. Optional full-journey test: `.\scripts\windows\setup.ps1`, then `.\scripts\windows\smoke.ps1`.
5. Stop with `.\scripts\windows\docker-down.ps1`, or `.\scripts\windows\docker-down.ps1 -Reset` to delete all data.

## Option B: Without Docker
1. Install **Python 3.12+** (tick "Add python.exe to PATH"), **Node.js 22 LTS**, **PostgreSQL 16** (remember the
   `postgres` password) and **Memurai Developer** (a Redis-compatible server for Windows, port 6379).
2. ```powershell
   .\scripts\windows\setup.ps1
   .\scripts\windows\create-databases.ps1
   .\scripts\windows\run-local.ps1
   ```
3. In a second PowerShell window: `cd frontend ; npm.cmd run dev`, then open http://localhost:5173.
4. Stop with `.\scripts\windows\stop-local.ps1`.

## Tests
```powershell
.\scripts\windows\verify.ps1
```
