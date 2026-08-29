@echo off
rem Build the host-faithful native EEL validator with MSVC.
rem Requires Visual Studio Build Tools with the C++ workload (cl.exe).
rem Usage: build_msvc.bat   (run from a normal cmd; vcvars is located automatically)

setlocal
set VSDIR=C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 (
  echo ERROR: vcvars64.bat not found. Install VS Build Tools with the C++ workload.
  exit /b 1
)

set ROOT=%~dp0..
set EEL=%ROOT%\native\vendor\eel2
set SRC=%ROOT%\native\src
set OUT=%ROOT%\native\build

if not exist "%OUT%" mkdir "%OUT%"

echo Compiling eel_check (NSEEL 1b9f89d)...
cl /nologo /O2 /W3 /EHsc ^
  /I"%EEL%" /I"%EEL%\numericSys" /I"%EEL%\numericSys\HPFloat" /I"%EEL%\numericSys\FilterDesign" ^
  /DJAMESDSP_REFERENCE_IMPL ^
  "%SRC%\eel_check.c" ^
  "%EEL%\nseel-compiler.c" ^
  "%EEL%\nseel-ram.c" ^
  "%EEL%\y.tab.c" ^
  "%EEL%\s_str.c" ^
  "%EEL%\fft.c" ^
  "%EEL%\cpthread.c" ^
  "%EEL%\numericSys\HPFloat\constant.c" ^
  "%EEL%\numericSys\codelet.c" ^
  "%EEL%\numericSys\FFTConvolver.c" ^
  "%EEL%\numericSys\libsamplerate\samplerate.c" ^
  "%EEL%\numericSys\libsamplerate\src_sinc.c" ^
  "%EEL%\numericSys\libsamplerate\src_linear.c" ^
  "%EEL%\numericSys\FilterDesign\generalFdesign.c" ^
  "%EEL%\numericSys\FilterDesign\cos_fib_paraunitary.c" ^
  "%EEL%\numericSys\FilterDesign\polyphaseFilterbank.c" ^
  "%EEL%\numericSys\FilterDesign\polyphaseASRC.c" ^
  "%EEL%\numericSys\FilterDesign\eqnerror.c" ^
  "%EEL%\numericSys\FilterDesign\firls.c" ^
  "%EEL%\numericSys\SolveLinearSystem\inv.c" ^
  "%EEL%\numericSys\SolveLinearSystem\pinv.c" ^
  "%EEL%\numericSys\SolveLinearSystem\mldivide.c" ^
  "%EEL%\numericSys\SolveLinearSystem\mrdivide.c" ^
  "%EEL%\numericSys\SolveLinearSystem\qr_fact.c" ^
  "%EEL%\numericSys\solvopt.c" ^
  "%EEL%\numericSys\cpoly.c" ^
  "%EEL%\numericSys\MersenneTwister.c" ^
  "%EEL%\numericSys\quadprog.c" ^
  "%EEL%\numericSys\HPFloat\atox.c" ^
  "%EEL%\numericSys\HPFloat\constant.c" ^
  "%EEL%\numericSys\HPFloat\cxaop.c" ^
  "%EEL%\numericSys\HPFloat\cxbasic.c" ^
  "%EEL%\numericSys\HPFloat\cxconstant.c" ^
  "%EEL%\numericSys\HPFloat\cxconvf.c" ^
  "%EEL%\numericSys\HPFloat\cxexp.c" ^
  "%EEL%\numericSys\HPFloat\cxhypb.c" ^
  "%EEL%\numericSys\HPFloat\cxidiv.c" ^
  "%EEL%\numericSys\HPFloat\cxpow.c" ^
  "%EEL%\numericSys\HPFloat\cxprcmp.c" ^
  "%EEL%\numericSys\HPFloat\cxtrig.c" ^
  "%EEL%\numericSys\HPFloat\hpaconf.c" ^
  "%EEL%\numericSys\HPFloat\prcxpr.c" ^
  "%EEL%\numericSys\HPFloat\print.c" ^
  "%EEL%\numericSys\HPFloat\prxpr.c" ^
  "%EEL%\numericSys\HPFloat\sfmod.c" ^
  "%EEL%\numericSys\HPFloat\shift.c" ^
  "%EEL%\numericSys\HPFloat\xadd.c" ^
  "%EEL%\numericSys\HPFloat\xchcof.c" ^
  "%EEL%\numericSys\HPFloat\xdiv.c" ^
  "%EEL%\numericSys\HPFloat\xevtch.c" ^
  "%EEL%\numericSys\HPFloat\xexp.c" ^
  "%EEL%\numericSys\HPFloat\xfmod.c" ^
  "%EEL%\numericSys\HPFloat\xfrac.c" ^
  "%EEL%\numericSys\HPFloat\xhypb.c" ^
  "%EEL%\numericSys\HPFloat\xivhypb.c" ^
  "%EEL%\numericSys\HPFloat\xivtrg.c" ^
  "%EEL%\numericSys\HPFloat\xlog.c" ^
  "%EEL%\numericSys\HPFloat\xmul.c" ^
  "%EEL%\numericSys\HPFloat\xneg.c" ^
  "%EEL%\numericSys\HPFloat\xprcmp.c" ^
  "%EEL%\numericSys\HPFloat\xpwr.c" ^
  "%EEL%\numericSys\HPFloat\xsigerr.c" ^
  "%EEL%\numericSys\HPFloat\xsqrt.c" ^
  "%EEL%\numericSys\HPFloat\xtodbl.c" ^
  "%EEL%\numericSys\HPFloat\xtoflt.c" ^
  "%EEL%\numericSys\HPFloat\xtrig.c" ^
  /Fe:"%OUT%\eel_check.exe"
if errorlevel 1 (
  echo BUILD FAILED
  exit /b 1
)
echo BUILD OK: %OUT%\eel_check.exe
endlocal
