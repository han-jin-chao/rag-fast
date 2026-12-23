FROM hub.rat.dev/library/maven:3.9-eclipse-temurin-17 AS build
WORKDIR /build
RUN mkdir -p /root/.m2 && printf '<settings><mirrors><mirror><id>aliyun</id><mirrorOf>central</mirrorOf><url>https://maven.aliyun.com/repository/public</url></mirror></mirrors></settings>' > /root/.m2/settings.xml
COPY pom.xml .
RUN mvn -B -q dependency:go-offline
COPY src ./src
RUN mvn -B -q package -DskipTests

FROM hub.rat.dev/library/eclipse-temurin:17-jre
WORKDIR /app
COPY --from=build /build/target/ecommerce-ai-platform.jar /app/app.jar
EXPOSE 8081
ENTRYPOINT ["java", "-Dfile.encoding=UTF-8", "-jar", "/app/app.jar"]
