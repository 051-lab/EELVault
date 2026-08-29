@echo off
setlocal
set "VSDIR=C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools"
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 exit /b 1

set "NAME=%~1"
for %%I in ("%~dp0.") do set "HERE=%%~fI"
set "VENDOR=%HERE%\vendor\%NAME%"
set "OUT=%TEMP%\eelvault-airwindows-reference"
if not exist "%OUT%" mkdir "%OUT%"

if /I "%NAME%"=="ChannelX" set "DEFINE=REF_CHANNELX"
if /I "%NAME%"=="ToTape9" set "DEFINE=REF_TOTAPE9"
if /I "%NAME%"=="Srsly3" set "DEFINE=REF_SRSLY3"
if /I "%NAME%"=="X2Buss" set "DEFINE=REF_X2BUSS"
if "%DEFINE%"=="" exit /b 2

cl /nologo /O2 /EHsc /std:c++14 /D_USE_MATH_DEFINES /D%DEFINE% /I"%HERE%" /I"%VENDOR%" "%HERE%\render_reference.cpp" "%VENDOR%\%NAME%.cpp" "%VENDOR%\%NAME%Proc.cpp" /Fe:"%OUT%\%NAME%.exe"
exit /b %errorlevel%
