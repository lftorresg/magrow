@echo off
REM ================================================================
REM  Magrow - atalho de duplo clique para Windows
REM  Este .bat precisa estar na MESMA pasta que magrow.py
REM ================================================================
setlocal
title Magrow
cd /d "%~dp0"

REM -- 1. o script existe?
if not exist "%~dp0magrow.py" goto sem_script

REM -- 2. achar o Python
set PYEXE=py
%PYEXE% --version >nul 2>&1
if errorlevel 1 set PYEXE=python
%PYEXE% --version >nul 2>&1
if errorlevel 1 goto sem_python

REM -- 3. garantir as dependencias
%PYEXE% -c "import pynput, customtkinter" >nul 2>&1
if errorlevel 1 (
    echo Instalando as dependencias ^(so acontece na primeira vez^)...
    echo.
    %PYEXE% -m pip install pynput customtkinter
    if errorlevel 1 goto falha_pip
    echo.
)

REM -- 4. abrir
echo Abrindo o Magrow...
echo Pode minimizar esta janela preta, mas NAO feche: ela segura o programa.
echo.
%PYEXE% "%~dp0magrow.py"
if errorlevel 1 goto erro_app
exit /b 0


:sem_script
echo.
echo  Nao achei o magrow.py nesta pasta:
echo    %~dp0
echo.
echo  Coloque o magrow.py aqui, do lado deste .bat, e rode de novo.
echo.
dir /b "%~dp0"
echo.
pause
exit /b 1

:sem_python
echo.
echo  Python nao encontrado.
echo.
echo  Baixe em https://www.python.org/downloads/
echo  IMPORTANTE: marque "Add python.exe to PATH" na primeira tela do instalador.
echo.
pause
exit /b 1

:falha_pip
echo.
echo  Nao consegui instalar as dependencias. Tente manualmente:
echo      %PYEXE% -m pip install pynput customtkinter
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