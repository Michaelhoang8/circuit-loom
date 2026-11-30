"""Execute the actual client cancellation functions against real HTTP/SQLite.

The only controlled interleaving claims the queued fixture immediately before
the first cancellation POST reaches Store.cancel. No browser or ngspice runs.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from loom.http import Server
from loom.service import Service


CLIENT = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[2], 'utf8');
const base = process.argv[3], id = process.argv[4];
const calls = [], nodes = new Map();
const node = (key) => { if (!nodes.has(key)) nodes.set(key, {}); return nodes.get(key); };
const context = {
  state: { activeJob: id, cancellingTarget: null, runs: [{id, status:'queued', revision:1}] },
  $: node,
  fetch: async (path, options) => {
    const response = await fetch(base + path, options);
    calls.push({path, status: response.status, body: options?.body ? JSON.parse(options.body) : null});
    return response;
  },
  refresh: async () => {
    const row = await context.api(`/api/runs/${id}/state`);
    context.state.runs = [row];
    node('job-feedback').textContent = row.status;
  },
};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('async function api('), source.indexOf('function message(')), context);
vm.runInContext(source.slice(source.indexOf('async function cancelActiveRun('), source.indexOf('function setView(')), context);
context.cancelActiveRun().then(() => {
  if (node('job-feedback').textContent !== 'cancelling' || !node('cancel').disabled)
    throw new Error('Cancellation intent did not reach the accepted state');
  console.log(JSON.stringify({calls, feedback: node('job-feedback').textContent,
    cancel_disabled: node('cancel').disabled, pending_target: context.state.cancellingTarget}));
}).catch((error) => { console.error(error); process.exitCode=1; });
"""


def verify():
    with tempfile.TemporaryDirectory() as temporary:
        service = Service(temporary, start=False)
        server = Server(("127.0.0.1", 0), service)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            payload = {
                "specification": {
                    "arc": "inv-a",
                    "corner": "tt",
                    "slew_ps": 80,
                    "load_ff": 10,
                    "profile": "standard",
                    "scope": "grid",
                },
                "implementation": {"fixture": True},
                "source_sha256": "fixture",
                "provider": {"fixture": True},
            }
            ident, _ = service.store.submit("controlled-cancel-race", payload)
            original = service.cancel
            claimed = []

            def interleave(identifier, revision):
                if not claimed:
                    claimed.append(service.store.claim())
                original(identifier, revision)

            service.cancel = interleave
            script = Path(temporary) / "client.cjs"
            script.write_text(CLIENT, encoding="utf-8", newline="\n")
            result = subprocess.run(
                [
                    "node",
                    str(script),
                    str(ROOT / "web/app.js"),
                    f"http://127.0.0.1:{server.server_port}",
                    ident,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            execution = json.loads(result.stdout)
            posts = [row for row in execution["calls"] if row["body"] is not None]
            assert [row["status"] for row in posts] == [409, 200]
            assert [row["body"]["revision"] for row in posts] == [1, 2]
            assert all(row["path"] == f"/api/runs/{ident}/cancel" for row in posts)
            row = service.store.get(ident)
            assert row["status"] == "cancelling"
            assert (
                sum(event["type"] == "cancel-requested" for event in row["events"]) == 1
            )
            service.store.finish(ident, claimed[0][1], "cancelled")
            terminal = service.store.get(ident)
            assert terminal["status"] == "cancelled" and terminal["report_sha"] is None
            return {
                "passed": True,
                "execution": execution,
                "terminal_status": terminal["status"],
                "cancel_request_events": 1,
                "report_sha256": None,
                "scope": "Actual app API/cancellation JavaScript functions in Node VM, actual bounded HTTP server and transactional SQLite; controlled worker claim between current-state GET and first POST. No browser, native simulator or production job execution.",
            }
        finally:
            server.shutdown()
            thread.join(timeout=3)
            server.server_close()
            service.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify()
    args.output.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({"passed": True, "cancel_posts": [409, 200], "audit_intents": 1}))


if __name__ == "__main__":
    main()
