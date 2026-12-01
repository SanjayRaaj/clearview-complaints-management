import { cp, mkdir } from "node:fs/promises";
import { resolve } from "node:path";

const standaloneNext = resolve(process.cwd(), ".next/standalone/.next");
const staticSource = resolve(process.cwd(), ".next/static");
const staticTarget = resolve(standaloneNext, "static");

await mkdir(standaloneNext, { recursive: true });
await cp(staticSource, staticTarget, { recursive: true, force: true });

console.log("Copied Next.js static assets into the standalone bundle.");
