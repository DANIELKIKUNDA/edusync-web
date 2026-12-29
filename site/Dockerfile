# The public site, alone: it never touches the application, its database or its secrets.
FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html 404.html site.css site.js /usr/share/nginx/html/
COPY img /usr/share/nginx/html/img
COPY font /usr/share/nginx/html/font
HEALTHCHECK --interval=30s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
