# Next.js dashboard image for Project Aegis.
# Build from the repository root:
#   docker build -f infrastructure/docker/frontend.Dockerfile -t aegis-frontend .

FROM oven/bun:1 AS build
ARG AEGIS_API_URL=http://backend:8000
ENV AEGIS_API_URL=${AEGIS_API_URL}
WORKDIR /app

COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile

COPY frontend ./
RUN bun run build

FROM oven/bun:1-slim
ARG AEGIS_API_URL=http://backend:8000
ENV NODE_ENV=production \
    AEGIS_API_URL=${AEGIS_API_URL}
WORKDIR /app

COPY --from=build /app ./
EXPOSE 3000
CMD ["bun", "x", "next", "start", "-H", "0.0.0.0", "-p", "3000"]
