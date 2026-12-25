@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo === Atualizando Revit MCP (v0.5: + folhas, vistas, viewports, etiquetas) ===

dotnet --list-sdks 2>nul | find "." >nul
if errorlevel 1 (
  echo.
  echo O .NET SDK nao esta instalado. Rode no cmd:
  echo   winget install Microsoft.DotNet.SDK.8
  echo   winget install Microsoft.DotNet.SDK.10
  echo Depois feche esta janela e rode o atualizar.bat de novo.
  pause
  exit /b 1
)

tasklist /FI "IMAGENAME eq Revit.exe" | find /I "Revit.exe" >nul
if not errorlevel 1 (
  echo.
  echo Feche o Revit antes de continuar ^(ele trava a DLL do add-in^).
  pause
  exit /b 1
)

set "ADDIN=%APPDATA%\Autodesk\Revit\Addins\2025\RevitMcp"
if not exist "%ADDIN%\RevitMcp.Addin.dll" (
  echo Nao achei "%ADDIN%\RevitMcp.Addin.dll".
  echo Na 1a instalacao, compile e copie a DLL na mao (veja o README).
  pause
  exit /b 1
)

echo.
echo [1/5] Compilando o add-in...
dotnet build src\Addin\RevitMcp.Addin.csproj -c Release -o build\addin
if errorlevel 1 goto erro

echo.
echo [2/5] Compilando o servidor MCP...
dotnet build src\Server\RevitMcp.Server.csproj -c Release -o build\server
if errorlevel 1 goto erro

echo.
echo [3/5] Compilando o modulo de script ^(executar_codigo^)...
set "SCRIPT_OK=1"
set "ROSLYN_DIR="
rem Revit no .NET 8 (src\local.props com net8.0): usa o compilador do SDK 8
if not exist src\local.props goto build_script
findstr /C:"net8.0" src\local.props >nul
if errorlevel 1 goto build_script
for /d %%D in ("%ProgramFiles%\dotnet\sdk\8.*") do set "ROSLYN_DIR=%%~D\Roslyn\bincore"
:build_script
if defined ROSLYN_DIR goto build_script8
dotnet build src\Scripting\RevitMcp.Scripting.csproj -c Release -o build\scripting
goto build_script_done
:build_script8
dotnet build src\Scripting\RevitMcp.Scripting.csproj -c Release -o build\scripting "-p:RoslynBin=%ROSLYN_DIR%"
:build_script_done
if errorlevel 1 set "SCRIPT_OK=0"
if "%SCRIPT_OK%"=="0" echo AVISO: o modulo de script nao compilou. O resto funciona, so o executar_codigo fica indisponivel.

echo.
echo [4/5] Instalando o add-in...
copy /Y "%ADDIN%\RevitMcp.Addin.dll" "%ADDIN%\RevitMcp.Addin.dll.bak" >nul
copy /Y build\addin\RevitMcp.Addin.dll "%ADDIN%\" >nul
if errorlevel 1 goto erro
if "%SCRIPT_OK%"=="1" (
  if not exist "%ADDIN%\scripting" mkdir "%ADDIN%\scripting"
  copy /Y build\scripting\*.dll "%ADDIN%\scripting\" >nul
)

echo.
echo [5/5] Instalando o servidor ^(pode estar em uso pelo Claude; renomeio a versao antiga^)...
set "STAMP=%RANDOM%%RANDOM%"
if exist server\RevitMcp.Server.dll ren server\RevitMcp.Server.dll RevitMcp.Server.old%STAMP%.dll
copy /Y build\server\RevitMcp.Server.dll server\ >nul
if errorlevel 1 goto erro
copy /Y build\server\RevitMcp.Server.deps.json server\ >nul
copy /Y build\server\RevitMcp.Server.runtimeconfig.json server\ >nul
del /Q server\RevitMcp.Server.old*.dll 2>nul

echo.
echo OK! Agora: feche e abra o app do Claude ^(pra carregar as tools novas^) e abra o Revit.
pause
exit /b 0

:erro
echo.
echo *** Deu erro. Veja as mensagens acima. ***
pause
exit /b 1
