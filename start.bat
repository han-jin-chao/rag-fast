@echo off
chcp 65001 >nul
setlocal
title 智衡 KnowledgeCore 一键启动
rem ================================================================
rem  智衡 企业知识中枢 一键启动：Redis + AI 服务 + 后端 + 前端
rem  双击运行即可；各服务在独立窗口中运行，关闭窗口即停止对应服务
rem ================================================================

set "ROOT=%~dp0"
set "PLATFORM=%ROOT%meter-kb-platform"
set "DOCKER=C:\Users\Administrator\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe"
set "JAVA_HOME=D:\dev-tools\jdk17"
set "MVN=D:\dev-tools\apache-maven-3.9.9\bin\mvn.cmd"
set "MAVEN_SETTINGS=D:\dev-tools\maven-settings.xml"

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
    set "JAVA_HOME=%JAVA_HOME%"
    call "%MVN%" -q -s "%MAVEN_SETTINGS%" -f "%PLATFORM%\backend\pom.xml" package -DskipTests
    if errorlevel 1 (
        echo     [错误] 后端编译失败，请检查上方错误信息
        pause
        exit /b 1
    )
)
start "KnowledgeCore Backend" /D "%PLATFORM%\backend" cmd /k ""%JAVA_HOME%\bin\java.exe" -Dfile.encoding=UTF-8 -jar target\meter-kb-platform-1.0.0.jar"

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
