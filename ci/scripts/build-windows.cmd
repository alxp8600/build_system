@echo off
REM Windows MSVC 构建脚本
setlocal enabledelayedexpansion

if "%PRODUCT%"=="" ( echo PRODUCT not set & exit /b 1 )
if "%VERSION%"=="" ( echo VERSION not set & exit /b 1 )
if "%CHANNEL%"=="" ( echo CHANNEL not set & exit /b 1 )
if "%BUILD_TYPE%"=="" set BUILD_TYPE=RelWithDebInfo
if "%ARCHS%"==""     set ARCHS=x64 x86

set OUT_DIR=%CD%\build\windows
set DIST_DIR=%OUT_DIR%\dist
set SYM_DIR=%OUT_DIR%\symbols
mkdir "%DIST_DIR%" 2>nul
mkdir "%SYM_DIR%"  2>nul

echo == Building Windows SDK | %BUILD_TYPE% | archs=%ARCHS%

for %%A in (%ARCHS%) do (
    set ARCH=%%A
    if "%%A"=="x86" ( set CMAKE_ARCH=Win32 ) else ( set CMAKE_ARCH=x64 )

    set BUILD_SUBDIR=%OUT_DIR%\build-%%A
    mkdir "!BUILD_SUBDIR!" 2>nul

    cmake -S . -B "!BUILD_SUBDIR!" -G "Visual Studio 17 2022" -A !CMAKE_ARCH! ^
        -DCMAKE_BUILD_TYPE=%BUILD_TYPE% ^
        -DSDK_VERSION=%VERSION% ^
        -DSDK_CHANNEL=%CHANNEL% ^
        -DSDK_BUILD_ID=%BUILD_ID% ^
        -DSDK_GIT_SHA=%GIT_SHA% || exit /b 1

    cmake --build "!BUILD_SUBDIR!" --config %BUILD_TYPE% --parallel || exit /b 1
    ctest --test-dir "!BUILD_SUBDIR!" -C %BUILD_TYPE% --output-on-failure --output-junit "%OUT_DIR%\junit-%%A.xml"

    REM 收集 dll / lib / pdb
    set PKG_DIR=%DIST_DIR%\%%A
    mkdir "!PKG_DIR!" 2>nul
    copy "!BUILD_SUBDIR!\%BUILD_TYPE%\*.dll" "!PKG_DIR!\" >nul 2>&1
    copy "!BUILD_SUBDIR!\%BUILD_TYPE%\*.lib" "!PKG_DIR!\" >nul 2>&1

    set SYM_OUT=%SYM_DIR%\%%A
    mkdir "!SYM_OUT!" 2>nul
    copy "!BUILD_SUBDIR!\%BUILD_TYPE%\*.pdb" "!SYM_OUT!\" >nul 2>&1
)

REM 拷贝 include 头文件
xcopy /E /I /Y include "%DIST_DIR%\include" >nul

REM 打包 zip
powershell -NoProfile -Command ^
    "Compress-Archive -Path '%DIST_DIR%\*' -DestinationPath '%DIST_DIR%\%PRODUCT%-%VERSION%-%CHANNEL%-win.zip' -Force"

REM sha256
powershell -NoProfile -Command ^
    "(Get-FileHash '%DIST_DIR%\%PRODUCT%-%VERSION%-%CHANNEL%-win.zip' -Algorithm SHA256).Hash.ToLower()" ^
    > "%DIST_DIR%\%PRODUCT%-%VERSION%-%CHANNEL%-win.zip.sha256"

echo OK Windows build done.
exit /b 0