# Une image par service : docker build --build-arg APP=<service> -t hopla/<service> .
# 1. Construire : toutes les dépendances, puis le code d'un seul service.
FROM node:24.24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG APP
RUN npx nest build ${APP}

# 2. Exécuter : les seules dépendances de production, et le code construit.
FROM node:24.24-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
ARG APP
COPY --from=build /app/dist/apps/${APP} ./dist
USER node
CMD ["node", "dist/main.js"]
