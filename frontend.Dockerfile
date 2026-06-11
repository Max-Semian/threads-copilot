FROM nginx:1.27-alpine

# Remove default nginx site
RUN rm -rf /usr/share/nginx/html/*

# Copy app
COPY index.html /usr/share/nginx/html/index.html

# Use template — nginx entrypoint will run envsubst on it to inject $PORT
COPY nginx.conf /etc/nginx/templates/default.conf.template

# Railway injects PORT; default to 80 for local Docker
ENV PORT=80

EXPOSE ${PORT}

CMD ["nginx", "-g", "daemon off;"]
