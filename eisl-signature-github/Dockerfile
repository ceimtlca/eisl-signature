ARG NGINX_BASE_IMAGE=nginxinc/nginx-unprivileged:stable-alpine
FROM ${NGINX_BASE_IMAGE}

# Seuls le prototype et sa configuration web entrent dans l'image.
COPY eisl-signature/index.html /usr/share/nginx/html/index.html
COPY deploy/hostinger/nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 8080
