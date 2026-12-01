# Frontend image (T-1.4, T-5.1). Not built on the dev host (no container engine); see demo/versions.md.
FROM registry.redhat.io/ubi9/nodejs-24-minimal:latest AS build
USER 0
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM registry.redhat.io/ubi9/nodejs-24-minimal:latest
USER 0
WORKDIR /app
COPY --from=build --chown=1001:0 /app/.next/standalone ./
COPY --from=build --chown=1001:0 /app/.next/static ./.next/static
USER 1001
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1
EXPOSE 3000
CMD ["node", "server.js"]
