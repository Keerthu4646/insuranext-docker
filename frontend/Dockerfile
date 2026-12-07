# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime
# nginx.conf is a template: the image entrypoint substitutes ${API_UPSTREAM} into conf.d at start-up.
# A pre-rendered default.conf is also baked in, so a read-only root filesystem still works.
ENV API_UPSTREAM=http://gateway:8080
USER root
COPY nginx.conf /etc/nginx/templates/default.conf.template
RUN sed 's|${API_UPSTREAM}|http://gateway:8080|' /etc/nginx/templates/default.conf.template > /etc/nginx/conf.d/default.conf \
 && chown -R 101:101 /etc/nginx/conf.d /etc/nginx/templates
USER 101
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
