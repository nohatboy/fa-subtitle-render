// Upload a file to Zernio R2 media storage: presign -> PUT -> HEAD verify.
// Usage: node zernio_upload.mjs <apiKey> <file> <filename>
// Prints "PUBLICURL <url>" on success; exits nonzero on failure.
import { Zernio } from "@zernio/node";
import { readFileSync } from "node:fs";

const [, , key, file, filename] = process.argv;
if (!key || !file || !filename) {
  console.error("usage: node zernio_upload.mjs <apiKey> <file> <filename>");
  process.exit(2);
}

const body = readFileSync(file);
const client = new Zernio({ apiKey: key, timeout: 180_000 });

const presignRaw = await client.media.getMediaPresignedUrl({
  body: { filename, contentType: "video/mp4", size: body.length },
});
const { uploadUrl, publicUrl } = presignRaw.data ?? presignRaw;
if (!uploadUrl || !publicUrl) {
  console.error("presign failed:", JSON.stringify(presignRaw.data ?? presignRaw).slice(0, 300));
  process.exit(1);
}

const put = await fetch(uploadUrl, {
  method: "PUT",
  headers: { "Content-Type": "video/mp4" },
  body,
});
const head = await fetch(publicUrl, { method: "HEAD" });
const len = Number(head.headers.get("content-length") ?? -1);
console.log(`PUT ${put.status} | HEAD ${head.status} | content-length ${len} (expected ${body.length})`);
if (put.status !== 200 || head.status !== 200 || len !== body.length) {
  console.error("UPLOAD CHAIN FAILED");
  process.exit(1);
}
console.log("UPLOADED-OK");
console.log("PUBLICURL " + publicUrl);
