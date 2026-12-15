// HTTPS server for phones on the same Wi-Fi (browsers only allow the microphone on https:// or localhost).
// Usage:  npm run build  then  npm run start:https      (dev mode: set KKF_DEV=1)
// Needs certs/cert.pem + certs/key.pem in the project root: run scripts/make_cert.ps1 once.
import { createServer } from "node:https";
import { readFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import os from "node:os";
import next from "next";

const here = path.dirname(fileURLToPath(import.meta.url));
const certDir = path.resolve(here, "..", "certs");
const certFile = path.join(certDir, "cert.pem");
const keyFile = path.join(certDir, "key.pem");
if (!existsSync(certFile) || !existsSync(keyFile)) {
  console.error(`No certificate in ${certDir}. Run scripts\\make_cert.ps1 first.`);
  process.exit(1);
}

const port = Number(process.env.PORT || 3443);
const dev = process.env.KKF_DEV === "1";
const app = next({ dev, dir: here, hostname: "0.0.0.0", port });
const handle = app.getRequestHandler();
await app.prepare();

createServer({ cert: readFileSync(certFile), key: readFileSync(keyFile) }, (req, res) => handle(req, res)).listen(
  port,
  "0.0.0.0",
  () => {
    const ips = Object.values(os.networkInterfaces())
      .flat()
      .filter((a) => a && a.family === "IPv4" && !a.internal && !a.address.startsWith("169.254."))
      .map((a) => a.address);
    console.log(`Karaoke Key Finder (HTTPS, ${dev ? "dev" : "production"}) is running:`);
    console.log(`  this laptop: https://localhost:${port}`);
    for (const ip of ips) console.log(`  phone:       https://${ip}:${port}`);
  },
);
