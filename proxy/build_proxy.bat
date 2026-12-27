@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if errorlevel 1 exit /b 1
cl /nologo /O2 /GS- /LD "%~dp0msimg32.c" /Fe:"%~dp0msimg32.dll" /Fo:"%~dp0msimg32.obj" /link /DEF:"%~dp0msimg32.def" /NODEFAULTLIB /ENTRY:DllMain kernel32.lib /IMPLIB:"%~dp0msimg32.lib"
if errorlevel 1 exit /b 1
del /q "%~dp0msimg32.obj" "%~dp0msimg32.lib" "%~dp0msimg32.exp" 2>nul
copy /y "%~dp0msimg32.dll" "%~dp0..\..\Bin\x64\msimg32.dll"
