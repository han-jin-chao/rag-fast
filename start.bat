@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title 智衡 KnowledgeCore 一键启动
rem ================================================================
rem  智衡 企业知识中枢 一键启动：Redis + AI 服务 + 后端 + 前端
rem  双击运行即可；各服务在独立窗口中运行，关闭窗口即停止对应服务
rem  依赖：Docker Desktop、JDK 17、Maven、Node.js 均已加入 PATH
rem ================================================================

set "ROOT=%~dp0"
set "PLATFORM=%ROOT%meter-kb-platform"

rem ---------- 探测基础命令（不再写死本机路径） ----------
where docker >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 docker，请安装 Docker Desktop 并确保 docker 在 PATH 中
    pause
    exit /b 1
)
set "DOCKER=docker"

where java >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 java，请安装 JDK 17 并确保 java 在 PATH 中
    pause
    exit /b 1
)
for /f "delims=" %%i in ('where java') do (
    set "JAVA_BIN=%%~dpi"
    set "JAVA_HOME=%%~dpi.."
    goto :java_found
)
:java_found

where mvn >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 mvn，请安装 Maven 并确保 mvn 在 PATH 中
    pause
    exit /b 1
)
set "MVN=mvn"

rem 可选：使用用户目录下的 Maven settings（存在才传 -s）
set "MAVEN_SETTINGS_ARG="
if exist "%USERPROFILE%\.m2\settings.xml" set "MAVEN_SETTINGS_ARG=-s %USERPROFILE%\.m2\settings.xml"

echo.
echo [1/4] 启动 Redis ...
"%DOCKER%" start meter-redis >nul 2>&1
if errorlevel 1 (
    echo     [警告] Redis 容器启动失败，请确认 Docker Desktop 已运行
) else (
    echo     Redis 已启动（端口 6379）
)

echo [2/4] 启动 AI 服务（FastAPI，端口 8001）...
start "KnowledgeCore AI Service" /D "%PLATFORM%\ai-service" cmd /k "py -X utf8 main.py"

echo [3/4] 启动后端（Spring Boot，端口 8080）...
if not exist "%PLATFORM%\backend\target\meter-kb-platform-1.0.0.jar" (
    echo     首次运行，正在编译后端 ...
    call "%MVN%" -q %MAVEN_SETTINGS_ARG% -f "%PLATFORM%\backend\pom.xml" package -DskipTests
    if errorlevel 1 (
        echo     [错误] 后端编译失败，请检查上方错误信息
        pause
        exit /b 1
    )
)
start "KnowledgeCore Backend" /D "%PLATFORM%\backend" cmd /k ""%JAVA_BIN%java.exe" -Dfile.encoding=UTF-8 -jar target\meter-kb-platform-1.0.0.jar"

echo [4/4] 启动前端（Vite，端口 5173）...
if not exist "%PLATFORM%\front\node_modules" (
    echo     首次运行，正在安装前端依赖 ...
    call npm install --registry=https://registry.npmmirror.com --prefix "%PLATFORM%\front"
    if errorlevel 1 (
        echo     [错误] 前端依赖安装失败，请检查上方错误信息
        pause
        exit /b 1
    )
)
start "KnowledgeCore Frontend" /D "%PLATFORM%\front" cmd /k "npm run dev"

echo.
echo 全部服务已启动：
echo     前端页面：    http://localhost:5173
echo     后端接口文档：http://localhost:8080/swagger-ui.html
echo     AI 服务：    http://localhost:8001/docs
echo     默认管理员：  admin / admin123
echo.
echo 提示：AI 服务首次启动需加载向量索引，约 10-30 秒后即可使用。
pause
