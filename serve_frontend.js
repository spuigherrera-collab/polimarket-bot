// Minimal static file server for the PoliMarket frontend
const http = require("http");
const fs   = require("fs");
const path = require("path");

const PORT = process.env.PORT || 3000;
const ROOT = path.join(__dirname, "frontend");

const MIME = {
  ".html": "text/html",
  ".css":  "text/css",
  ".js":   "application/javascript",
  ".json": "application/json",
  ".png":  "image/png",
  ".svg":  "image/svg+xml",
};

http.createServer((req, res) => {
  // Strip query string
  let urlPath = req.url.split("?")[0];

  // Route /static/* → frontend/*
  if (urlPath.startsWith("/static/")) {
    urlPath = urlPath.slice("/static".length);
  } else if (urlPath === "/" || !urlPath.includes(".")) {
    urlPath = "/index.html";
  }

  const filePath = path.join(ROOT, urlPath);

  // Safety: stay within ROOT
  if (!filePath.startsWith(ROOT)) {
    res.writeHead(403); res.end("Forbidden"); return;
  }

  fs.readFile(filePath, (err, data) => {
    if (err) {
      res.writeHead(404, { "Content-Type": "text/plain" });
      res.end("Not found: " + urlPath);
      return;
    }
    const ext  = path.extname(filePath);
    const mime = MIME[ext] || "application/octet-stream";
    res.writeHead(200, { "Content-Type": mime });
    res.end(data);
  });
}).listen(PORT, () => {
  console.log(`PoliMarket frontend → http://localhost:${PORT}`);
});
