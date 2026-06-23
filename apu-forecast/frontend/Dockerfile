FROM nginx:1.25-alpine

# Copy static assets into nginx's default serving directory
COPY . /usr/share/nginx/html/

# Override the default nginx config to add correct MIME types and
# disable server_tokens (security best practice) while keeping it simple
RUN echo 'server { \
    listen 80; \
    server_name _; \
    root /usr/share/nginx/html; \
    index index.html; \
    server_tokens off; \
    location / { try_files $uri $uri/ /index.html; } \
}' > /etc/nginx/conf.d/default.conf

EXPOSE 80
