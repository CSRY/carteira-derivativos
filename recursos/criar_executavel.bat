@echo off
rem Gera CarteiraDerivativos.exe (na pasta do projeto) e os atalhos na Area de Trabalho e no menu Iniciar.
chcp 65001 >nul
cd /d "%~dp0.."
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ ^
  /win32icon:recursos\diamante.ico /reference:System.Windows.Forms.dll ^
  /out:CarteiraDerivativos.exe recursos\iniciador.cs
if errorlevel 1 (echo Falhou a compilacao. & pause & exit /b 1)
set "PASTA=%CD%"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$w=New-Object -ComObject WScript.Shell; foreach($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))){ $s=$w.CreateShortcut((Join-Path $d 'Carteira & Derivativos.lnk')); $s.TargetPath=(Join-Path $env:PASTA 'CarteiraDerivativos.exe'); $s.WorkingDirectory=$env:PASTA; $s.IconLocation=(Join-Path $env:PASTA 'recursos\diamante.ico'); $s.Description='Carteira & Derivativos'; $s.Save() }"
echo Pronto: atalhos "Carteira & Derivativos" na Area de Trabalho e no menu Iniciar.
