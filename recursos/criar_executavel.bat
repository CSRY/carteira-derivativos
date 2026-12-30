@echo off
rem Gera CarteiraDerivativos.exe (na pasta do projeto) e os atalhos "Nexus" na Area de Trabalho e no menu Iniciar.
chcp 65001 >nul
cd /d "%~dp0.."
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ ^
  /win32icon:recursos\diamante.ico /reference:System.Windows.Forms.dll ^
  /out:CarteiraDerivativos.exe recursos\iniciador.cs
if errorlevel 1 (echo Falhou a compilacao. & pause & exit /b 1)
set "PASTA=%CD%"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$w=New-Object -ComObject WScript.Shell; foreach($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))){ Remove-Item -LiteralPath (Join-Path $d 'Carteira & Derivativos.lnk') -ErrorAction SilentlyContinue; $s=$w.CreateShortcut((Join-Path $d 'Nexus.lnk')); $s.TargetPath=(Join-Path $env:PASTA 'CarteiraDerivativos.exe'); $s.WorkingDirectory=$env:PASTA; $s.IconLocation=(Join-Path $env:PASTA 'recursos\diamante.ico'); $s.Description='Nexus'; $s.Save() }"
echo Pronto: atalhos "Nexus" na Area de Trabalho e no menu Iniciar.
