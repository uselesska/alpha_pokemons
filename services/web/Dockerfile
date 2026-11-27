# Сборка фронта и раздача статики nginx. nginx же проксирует /api/ на go-api,
# поэтому браузер ходит в API с того же адреса — без CORS и отдельного порта.
FROM node:24.11.1-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Адрес API вшивается в сборку; /api — тот же origin, см. nginx.conf.
ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:1.28.0-alpine
ENV WEB_REMOTE_API_HOST=""
ENV NGINX_ENVSUBST_FILTER="^WEB_REMOTE_API_HOST$"
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
