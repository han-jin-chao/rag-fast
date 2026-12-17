# 后端运行时镜像：直接使用本地 mvn package 产出的 fat jar，避免在容器里再跑一遍 Maven
# 改了后端代码 → 本地 mvn -DskipTests package → docker compose restart backend
# （compose 里把 target jar 挂载到 /app/app.jar，重启即加载新包）
FROM hub.rat.dev/library/eclipse-temurin:17-jre

WORKDIR /app

# 匹配 meter-kb-platform-<version>.jar（忽略 .jar.original）
COPY target/meter-kb-platform-*.jar /app/app.jar

EXPOSE 8080

ENTRYPOINT ["java", "-Dfile.encoding=UTF-8", "-jar", "/app/app.jar"]
