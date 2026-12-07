FROM node:22-bookworm-slim AS web-build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ .
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=web-build /web/dist /srv/web/dist
EXPOSE 8088
CMD ["uvicorn", "netmon.web.app:app", "--host", "0.0.0.0", "--port", "8088"]
