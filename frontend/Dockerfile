FROM node:22-bookworm-slim AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --include=dev

COPY . .

ARG VITE_WOMPI_ENABLED=false

ENV VITE_API_URL=/api
ENV VITE_API_DOCS_URL=/docs
ENV VITE_WOMPI_ENABLED=${VITE_WOMPI_ENABLED}

RUN npm run build

FROM nginx:stable-alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
