# Frontend Dockerfile with optimized layer caching
FROM node:20-alpine AS deps
WORKDIR /app
# Copy only package files first (cached unless package.json changes)
COPY package.json /app/package.json
RUN npm install

FROM node:20-alpine AS build
WORKDIR /app
# Copy installed node_modules from deps stage
COPY --from=deps /app/node_modules /app/node_modules
COPY package.json /app/package.json
# Copy source code (changes frequently)
COPY . /app
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
