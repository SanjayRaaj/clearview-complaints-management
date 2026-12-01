import process from "node:process";

// `next start` cannot serve an `output: standalone` build. Run Next's generated server
// directly so the static CSS and JavaScript assets resolve from the standalone output.
process.env.HOSTNAME ||= "127.0.0.1";
process.env.PORT ||= "3000";
process.env.BACKEND_URL ||= "http://127.0.0.1:8000";

await import("../.next/standalone/server.js");
