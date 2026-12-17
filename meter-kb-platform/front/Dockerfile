# 前端：dist 由本地 `npm run build` 生成后直接拷进 nginx
# 这样容器里不用拉 370MB 的 node 镜像，构建飞快
# 改前端 → 本地 npm run build → docker compose restart front（dist 已挂载到容器，甚至无需重建）
FROM hub.rat.dev/library/nginx:alpine
COPY dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
