@echo off
setlocal
set "LANGOJOE_SHORTCUT_FOLDER=%~dp0"
powershell.exe -NoProfile -Command "$ErrorActionPreference = 'Stop'; $folder = $env:LANGOJOE_SHORTCUT_FOLDER; $launcher = Join-Path $folder 'LangoJoe.pyw'; $python = Get-Command -Name pythonw.exe,pyw.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1; if (-not $python) { throw 'Install Python 3.9 or newer before creating the shortcut.' }; if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw 'Extract the ZIP before creating the shortcut.' }; $icon = Join-Path $folder 'LangoJoe.ico'; if (-not (Test-Path -LiteralPath $icon -PathType Leaf)) { throw 'The LangoJoe icon is missing. Extract the updated ZIP again.' }; $desktop = [Environment]::GetFolderPath('DesktopDirectory'); $shell = New-Object -ComObject WScript.Shell; $shortcut = $shell.CreateShortcut((Join-Path $desktop 'LangoJoe.lnk')); $shortcut.TargetPath = $python.Source; $shortcut.Arguments = '{0}{1}{0}' -f [char]34, $launcher; $shortcut.WorkingDirectory = $folder; $shortcut.IconLocation = '{0},0' -f $icon; $shortcut.Description = 'Open the LangoJoe reader'; $shortcut.Save()"
if errorlevel 1 (
    pause
    exit /b 1
)
