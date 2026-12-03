"""Run the held-out solver or regenerate the final comparisons."""

import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import marimo as mo

    import argparse
    import csv
    from datetime import datetime, timezone
    import json
    from pathlib import Path
    import platform
    import shutil
    import subprocess
    import sys
    from tempfile import TemporaryDirectory
    import time
    from types import SimpleNamespace

    from final_schedule_experiment import DATA, ROOT, Settings, check_nominal, run_experiment
    from simulated_annealing import scheduling_core


    CASES = ("hand_checkable", "development_small", "development_medium", "development_large")
    SEEDS = (522, 523, 524, 525, 526)
    LIMIT_SECONDS = 300
    COMPARISON_MEASURES = ("makespan", "weighted_milestone_delay", "late_milestones",
                           "cpm_duration", "cpm_gap", "activities_completed",
                           "schedule_seconds", "checker_seconds")


    def write_json(path, data):
        path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


    def held_out(instance, output):
        """Stage one annealed decision, independently verify it, then publish it."""
        started = time.monotonic()
        instance, output = instance.resolve(), output.resolve()
        if output.is_relative_to(instance) or (output / "decision.json").exists():
            raise ValueError("Choose an output directory outside the input instance without an existing decision.json.")
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output) as temporary:
            staging = Path(temporary)
            python = [sys.executable, "-B", "-X", "utf8"]
            try:
                solver = subprocess.run(
                    [*python, str(ROOT / "simulated_annealing.py"), "--input-dir", str(instance),
                     "--output-dir", str(staging)],
                    capture_output=True, encoding="utf-8", timeout=LIMIT_SECONDS - (time.monotonic() - started))
                summary_path = staging / "summary.json"
                if not summary_path.is_file():
                    raise RuntimeError(solver.stderr.strip() or "The solver produced no run summary.")
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                if summary["status"] == "feasible":
                    if solver.returncode:
                        raise RuntimeError(solver.stderr.strip() or "The solver reported an execution failure.")
                    checker = subprocess.run(
                        [*python, str(ROOT / "check_decision.py"), "--input-dir", str(instance),
                         "--decision", str(staging / "decision.json"), "--json"],
                        capture_output=True, encoding="utf-8",
                        timeout=LIMIT_SECONDS - (time.monotonic() - started))
                    if checker.returncode:
                        raise RuntimeError(checker.stdout.strip() or checker.stderr.strip())
                    checked = json.loads(checker.stdout)
                    checked["decision_file"] = "decision.json"
                    write_json(output / "check_report.json", checked)
                    for filename in ("schedule.csv", "annealing_history.csv", "decision.json"):
                        shutil.copyfile(staging / filename, output / filename)
                code = 0 if summary["status"] in ("feasible", "infeasible") else 2
                if summary["status"] == "infeasible":
                    summary["message"] = "no feasible decision found"
            except subprocess.TimeoutExpired:
                summary, code = {"status": "no feasible decision found",
                                 "message": "Whole-command safety limit reached."}, 0
            except (RuntimeError, OSError, ValueError) as error:
                summary, code = {"status": "error", "message": str(error)}, 2
        summary.update(wall_limit_seconds=LIMIT_SECONDS, command_seconds=time.monotonic() - started)
        write_json(output / "summary.json", summary)
        print(json.dumps(summary, indent=2))
        return code


    def anonymize_report(report):
        """Remove machine-specific paths from archived evidence."""
        for field in ("input_dir", "decision_file", "output_dir"):
            if field not in report:
                continue
            path = Path(report[field])
            if field == "input_dir" and path.is_relative_to(ROOT):
                report[field] = path.relative_to(ROOT).as_posix()
            else:
                report[field] = path.name
        return report


    def reproduce(output):
        """Create a full comparison and one 30-scenario final experiment."""
        output = output.resolve()
        if output.is_relative_to(DATA.resolve()):
            raise ValueError("Choose a results directory outside the input data.")
        output.mkdir(parents=True, exist_ok=False)
        core = SimpleNamespace(**scheduling_core.run()[1])
        comparisons = []
        with TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            decision = temporary / "decision.json"
            for case in CASES:
                instance = DATA / case
                tasks, capacities = core.load_instance(instance)
                start = time.perf_counter()
                cpm, _, _ = core.cpm(tasks)
                baseline, _ = core.build_schedule(tasks, capacities, {t: cpm[t]["LS"] for t in tasks})
                baseline_seconds = time.perf_counter() - start
                for method, seed in [("baseline", None), *(("annealing", seed) for seed in SEEDS)]:
                    if method == "baseline":
                        plan, seconds, stop = baseline, baseline_seconds, "construction_complete"
                    else:
                        result = core.solve(tasks, capacities, seed=seed)
                        plan, seconds, stop = result["schedule"], result["search_seconds"], result["stop_reason"]
                    core.write_json(decision, core.decision_from_schedule(plan))
                    checked, code = check_nominal(instance, decision)
                    if code:
                        raise RuntimeError(f"{case} {method} failed checking: {checked['errors']}")
                    comparisons.append(dict(case=case, method=method, seed=seed,
                                            feasible=checked["feasible"], stop=stop,
                                            schedule_seconds=seconds, checker_seconds=checked["checker_seconds"],
                                            **{key: checked["metrics"][key] for key in COMPARISON_MEASURES[:-2]}))
                    print(f"{case} {method} seed {seed}: {checked['metrics']['makespan']} days", flush=True)
            import statistics

            aggregates = []
            for case in CASES:
                for method in ("baseline", "annealing"):
                    group = [row for row in comparisons if row["case"] == case and row["method"] == method]
                    for measure in COMPARISON_MEASURES:
                        values = [row[measure] for row in group]
                        aggregates.append(dict(case=case, method=method, measure=measure, runs=len(group),
                                               mean=statistics.mean(values), minimum=min(values), maximum=max(values)))
            for name, rows in (("deterministic_runs.csv", comparisons),
                               ("deterministic_summary.csv", aggregates)):
                with (output / name).open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
            case = "development_medium"
            experiment = run_experiment(DATA / case, Settings(scenarios=30),
                                        temporary / "experiment",
                                        lambda message: print(message, flush=True))
            if experiment["status"] != "complete":
                raise RuntimeError(experiment["message"])
            run = Path(experiment["output_dir"])
            saved = output / "uncertainty"
            shutil.copytree(run, saved)
            experiment["output_dir"] = "uncertainty"
            write_json(saved / "summary.json", anonymize_report(experiment))
            for method in ("baseline", "annealing"):
                path = saved / method / "check_report.json"
                write_json(path, anonymize_report(json.loads(path.read_text(encoding="utf-8"))))

        write_json(output / "run_environment.json", dict(
            generated_utc=datetime.now(timezone.utc).isoformat(), system=platform.system(),
            machine=platform.machine(), processor=platform.processor() or platform.machine(),
            python=platform.python_version(), environment="Pixi default (locked dependencies)",
            annealing_search_cap_seconds=120, annealing_iterations=3000, seeds=SEEDS,
            scheduling_time="Excludes input loading, decision writing, and independent checking.",
            checker_time="Reports the standalone checker's own elapsed time separately.",
            scenario_experiment_case=case, scenarios_per_policy=30))
        return 0


    def main():
        parser = argparse.ArgumentParser(description=__doc__)
        commands = parser.add_subparsers(dest="command", required=True)
        solve = commands.add_parser("solve")
        solve.add_argument("input_dir", type=Path)
        solve.add_argument("output_dir", type=Path)
        compare = commands.add_parser("reproduce")
        compare.add_argument("output_dir", type=Path)
        args = parser.parse_args()
        try:
            if args.command == "solve":
                return held_out(args.input_dir, args.output_dir)
            return reproduce(args.output_dir)
        except (ValueError, OSError, RuntimeError) as error:
            parser.exit(2, f"{error}\n")

    if __name__ == "__main__" and not mo.running_in_notebook():
        raise SystemExit(main())


@app.cell(hide_code=True)
def grading_controls(mo):
    grading_form = mo.ui.dictionary({
        "command": mo.ui.dropdown(["solve", "reproduce"], value="solve", label="Task"),
        "input": mo.ui.text(value="option_04_resource_constrained_project_scheduling/hand_checkable",
                            label="Instance folder (solve)"),
        "output": mo.ui.text(value="marimo_grading_output", label="New results folder"),
    }).form(submit_button_label="Run grading task")
    mo.vstack([mo.md("# Grading workflow"), grading_form])
    return (grading_form,)


@app.cell(hide_code=True)
def grading_result(ROOT, grading_form, mo, subprocess, sys):
    mo.stop(grading_form.value is None)
    _values = grading_form.value
    _command = [sys.executable, "-B", "-X", "utf8", str(ROOT / "grading_workflow.py"),
                _values["command"]]
    if _values["command"] == "solve":
        _command.append(_values["input"])
    _command.append(_values["output"])
    with mo.status.spinner(title="Running the grading workflow"):
        _run = subprocess.run(_command, cwd=ROOT, capture_output=True, encoding="utf-8")
    mo.vstack([mo.md(f"**Exit code** {_run.returncode}"), mo.plain(_run.stdout + _run.stderr)])
    return


if __name__ == "__main__":
    app.run()
