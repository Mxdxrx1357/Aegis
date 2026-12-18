# Next.js dashboard image for Project Aegis.
# Build from the repository root:
#   docker build -f infrastructure/docker/frontend.Dockerfile -t aegis-frontend .

FROM oven/bun:1 AS build
WORKDIR /app

COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile

COPY frontend ./
RUN bun run build

FROM oven/bun:1-slim
ENV NODE_ENV=production
WORKDIR /app

COPY --from=build /app ./
EXPOSE 3000
CMD ["bun", "run", "start", "--hostname", "0.0.0.0", "--port", "3000"]
