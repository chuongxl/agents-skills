FROM node:22.12.0-alpine3.21

WORKDIR /app
COPY package.json ./
COPY src ./src

USER node
EXPOSE 3000
CMD ["node", "src/server.js"]
