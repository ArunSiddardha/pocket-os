// Sends a file to a reader whose CrossPoint File Transfer screen is open.  node send_to_crosspoint.mjs HOST FILE [FOLDER]
import { readFileSync } from "node:fs";
import { basename } from "node:path";
const [host, file, folder = "/"] = process.argv.slice(2);
const data = readFileSync(file), start = Date.now();
const ws = new WebSocket(`ws://${host}:81/`);
let sent = 0, stall;
const end = (code, text) => { console.log(text, `${((Date.now() - start) / 1000).toFixed(1)} s`); process.exit(code); };
const alive = () => { clearTimeout(stall); stall = setTimeout(() => end(1, `STALLED at ${sent} of ${data.length}`), 30000); };
// One 64 KB stretch at a time: the next goes out when the reader has confirmed the last.
const next = () => { for (const to = Math.min(sent + 65536, data.length); sent < to; sent += 4096) ws.send(data.subarray(sent, Math.min(sent + 4096, to))); };
alive();
ws.onopen = () => ws.send(`START:${basename(file)}:${data.length}:${folder}`);
ws.onerror = () => end(1, "connection failed");
ws.onclose = () => end(1, `closed by the reader at ${sent} of ${data.length}`);
ws.onmessage = ({ data: m }) => {
  alive();
  if (m === "READY" || m.startsWith("PROGRESS")) next();
  else if (m === "DONE") end(0, "DONE");
  else if (m.startsWith("ERROR")) end(1, m);
};
