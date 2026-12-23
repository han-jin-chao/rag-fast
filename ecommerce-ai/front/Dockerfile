# 前端多阶段构建：容器内完成 npm 构建，拉取仓库后无需本地 Node
FROM hub.rat.dev/library/node:20-alpine AS build

WORKDIR /build
RUN npm config set registry https://registry.npmmirror.com

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# 运行阶段用 Nginx 托管构建产物
FROM hub.rat.dev/library/nginx:alpine

COPY --from=build /build/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
