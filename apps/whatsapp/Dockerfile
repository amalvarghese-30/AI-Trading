FROM node:20-alpine

WORKDIR /app

RUN apk add --no-cache git ca-certificates

COPY apps/whatsapp/package.json ./
RUN npm install --omit=dev --no-audit --no-fund

COPY apps/whatsapp/server.js ./

ENV NODE_ENV=production \
    PORT=3001 \
    AUTH_DIR=/data/auth

RUN mkdir -p /data/auth

EXPOSE 3001

CMD ["node", "server.js"]
