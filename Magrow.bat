@echo off
REM ================================================================
REM  Magrow - atalho de duplo clique para Windows
REM  Este .bat precisa estar na MESMA pasta que Magrow.py
REM
REM  O que ele faz, na ordem:
REM    1. confere se o Magrow.py esta aqui
REM    2. procura o Python; se nao achar, oferece instalar pelo winget
REM    3. instala pynput e customtkinter na primeira vez
REM    4. abre o programa
REM ================================================================
setlocal
title Magrow
cd /d "%~dp0"

REM -- 1. o script existe?
if not exist "%~dp0Magrow.py" goto sem_script

REM -- 2. achar o Python
call :achar_python
if defined PYEXE goto tem_python

echo.
echo  O Python nao esta instalado neste computador.
echo  Ele e necessario para rodar o Magrow.
echo.

where winget >nul 2>&1
if errorlevel 1 goto sem_winget

echo  Posso instalar automaticamente pela loja do proprio Windows
echo  ^(winget^). Sao uns 2 minutos, sem precisar de administrador.
echo.
choice /c SN /n /m "  Instalar o Python agora? [S/N] "
if errorlevel 2 goto sem_python

echo.
echo  Instalando o Python... nao feche esta janela.
echo.
winget install --id Python.Python.3.12 -e --source winget --scope user ^
      --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto falha_winget

REM O PATH desta janela ainda e o antigo: le o novo direto do registro.
call :atualizar_path
call :achar_python
if defined PYEXE (
    echo.
    echo  Python instalado.
    echo.
    goto tem_python
)
echo.
echo  Python instalado, mas esta janela ainda usa o PATH antigo.
echo  Feche esta janela e abra o Magrow.bat de novo - vai funcionar.
echo.
pause
exit /b 0

:tem_python
REM -- 3. garantir as dependencias
"%PYEXE%" -c "import pynput, customtkinter" >nul 2>&1
if errorlevel 1 (
    echo Instalando as dependencias ^(so acontece na primeira vez^)...
    echo.
    "%PYEXE%" -m pip install pynput customtkinter
    if errorlevel 1 goto falha_pip
    echo.
)

REM -- 4. abrir
echo Abrindo o Magrow...
echo Pode minimizar esta janela preta, mas NAO feche: ela segura o programa.
echo.
"%PYEXE%" "%~dp0Magrow.py"
if errorlevel 1 goto erro_app
exit /b 0


REM ================================================================
REM  sub-rotinas
REM ================================================================

:achar_python
REM Tenta, nesta ordem: launcher py, python no PATH, instalacao do winget.
set "PYEXE="
py --version >nul 2>&1 && set "PYEXE=py" && exit /b 0
python --version >nul 2>&1 && set "PYEXE=python" && exit /b 0
if exist "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" (
    set "PYEXE=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"
    exit /b 0
)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%~fD\python.exe" set "PYEXE=%%~fD\python.exe"
)
exit /b 0

:atualizar_path
REM Le o PATH do registro para enxergar o que acabou de ser instalado.
set "UPATH="
set "MPATH="
for /f "skip=2 tokens=2,*" %%A in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "UPATH=%%B"
for /f "skip=2 tokens=2,*" %%A in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "MPATH=%%B"
if defined MPATH call set "PATH=%%MPATH%%;%%PATH%%"
if defined UPATH call set "PATH=%%UPATH%%;%%PATH%%"
exit /b 0


REM ================================================================
REM  mensagens de erro
REM ================================================================

:sem_script
echo.
echo  Nao achei o Magrow.py nesta pasta:
echo    %~dp0
echo.
echo  Coloque o Magrow.py aqui, do lado deste .bat, e rode de novo.
echo.
dir /b "%~dp0"
echo.
pause
exit /b 1

:sem_winget
echo  Este Windows nao tem o winget, entao a instalacao e manual:
echo.
echo    1. baixe em https://www.python.org/downloads/
echo    2. na primeira tela do instalador, marque "Add python.exe to PATH"
echo    3. rode este Magrow.bat de novo
echo.
pause
exit /b 1

:sem_python
echo.
echo  Sem problema. Para instalar na mao:
echo.
echo    1. baixe em https://www.python.org/downloads/
echo    2. na primeira tela do instalador, marque "Add python.exe to PATH"
echo    3. rode este Magrow.bat de novo
echo.
pause
exit /b 1

:falha_winget
echo.
echo  O winget nao conseguiu instalar o Python.
echo  Baixe em https://www.python.org/downloads/ marcando
echo  "Add python.exe to PATH" e rode este .bat de novo.
echo.
pause
exit /b 1

:falha_pip
echo.
echo  Nao consegui instalar as dependencias. Tente manualmente:
echo      "%PYEXE%" -m pip install pynput customtkinter
echo.
pause
exit /b 1

:erro_app
echo.
echo  O Magrow fechou com erro. A mensagem esta logo acima -
echo  copie e cole que eu resolvo.
echo.
pause
exit /b 1
