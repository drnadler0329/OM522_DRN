"""Generate, check, and stress-test Option 4 schedules."""

import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import marimo as mo

    import argparse
    from collections import defaultdict
    import csv
    from dataclasses import dataclass
    from datetime import datetime, timezone
    import json
    import math
    from pathlib import Path
    import random
    import statistics
    import subprocess
    import sys
    import time
    from types import SimpleNamespace
    from uuid import uuid4

    from simulated_annealing import scheduling_core
    from schedule_replanning import execute_replanning


    ROOT = Path(__file__).resolve().parent
    DATA = ROOT / "option_04_resource_constrained_project_scheduling"
    OUTPUT = ROOT / "final_schedule_runs"
    CASES = ("hand_checkable", "development_small", "development_medium",
             "development_large", "edge_case")
    METHODS = ("baseline", "annealing")
    REPLANNED = {"baseline_replanning": "baseline", "replanning": "annealing"}
    POLICIES = (*METHODS, *REPLANNED)
    MEASURES = ("makespan", "weighted_milestone_delay", "late_milestones", "cpm_gap")
    DEFAULT_SCENARIOS = 30


    @dataclass(frozen=True)
    class Settings:
        scenarios: int = DEFAULT_SCENARIOS
        spread: float = 0.25
        seed: int = 522
        iterations: int = 3000
        deadline: float | None = None
        stability_threshold: float = 1.0
        replan_iterations: int = 30

        def __post_init__(self):
            counts = (self.scenarios, self.iterations, self.replan_iterations)
            if any(type(count) is not int or count < 1 for count in counts):
                raise ValueError("Scenario and iteration counts must each be at least 1.")
            if not 0 <= self.spread < 1:
                raise ValueError("Duration variation must be at least 0% and less than 100%.")
            for label, value in (("Project deadline", self.deadline),
                                 ("Stability threshold", self.stability_threshold)):
                if value is not None and (not math.isfinite(value) or value < 0):
                    raise ValueError(f"{label} must be finite and nonnegative.")


    def execution_order(plan):
        """Apply planned-start order with the option brief's activity-ID tie break."""
        return sorted(plan, key=lambda task: (plan[task][0], task))


    def resource_usage(plan, tasks, capacities):
        """Return resource demand immediately after each planned start or finish."""
        usage = {}
        for resource, capacity in capacities.items():
            events = defaultdict(int, {0: 0})
            for task, (start, finish) in plan.items():
                demand = tasks[task]["requirements"][resource]
                events[start] += demand
                events[finish] -= demand
            units = 0
            points = []
            for day, change in sorted(events.items()):
                units += change
                points.append([day, units])
            usage[resource] = {"capacity": capacity, "points": points}
        return usage


    def execute_fixed(order, tasks, capacities):
        """Replay a fixed order using continuous times and full-duration capacity."""
        executed = {}
        previous_start = 0.0
        for task in order:
            data = tasks[task]
            start = max([previous_start] + [executed[p][1] for p in data["predecessors"]])
            active = [(finish, tasks[other]["requirements"])
                      for other, (_, finish) in executed.items() if finish > start]
            demand = data["requirements"]
            usage = {resource: demand[resource] + sum(needs[resource] for _, needs in active)
                     for resource in capacities}
            releases = defaultdict(list)
            for finish, needs in active:
                releases[finish].append(needs)
            # Every previously placed activity has already started by this point.
            # Usage can only drop, so the first feasible instant is a release event.
            for finish in sorted(releases):
                if all(usage[r] <= capacities[r] for r in capacities):
                    break
                for needs in releases[finish]:
                    for resource in capacities:
                        usage[resource] -= needs[resource]
                start = finish
            executed[task] = (start, start + data["duration"])
            previous_start = start
        return executed


    def distribution(values):
        ordered = sorted(values)
        return dict(mean=statistics.mean(values), median=statistics.median(values),
                    p90=ordered[math.ceil(0.9 * len(ordered)) - 1],
                    minimum=ordered[0], maximum=ordered[-1])


    def save_scenarios(core, path, tasks, settings):
        rng = random.Random(f"duration scenarios:{settings.seed}")
        core.write_csv(path, (
            dict(scenario=number, activity_id=task,
                 realized_duration=tasks[task]["duration"] * rng.uniform(1 - settings.spread, 1 + settings.spread))
            for number in range(1, settings.scenarios + 1) for task in sorted(tasks)
        ), ["scenario", "activity_id", "realized_duration"])


    def read_scenarios(path, tasks, count):
        scenarios = {number: {} for number in range(1, count + 1)}
        with path.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                number, task = int(row["scenario"]), row["activity_id"]
                duration = float(row["realized_duration"])
                if task in scenarios[number] or not math.isfinite(duration) or duration <= 0:
                    raise ValueError(f"Invalid realized duration entry for scenario {number}, activity {task}.")
                scenarios[number][task] = duration
        for number, durations in scenarios.items():
            if durations.keys() != tasks.keys():
                raise ValueError(f"Scenario {number} does not contain every activity.")
            yield number, {task: dict(tasks[task], duration=duration)
                           for task, duration in durations.items()}


    def plot_scenarios(path, groups, measure, ylabel):
        from matplotlib.figure import Figure

        figure = Figure(figsize=(10, 4.5), layout="constrained")
        axes = figure.subplots()
        for policy, label, color, style in (
            ("baseline", "CPM fixed plan", "#335f9a", "-"),
            ("annealing", "Annealing fixed plan", "#b95926", "-"),
            ("baseline_replanning", "CPM with replanning", "#7656a0", "--"),
            ("replanning", "Annealing with replanning", "#08796b", "--"),
        ):
            rows = groups[policy]
            axes.plot([row["scenario"] for row in rows], [row[measure] for row in rows],
                      label=label, color=color, linestyle=style, linewidth=1.2)
        axes.set(xlabel="Paired scenario", ylabel=ylabel)
        axes.grid(alpha=0.22)
        axes.legend(loc="lower center", bbox_to_anchor=(0.5, 1.03), ncols=2)
        figure.savefig(path)


    def check_nominal(folder, decision):
        completed = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(ROOT / "check_decision.py"),
             "--input-dir", str(folder), "--decision", str(decision), "--json"],
            capture_output=True, encoding="utf-8", cwd=ROOT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not completed.stdout.strip():
            raise RuntimeError(completed.stderr.strip() or "The decision checker produced no report.")
        report = json.loads(completed.stdout)
        return report, completed.returncode


    def run_experiment(input_dir, settings, output_root=OUTPUT, progress=lambda message: None, method=None):
        if method is not None and method not in METHODS:
            raise ValueError("Choose the baseline, annealing, or both methods.")
        input_dir = Path(input_dir).resolve()
        output_root = Path(output_root).resolve()
        if output_root.is_relative_to(input_dir):
            raise ValueError("Choose a results folder outside the input instance.")
        output_root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = output_root / f"{stamp}_{input_dir.name}_{uuid4().hex[:8]}"
        destination.mkdir()
        summary = dict(input_dir=str(input_dir), settings=vars(settings),
                       status="running", output_dir=str(destination),
                       duration_model="Independent uniform factor from 1 - spread to 1 + spread",
                       execution_policy="Fixed plans execute in planned-start order, ties by activity ID",
                       replanning_policy=("Start from each method's plan; revise once, at the first observed "
                                          "duration overrun with work left to start. Freeze running and "
                                          "completed work; estimate unfinished durations from nominal "
                                          "durations and elapsed time. Dispatch using observed releases."),
                       capacity_model="Fixed crew and equipment capacities")
        summary_path = destination / "summary.json"

        def save_summary():
            temporary = destination / "summary.tmp"
            temporary.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n",
                                 encoding="utf-8")
            temporary.replace(summary_path)

        save_summary()
        started = time.perf_counter()
        try:
            core = SimpleNamespace(**scheduling_core.run()[1])
            progress("Reading and validating the instance…")
            tasks, capacities = core.load_instance(input_dir)
            core.ensure_possible(tasks, capacities)
            if method is None:
                scenario_path = destination / "scenario_inputs.csv"
                save_scenarios(core, scenario_path, tasks, settings)

            progress("Building the selected nominal schedule(s)…")
            clock = time.perf_counter()
            times, bound, critical_path = core.cpm(tasks)
            plans, runtimes = {}, {}
            if method in (None, "baseline"):
                plans["baseline"], _ = core.build_schedule(tasks, capacities, {t: times[t]["LS"] for t in tasks})
                runtimes["baseline"] = time.perf_counter() - clock
            if method in (None, "annealing"):
                search = core.solve(tasks, capacities, iterations=settings.iterations, seed=settings.seed)
                plans["annealing"], runtimes["annealing"] = search["schedule"], search["search_seconds"]
                summary["annealing_search"] = {key: search[key] for key in (
                    "iterations_requested", "iterations_completed", "stop_reason",
                    "accepted_moves", "accepted_worse_moves", "schedule_evaluations")}
                history = search["history"]
                if history:
                    core.write_csv(destination / "annealing_history.csv", history, list(history[0]))
            orders = {method: execution_order(plan) for method, plan in plans.items()}
            summary.update(critical_path=critical_path, nominal={})
            for name, plan in plans.items():
                method_folder = destination / name
                method_folder.mkdir()
                decision = method_folder / "decision.json"
                core.write_json(decision, core.decision_from_schedule(plan))
                report, code = check_nominal(input_dir, decision)
                core.write_json(method_folder / "check_report.json", report)
                if code:
                    raise RuntimeError(f"{name} failed the standalone checker: {report['errors']}")
                with (destination / f"{name}.json").open("xb") as export:
                    export.write(decision.read_bytes())
                summary["nominal"][name] = dict(
                    **report["metrics"], checker_seconds=report["checker_seconds"],
                    schedule_seconds=runtimes[name], execution_order=orders[name],
                    resource_usage=resource_usage(plan, tasks, capacities),
                )
                rows = [dict(activity_id=t, duration=tasks[t]["duration"], **times[t],
                             planned_start=plan[t][0], planned_finish=plan[t][1],
                             milestone_due=tasks[t]["due"], priority_weight=tasks[t]["weight"])
                        for t in orders[name]]
                core.write_csv(method_folder / "schedule.csv", rows, [
                    "activity_id", "duration", "ES", "EF", "LF", "LS", "slack", "critical",
                    "planned_start", "planned_finish", "milestone_due", "priority_weight"])

            if method is not None:
                summary.update(status="complete", mode=method, elapsed_seconds=time.perf_counter() - started)
                save_summary()
                return summary

            progress(f"Replaying {settings.scenarios:,} paired duration scenarios…")
            simulation_started = time.perf_counter()
            ids = sorted(tasks)
            scenario_metrics = []
            validation_seconds = 0.0

            def activity_rows():
                nonlocal validation_seconds
                for number, realized in read_scenarios(scenario_path, tasks, settings.scenarios):
                    _, scenario_bound, _ = core.cpm(realized)
                    for policy in POLICIES:
                        method = REPLANNED.get(policy, policy)
                        plan = plans[method]
                        revision_time = trigger_activity = None
                        if policy in REPLANNED:
                            schedule, revision_time, trigger_activity = execute_replanning(
                                core, orders[method], tasks, realized, capacities, settings.spread,
                                settings.seed, settings.replan_iterations, method)
                        else:
                            schedule = execute_fixed(orders[method], realized, capacities)
                        clock = time.perf_counter()
                        violation = None
                        try:
                            core.validate_schedule(realized, capacities, schedule)
                        except ValueError as error:
                            violation = str(error)
                        validation_seconds += time.perf_counter() - clock
                        metrics = core.metrics(realized, schedule, scenario_bound)
                        shifted = sum(abs(schedule[t][0] - plan[t][0]) >
                                      settings.stability_threshold + core.TOL for t in ids)
                        on_time = (None if settings.deadline is None else
                                   metrics["makespan"] <= settings.deadline + core.TOL)
                        scenario_metrics.append(dict(scenario=number, method=policy, **metrics,
                                                     starts_shifted=shifted, project_on_time=on_time,
                                                     revision_time=revision_time, trigger_activity=trigger_activity,
                                                     hard_constraint_violation=violation))
                        for task in orders[method]:
                            start, finish = schedule[task]
                            due = tasks[task]["due"]
                            yield dict(scenario=number, method=policy, activity_id=task,
                                       planned_start=plan[task][0], start=start, completion=finish,
                                       realized_duration=realized[task]["duration"],
                                       start_shift=start - plan[task][0], milestone_due=due,
                                       milestone_days_late=None if due is None else max(0, finish - due))
                    if number % max(1, settings.scenarios // 10) == 0:
                        progress(f"Replayed {number:,} of {settings.scenarios:,} paired scenarios…")

            core.write_csv(destination / "scenario_schedules.csv", activity_rows(), [
                "scenario", "method", "activity_id", "planned_start", "start", "completion",
                "realized_duration", "start_shift", "milestone_due", "milestone_days_late"])
            core.write_csv(destination / "scenario_metrics.csv", scenario_metrics, list(scenario_metrics[0]))
            groups = {policy: scenario_metrics[index::len(POLICIES)]
                      for index, policy in enumerate(POLICIES)}
            plot_scenarios(destination / "scenario_comparison.png", groups,
                           "makespan", "Project completion (working days)")
            plot_scenarios(destination / "milestone_delay_comparison.png", groups,
                           "weighted_milestone_delay", "Weighted milestone delay (priority-weighted days)")
            summary["risk"] = {}
            for method, rows in groups.items():
                summary["risk"][method] = {
                    **{key: distribution([row[key] for row in rows])
                       for key in (*MEASURES, "starts_shifted")},
                    "probability_any_late_milestone": statistics.mean(row["late_milestones"] > 0 for row in rows),
                    "probability_on_time": (None if settings.deadline is None else
                                            statistics.mean(row["project_on_time"] for row in rows)),
                    "scenarios": len(rows),
                    "scenarios_with_violations": sum(row["hard_constraint_violation"] is not None for row in rows),
                    "scenarios_replanned": sum(row["revision_time"] is not None for row in rows),
                }
            savings = [base["makespan"] - anneal["makespan"]
                       for base, anneal in zip(groups["baseline"], groups["annealing"], strict=True)]
            summary["paired_comparison"] = dict(
                baseline_minus_annealing_days=distribution(savings),
                probability_annealing_faster=statistics.mean(value > core.TOL for value in savings),
                probability_tie=statistics.mean(abs(value) <= core.TOL for value in savings),
            )
            summary["replanning_comparison"] = {}
            for policy, method in REPLANNED.items():
                recovery = [fixed["makespan"] - revised["makespan"] for fixed, revised in
                            zip(groups[method], groups[policy], strict=True)]
                summary["replanning_comparison"][method] = dict(
                    scenarios=settings.scenarios, days_recovered=distribution(recovery),
                    probability_replanning_faster=statistics.mean(value > core.TOL for value in recovery))
            summary["recommendation"] = min(METHODS, key=lambda method: tuple(
                summary["nominal"][method][key] for key in MEASURES[:3]))
            summary["recommendation_basis"] = (
                "Nominal makespan, then weighted milestone delay, then number of late milestones")
            eligible = [policy for policy in POLICIES
                        if not summary["risk"][policy]["scenarios_with_violations"]]
            if eligible:
                best = min(eligible, key=lambda policy: (summary["risk"][policy]["makespan"]["mean"],
                                                         summary["risk"][policy]["makespan"]["p90"],
                                                         summary["risk"][policy]["starts_shifted"]["mean"]))
                risk = summary["risk"]
                summary["policy_recommendation"] = dict(
                    decision_owner="Project manager", policy=best,
                    mean_days_saved_against_baseline=risk["baseline"]["makespan"]["mean"] - risk[best]["makespan"]["mean"],
                    p90_completion_days=risk[best]["makespan"]["p90"],
                    mean_starts_shifted=risk[best]["starts_shifted"]["mean"],
                    evidence_scenarios=settings.scenarios,
                    operating_conditions=f"Independent duration factors within ±{settings.spread:.1%}; fixed capacities",
                    review_trigger="Reassess if durations move outside the tested range, delays are correlated, or available crews or equipment change.")
            summary.update(status="complete", scenario_seconds=time.perf_counter() - simulation_started,
                           scenario_validation_seconds=validation_seconds,
                           scenario_schedules_checked=len(scenario_metrics))
        except Exception as error:
            status = ("infeasible" if type(error).__name__ == "InfeasibleError" else "error")
            summary.update(status=status, message=str(error))
        summary["elapsed_seconds"] = time.perf_counter() - started
        save_summary()
        return summary


    def main():
        parser = argparse.ArgumentParser(description=__doc__)
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--case", choices=CASES, default="development_small")
        source.add_argument("--input-dir", type=Path)
        parser.add_argument("--output-dir", type=Path, default=OUTPUT)
        parser.add_argument("--scenarios", type=int, default=DEFAULT_SCENARIOS)
        parser.add_argument("--spread", type=float, default=0.25, help="Duration half-range as a fraction")
        parser.add_argument("--seed", type=int, default=522)
        parser.add_argument("--iterations", type=int, default=3000)
        parser.add_argument("--deadline", type=float)
        parser.add_argument("--stability-threshold", type=float, default=1.0)
        parser.add_argument("--replan-iterations", type=int, default=30)
        parser.add_argument("--method", choices=METHODS, help="Run only the selected nominal method")
        args = parser.parse_args()
        try:
            settings = Settings(args.scenarios, args.spread, args.seed, args.iterations,
                                args.deadline, args.stability_threshold, args.replan_iterations)
            report = run_experiment(args.input_dir or DATA / args.case, settings,
                                    args.output_dir, lambda message: print(message, flush=True),
                                    method=args.method)
        except (ValueError, OSError) as error:
            parser.exit(2, f"{error}\n")
        print(json.dumps(report, indent=2))
        return 0 if report["status"] in ("complete", "infeasible") else 1

    if __name__ == "__main__" and not mo.running_in_notebook():
        raise SystemExit(main())


@app.cell(hide_code=True)
def experiment_controls(DATA, DEFAULT_SCENARIOS, mo):
    folders = sorted(
        folder.name for folder in DATA.iterdir() if (folder / "activities.csv").is_file()
    )
    experiment_form = mo.ui.dictionary({
        "case": mo.ui.dropdown(folders, value="development_small", label="Instance"),
        "scenarios": mo.ui.number(start=1, value=DEFAULT_SCENARIOS, label="Scenarios"),
        "seed": mo.ui.number(step=1, value=522, label="Seed"),
        "spread": mo.ui.number(start=0, stop=99, value=25, label="Duration variation (%)"),
    }).form(submit_button_label="Run experiment")
    mo.vstack([mo.md("# Final schedule experiment"), experiment_form])
    return (experiment_form,)


@app.cell(hide_code=True)
def experiment_result(DATA, Settings, experiment_form, mo, run_experiment):
    mo.stop(experiment_form.value is None)
    _values = experiment_form.value
    _settings = Settings(scenarios=_values["scenarios"], seed=_values["seed"],
                         spread=_values["spread"] / 100)
    with mo.status.spinner(title="Running paired scenarios"):
        _report = run_experiment(DATA / _values["case"], _settings)
    mo.stop(_report["status"] != "complete", mo.md(_report.get("message", _report["status"])))
    _metrics = [
        {"Policy": _policy, "Mean completion": _risk["makespan"]["mean"],
         "P90 completion": _risk["makespan"]["p90"],
         "Scenarios with violations": _risk["scenarios_with_violations"]}
        for _policy, _risk in _report["risk"].items()
    ]
    mo.vstack([mo.md("**Saved run**"), mo.plain(_report["output_dir"]), mo.ui.table(_metrics)])
    return


if __name__ == "__main__":
    app.run()
