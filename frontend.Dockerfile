FROM nginx:1.27-alpine

# Remove default nginx site
RUN rm -rf /usr/share/nginx/html/*

# Copy app files (relative to build context = project root)
COPY frontend/index.html /usr/share/nginx/html/index.html
COPY frontend/css/ /usr/share/nginx/html/css/
COPY frontend/js/ /usr/share/nginx/html/js/

# Use template — nginx entrypoint will run envsubst on it to inject $PORT
COPY frontend.nginx.conf /etc/nginx/templates/default.conf.template

# Railway injects PORT; default to 80 for local Docker
ENV PORT=80

EXPOSE ${PORT}

CMD ["nginx", "-g", "daemon off;"]
