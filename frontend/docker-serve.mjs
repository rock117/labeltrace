/**
 * Serve Vite dist + proxy /api and /health to the API container.
 * Uses only Node builtins so the runtime image needs no npm install.
 */
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.STATIC_ROOT || path.join(__dirname, "dist");
const port = Number(process.env.PORT || 80);
const apiHost = process.env.API_HOST || "api";
const apiPort = Number(process.env.API_PORT || 8000);

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".map": "application/json",
};

function contentType(filePath) {
  return MIME[path.extname(filePath).toLowerCase()] || "application/octet-stream";
}

function sendFile(res, filePath) {
  const stream = fs.createReadStream(filePath);
  res.writeHead(200, { "Content-Type": contentType(filePath) });
  stream.pipe(res);
  stream.on("error", () => {
    if (!res.headersSent) res.writeHead(500);
    res.end("read error");
  });
}

function proxy(req, res) {
  const headers = { ...req.headers, host: `${apiHost}:${apiPort}` };
  const opts = {
    hostname: apiHost,
    port: apiPort,
    path: req.url,
    method: req.method,
    headers,
  };
  const upstream = http.request(opts, (up) => {
    res.writeHead(up.statusCode || 502, up.headers);
    up.pipe(res);
  });
  upstream.on("error", (err) => {
    if (!res.headersSent) {
      res.writeHead(502, { "Content-Type": "text/plain; charset=utf-8" });
    }
    res.end(`Bad gateway: ${err.message}`);
  });
  req.pipe(upstream);
}

const server = http.createServer((req, res) => {
  const url = req.url || "/";
  if (url === "/health" || url.startsWith("/api/") || url === "/api") {
    proxy(req, res);
    return;
  }

  const rel = decodeURIComponent(url.split("?")[0]);
  const safe = path.normalize(rel).replace(/^(\.\.[/\\])+/, "");
  let filePath = path.join(root, safe);
  if (safe.endsWith("/") || !path.extname(safe)) {
    const asFile = filePath;
    const asIndex = path.join(filePath, "index.html");
    if (fs.existsSync(asFile) && fs.statSync(asFile).isFile()) {
      sendFile(res, asFile);
      return;
    }
    if (fs.existsSync(asIndex)) {
      sendFile(res, asIndex);
      return;
    }
    const spa = path.join(root, "index.html");
    if (fs.existsSync(spa)) {
      sendFile(res, spa);
      return;
    }
    res.writeHead(404);
    res.end("Not found");
    return;
  }

  if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
    const spa = path.join(root, "index.html");
    if (fs.existsSync(spa)) {
      sendFile(res, spa);
      return;
    }
    res.writeHead(404);
    res.end("Not found");
    return;
  }
  sendFile(res, filePath);
});

server.listen(port, "0.0.0.0", () => {
  console.log(`web listening on :${port}, static=${root}, api=${apiHost}:${apiPort}`);
});
