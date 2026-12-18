# 后端多阶段构建：容器内完成 Maven 打包，拉取仓库后无需本地 JDK / Maven
FROM hub.rat.dev/library/maven:3.9-eclipse-temurin-17 AS build

# 使用阿里云 Maven 镜像，避免中央仓库在国内拉取超时
RUN mkdir -p /root/.m2 && cat > /root/.m2/settings.xml <<'EOF'
<settings>
  <mirrors>
    <mirror>
      <id>aliyun</id>
      <mirrorOf>central</mirrorOf>
      <url>https://maven.aliyun.com/repository/public</url>
    </mirror>
  </mirrors>
</settings>
EOF

WORKDIR /build
COPY pom.xml .
# 先拉依赖，利用构建缓存
RUN mvn -q -B dependency:go-offline
COPY src ./src
RUN mvn -q -B -DskipTests package

# 运行阶段只保留 JRE
FROM hub.rat.dev/library/eclipse-temurin:17-jre

WORKDIR /app
COPY --from=build /build/target/meter-kb-platform-*.jar /app/app.jar

EXPOSE 8080
ENTRYPOINT ["java", "-Dfile.encoding=UTF-8", "-jar", "/app/app.jar"]
