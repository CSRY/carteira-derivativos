@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Projeto Opcoes - instalacao no notebook
cd /d "%~dp0"

rem Rode UMA VEZ em cada computador novo. Nao altera o codigo nem o banco (carteira.db).

if not exist "main.py" goto :sem_projeto
if not exist "carteira.db" goto :sem_projeto

echo.
echo [1/5] Mantendo a pasta do projeto sempre baixada neste computador...
attrib +P -U "%~dp0*" /S /D >nul 2>&1

echo.
echo [2/5] Procurando o Python 3.14...
call :achar_python
if defined PY goto :python_ok
echo       Nao encontrado. Instalando pelo winget...
winget install --id Python.Python.3.14 -e --scope user --accept-source-agreements --accept-package-agreements
call :achar_python
if not defined PY goto :sem_python

:python_ok
echo       %PY%

echo.
echo [3/5] Instalando as bibliotecas...
"%PY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :erro

echo.
echo [4/5] Instalando o navegador usado nas buscas (Playwright)...
"%PY%" -m playwright install chromium
if errorlevel 1 goto :erro

echo.
echo [5/5] Testando e criando o atalho na Area de Trabalho...
"%PY%" -c "import fastapi, uvicorn, webview, yfinance, requests, bs4, pdfplumber, openpyxl, playwright.sync_api"
if errorlevel 1 goto :erro
call "%~dp0recursos\criar_executavel.bat"
if errorlevel 1 echo       Aviso: o atalho nao foi criado. Abra pelo CarteiraDerivativos.exe na pasta do projeto.
if not exist "frontend\dist\index.html" echo       Aviso: a interface nao esta compilada. Instale o Node.js (winget install OpenJS.NodeJS.LTS) e abra o app uma vez.

echo.
echo PRONTO. Antes de abrir o app, confira se ele esta FECHADO no outro
echo computador e se o OneDrive terminou de sincronizar.
echo.
pause
exit /b 0

:achar_python
set "PY="
for %%C in (
  "%LocalAppData%\Programs\Python\Python314\python.exe"
  "%LocalAppData%\Python\pythoncore-3.14-64\python.exe"
  "%ProgramFiles%\Python314\python.exe"
) do if not defined PY if exist "%%~C" set "PY=%%~C"
exit /b 0

:sem_projeto
echo.
echo ERRO: main.py ou carteira.db nao esta nesta pasta.
echo Espere o OneDrive terminar de sincronizar e rode de novo.
pause
exit /b 1

:sem_python
echo.
echo ERRO: nao consegui instalar o Python 3.14 automaticamente.
echo Instale pelo site python.org e rode este arquivo de novo.
pause
exit /b 1

:erro
echo.
echo ERRO: a etapa acima falhou. Veja a mensagem, confira a internet e rode de novo.
pause
exit /b 1
