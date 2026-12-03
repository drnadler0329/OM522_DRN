"""Serve the scheduler and checker on this computer's loopback interface."""

import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import marimo as mo

    import argparse
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    import mimetypes
    from pathlib import Path
    import threading
    from urllib.parse import quote, unquote, urlsplit
    from uuid import uuid4
    import webbrowser

    from final_schedule_experiment import DATA, OUTPUT, ROOT, Settings, check_nominal, run_experiment


    CHECK_OUTPUT = ROOT / "schedule_check_runs"
    ASSETS = {"": "index.html", "app.css": "app.css", "app.js": "app.js"}
    INPUTS = ("activities.csv", "precedence.csv", "resource_requirements.csv",
              "resource_capacities.csv")
    ARTIFACTS = ("baseline.json", "annealing.json", "summary.json", "scenario_inputs.csv",
                 "scenario_metrics.csv", "scenario_schedules.csv", "scenario_comparison.png",
                 "milestone_delay_comparison.png",
                 "annealing_history.csv", *(f"{method}/{name}"
                 for method in ("baseline", "annealing")
                 for name in ("decision.json", "schedule.csv", "check_report.json")))


    class BrowserHandler(BaseHTTPRequestHandler):
        def local_host(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def send_bytes(self, content, kind, status=200, filename=None):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(content)

        def send_json(self, data, status=200):
            self.send_bytes(json.dumps(data, allow_nan=False).encode(),
                            "application/json; charset=utf-8", status)

        def do_GET(self):
            if not self.local_host():
                self.send_error(403)
                return
            route = unquote(urlsplit(self.path).path).strip("/")
            if route in ASSETS:
                asset = ROOT / "schedule_web" / ASSETS[route]
                kind = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                self.send_bytes(asset.read_bytes(), f"{kind}; charset=utf-8")
                return
            if route == "api/catalog":
                cases = sorted(str(folder) for folder in DATA.iterdir() if folder.is_dir()
                               and all((folder / name).is_file() for name in INPUTS))
                decisions = []
                for run in sorted(OUTPUT.glob("*"), reverse=True):
                    try:
                        summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
                        if summary["status"] != "complete":
                            continue
                        stamp, _, suffix = run.name.partition("_")
                        date = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
                        run_id = suffix.rsplit("_", 1)[-1]
                        instance = summary["input_dir"]
                        for method in ("baseline", "annealing"):
                            path = run / f"{method}.json"
                            if not path.is_file():
                                path = run / method / "decision.json"
                            if path.is_file():
                                decisions.append(dict(path=str(path), instance=instance,
                                                      label=f"{Path(instance).name} · {method} · {date} · {run_id}"))
                    except (OSError, ValueError, KeyError):
                        continue
                self.send_json(dict(cases=cases, decisions=decisions))
                return
            group, _, relative = route.partition("/")
            if group == "runs":
                run, _, artifact = relative.partition("/")
                if run and "/" not in run and run not in (".", "..") and artifact in ARTIFACTS:
                    self.download(OUTPUT, relative, inline=artifact in
                                  ("scenario_comparison.png", "milestone_delay_comparison.png")
                                  and urlsplit(self.path).query == "inline=1")
                    return
            if group == "checks" and "/" not in relative and relative.endswith(".json"):
                self.download(CHECK_OUTPUT, relative)
                return
            self.send_error(404)

        def download(self, root, relative, inline=False):
            path = (root / relative).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file():
                self.send_error(404)
                return
            filename = "-".join(path.relative_to(root.resolve()).parts[1:]) if root == OUTPUT else path.name
            self.send_bytes(path.read_bytes(), "image/png" if inline else "application/octet-stream",
                            filename=None if inline else filename)

        def do_POST(self):
            if not self.local_host() or self.headers.get("X-Schedule-App") != "local":
                self.send_error(403)
                return
            if self.path not in ("/api/run", "/api/check"):
                self.send_error(404)
                return
            acquired = self.server.operation.acquire(blocking=False)
            if not acquired:
                self.send_json({"message": "An operation is already running. Try again when it finishes."}, 409)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    raise ValueError("Missing or oversized request.")
                request = json.loads(self.rfile.read(size))
                source = str(request.get("instance", "")).strip().strip('"')
                if not source:
                    raise ValueError("Choose an instance folder.")
                instance = Path(source)
                if self.path == "/api/run":
                    settings = Settings(**request["settings"])
                    report = run_experiment(instance, settings, method=request.get("method"))
                    folder = Path(report["output_dir"])
                    report["downloads"] = {
                        name: f"/runs/{quote(folder.name, safe='')}/{name}" for name in ARTIFACTS
                        if (folder / name).is_file() and not name.endswith("/decision.json")
                    }
                else:
                    decision = str(request.get("decision", "")).strip().strip('"')
                    if not decision:
                        raise ValueError("Choose a decision JSON file.")
                    instance = instance.resolve()
                    if CHECK_OUTPUT.resolve().is_relative_to(instance):
                        raise ValueError("The report folder must be outside the input instance.")
                    report, _ = check_nominal(instance, Path(decision).resolve())
                    CHECK_OUTPUT.mkdir(exist_ok=True)
                    path = CHECK_OUTPUT / f"browser_{uuid4().hex}.json"
                    with path.open("x", encoding="utf-8") as stream:
                        json.dump(report, stream, indent=2, allow_nan=False)
                    report.update(downloads={"Check report (.json)": f"/checks/{path.name}"},
                                  output_dir=str(path))
                self.send_json(report)
            except (ValueError, TypeError, AttributeError, KeyError, OSError, RuntimeError) as error:
                self.send_json({"message": str(error)}, 400)
            finally:
                self.server.operation.release()


    def main():
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--port", default=8765, type=int)
        parser.add_argument("--no-browser", action="store_true")
        args = parser.parse_args()
        with ThreadingHTTPServer(("127.0.0.1", args.port), BrowserHandler) as server:
            server.operation = threading.Lock()
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"Open {url} in your browser. Press Ctrl+C to stop.", flush=True)
            if not args.no_browser:
                threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass

    if __name__ == "__main__" and not mo.running_in_notebook():
        main()


@app.cell(hide_code=True)
def browser_overview(DATA, INPUTS, mo):
    _cases = sorted(_folder.name for _folder in DATA.iterdir()
                    if _folder.is_dir() and all((_folder / _name).is_file() for _name in INPUTS))
    mo.vstack([
        mo.md("# Scheduler and checker browser server\n"
              "Start the local server in a separate terminal with "
              "`pixi run --locked browser`, then [open Project Schedule Lab](http://127.0.0.1:8765/)."),
        mo.ui.table([{"Instance folder": _name} for _name in _cases]),
    ])
    return


if __name__ == "__main__":
    app.run()
