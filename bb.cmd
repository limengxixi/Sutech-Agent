@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "BB_BASE=%~dp0"
set "BB_ROOT=%BB_BASE%.bb-env"
set "BB_PY=%BB_ROOT%\py\python.exe"
set "BB_WINPS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "NODE_OPTIONS="
set "NODE_PATH="
if /i "%~1"=="help" goto :brief
if /i "%~1"=="--help" goto :brief
if /i "%~1"=="_setup_task" goto :task
if /i "%~1"=="prepare" goto :prepare
if /i "%~1"=="prepare-web" goto :prepare
if /i "%~1"=="wait" goto :prepare
if /i "%~1"=="repair" goto :init
if not exist "%BB_PY%" goto :init
if not exist "%BB_ROOT%\py\python313._pth" goto :init
if not exist "%BB_ROOT%\py\python313.zip" goto :init
if not exist "%BB_ROOT%\py\python313.dll" goto :init
goto :run
:init
if not exist "%BB_WINPS%" (
  echo Windows PowerShell 5.1 is required for first setup. 1>&2
  exit /b 1
)
"%BB_WINPS%" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; if (![Environment]::Is64BitOperatingSystem -or ($env:PROCESSOR_ARCHITECTURE -notin @('AMD64','x86') -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64')) {throw 'Use Windows x64.'}; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Add-Type -AssemblyName System.IO.Compression.FileSystem; $envroot=Join-Path $env:BB_BASE '.bb-env'; $cache=Join-Path $envroot 'cache'; [IO.Directory]::CreateDirectory($cache) | Out-Null; $fname='python-3.13.17-embed-amd64.zip'; $goal='9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38'; $src=Join-Path $cache $fname; $kit=Join-Path (Join-Path $env:BB_BASE 'kit') $fname; function MatchingRuntime([string]$q){ if(![IO.File]::Exists($q)){return $false}; $algo=[Security.Cryptography.SHA256]::Create(); $stream=[IO.File]::OpenRead($q); try {return ([BitConverter]::ToString($algo.ComputeHash($stream)).Replace('-','') -eq $goal)} finally {$stream.Dispose();$algo.Dispose()}; }; if(!(MatchingRuntime $src)){ if (MatchingRuntime $kit){[IO.File]::Copy($kit,$src,$true)} else { if($env:BB_OFFLINE -eq '1'){throw 'offline_missing_python'}; [Console]::Error.WriteLine('[1/2] Preparing a private Python runtime from python.org (11 MB)...'); $tmp=$src+'.'+[guid]::NewGuid().ToString('N'); try{ $web=New-Object System.Net.WebClient; foreach($attempt in 1..3){ try{$web.DownloadFile('https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip',$tmp); if(!(MatchingRuntime $tmp)){throw 'download checksum mismatch'}; break} catch{ if($attempt -eq 3){throw}; Start-Sleep -Seconds $attempt } }; [IO.File]::Copy($tmp,$src,$true); }finally{if($web){$web.Dispose()};[IO.File]::Delete($tmp)}; }; }; if(!(MatchingRuntime $src)){throw 'private runtime checksum mismatch'}; $new=Join-Path $envroot ('init-'+[guid]::NewGuid().ToString('N')); [IO.Compression.ZipFile]::ExtractToDirectory($src,$new); [IO.File]::WriteAllLines((Join-Path $new 'python313._pth'),@('python313.zip','.','..\packages\site','..\..\tools','..\..\blackboard-grading\scripts'),[Text.Encoding]::ASCII); $target=Join-Path $envroot 'py'; if([IO.Directory]::Exists($target)){[IO.Directory]::Move($target,($new+'.old'))}; [IO.Directory]::Move($new,$target);"
if errorlevel 1 (
  echo Runtime preparation failed. Retry with network access or use a verified kit. 1>&2
  exit /b 1
)
:run
"%BB_PY%" -B -X utf8 "%BB_BASE%tools\start.py" %*
exit /b %errorlevel%
:task
set "BB_JOB=ready"
if /i "%BB_INIT_MODE%"=="prepare-web" set "BB_JOB=ready-web"
call bb.cmd %BB_JOB% > ".bb-env\setup.log" 2>&1
if errorlevel 1 (
  > ".bb-env\setup.result" echo failed
  exit /b 1
)
> ".bb-env\setup.result" echo ready
exit /b 0
:prepare
set "BB_INIT_MODE=%~1"
"%BB_WINPS%" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $root=$env:BB_ROOT; [IO.Directory]::CreateDirectory($root) | Out-Null; $idfile=Join-Path $root 'setup.pid'; $endfile=Join-Path $root 'setup.result'; function IsBusy{ if(![IO.File]::Exists($idfile)){return $false}; try{$item=[Diagnostics.Process]::GetProcessById([int][IO.File]::ReadAllText($idfile)); return ($item.ProcessName -eq 'cmd' -and !$item.HasExited)} catch{return $false} }; if($env:BB_INIT_MODE -in @('prepare','prepare-web') -and !(IsBusy)){ $webOk=$env:BB_INIT_MODE -ne 'prepare-web' -or [IO.File]::Exists((Join-Path $root 'packages\browser.ready')); if($webOk -and [IO.File]::Exists((Join-Path $root 'packages\ready.json')) -and [IO.File]::Exists($env:BB_PY)){Write-Output 'ready';exit 0}; [IO.File]::Delete($endfile); $job=Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\cmd.exe') -ArgumentList '/d /c call bb.cmd _setup_task' -WorkingDirectory $env:BB_BASE -WindowStyle Hidden -PassThru; [IO.File]::WriteAllText($idfile,[string]$job.Id); Write-Output 'preparing';exit 0; }; $until=[DateTime]::UtcNow.AddSeconds(18); while((IsBusy) -and [DateTime]::UtcNow -lt $until){Start-Sleep -Milliseconds 350}; if([IO.File]::Exists($endfile)){ $result=[IO.File]::ReadAllText($endfile).Trim(); if($result -eq 'ready'){Write-Output 'ready';exit 0}; Write-Output 'failed - read .bb-env/setup.log';exit 2; }; if(IsBusy){ $bytes=0;$cache=Join-Path $root 'cache'; if([IO.Directory]::Exists($cache)){foreach($file in [IO.Directory]::GetFiles($cache)){$bytes+=([IO.FileInfo]$file).Length}}; Write-Output ('preparing - '+[math]::Round($bytes/1000000,1)+' MB');exit 0; }; if([IO.File]::Exists((Join-Path $root 'packages\ready.json')) -and [IO.File]::Exists($env:BB_PY)){Write-Output 'ready';exit 0}; Write-Output 'stopped - use prepare to resume';exit 2;"
exit /b %errorlevel%
:brief
echo Blackboard 0.7 / Windows x64. Open the folder in your agent and use START.md.
echo bb.cmd ready ^| practice ^| open "Course name" ^| inventory ^| status ^| close
exit /b 0
