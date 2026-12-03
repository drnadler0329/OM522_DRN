"""Automated scheduling, validation, and replanning checks."""

import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import marimo as mo

    import csv
    import json
    from pathlib import Path
    import shutil
    import tempfile
    from types import SimpleNamespace
    import unittest
    from unittest.mock import patch

    from final_schedule_experiment import (
        DATA, POLICIES, Settings, check_nominal, execute_fixed, execution_order, run_experiment,
    )
    from grading_workflow import held_out
    from schedule_replanning import execute_replanning, revise
    from simulated_annealing import scheduling_core


    class ScheduleTests(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            cls.core = SimpleNamespace(**scheduling_core.run()[1])

        def test_hand_checkable(self):
            folder = DATA / "hand_checkable"
            tasks, capacities = self.core.load_instance(folder)
            times, _, _ = self.core.cpm(tasks)
            plan, _ = self.core.build_schedule(tasks, capacities, {t: times[t]["LS"] for t in tasks})
            worked = DATA / "worked-example"
            expected = json.loads((worked / "solution.json").read_text(encoding="utf-8"))
            self.assertEqual(self.core.decision_from_schedule(plan), expected)
            with tempfile.TemporaryDirectory() as folder_out:
                decision = Path(folder_out) / "decision.json"
                self.core.write_json(decision, expected)
                report, code = check_nominal(folder, decision)
            self.assertEqual(code, 0, report)
            metrics = json.loads((worked / "metrics.json").read_text(encoding="utf-8"))
            for measure, value in metrics.items():
                self.assertEqual(report["metrics"][measure], value)

        def test_malformed_file_names_column(self):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                source = root / "copy"
                shutil.copytree(DATA / "hand_checkable", source)
                path = source / "activities.csv"
                rows = path.read_text(encoding="utf-8").splitlines()
                path.write_text("\n".join(",".join(row.split(",")[1:]) for row in rows), encoding="utf-8")
                output = root / "output"
                self.assertNotEqual(held_out(source, output), 0)
                self.assertFalse((output / "decision.json").exists())
                report = json.loads((output / "summary.json").read_text())
                self.assertIn("activities.csv", report["message"])
                self.assertIn("activity_id", report["message"])

        def test_held_out_command_accepts_revised_input_without_locked_start(self):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                instance = root / "new_instance"
                shutil.copytree(DATA / "hand_checkable", instance)
                activities = instance / "activities.csv"
                with activities.open(newline="", encoding="utf-8-sig") as stream:
                    reader = csv.DictReader(stream)
                    fields = [field for field in reader.fieldnames if field != "locked_start"]
                    rows = list(reader)
                with activities.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(rows)
                output = root / "grading"
                self.assertEqual(held_out(instance, output), 0)
                decision = json.loads((output / "decision.json").read_text())
                self.assertEqual(len(decision["schedule"]), 6)
                report = json.loads((output / "check_report.json").read_text())
                self.assertTrue(report["feasible"])
                self.assertEqual(report["metrics"]["makespan"], 15)

        def test_nominal_only_exports_only_selected_method(self):
            with tempfile.TemporaryDirectory() as folder:
                report = run_experiment(DATA / "hand_checkable", Settings(iterations=5),
                                        Path(folder), method="baseline")
                self.assertEqual(report["status"], "complete", report.get("message"))
                self.assertEqual(set(report["nominal"]), {"baseline"})
                run = Path(report["output_dir"])
                self.assertTrue((run / "baseline.json").is_file())
                self.assertFalse((run / "annealing.json").exists())
                self.assertFalse((run / "scenario_inputs.csv").exists())
                checked = json.loads((run / "baseline" / "check_report.json").read_text())
                usage = report["nominal"]["baseline"]["resource_usage"]
                self.assertEqual({name: max(units for _, units in data["points"])
                                  for name, data in usage.items()}, checked["resource_peaks"])
                for data in usage.values():
                    self.assertEqual(data["points"][-1], [15, 0])

        def test_infeasible_is_zero_exit_and_has_evidence(self):
            with tempfile.TemporaryDirectory() as folder:
                output = Path(folder) / "held_out"
                self.assertEqual(held_out(DATA / "edge_case", output), 0)
                self.assertFalse((output / "decision.json").exists())
                report = json.loads((output / "summary.json").read_text())
                self.assertEqual(report["status"], "infeasible")
                self.assertEqual(report["message"], "no feasible decision found")
                self.assertIn("capacity", report["evidence"])
                experiment = run_experiment(DATA / "edge_case", Settings(), Path(folder) / "experiment")
                self.assertEqual(experiment["status"], "infeasible")

        def test_resource_handoff_with_fractional_finish(self):
            tasks = {name: dict(duration=duration, requirements={"CREW": 1}, predecessors=set())
                     for name, duration in (("A", 1.25), ("B", 0.50))}
            self.assertEqual(execute_fixed(["A", "B"], tasks, {"CREW": 1}),
                             {"A": (0, 1.25), "B": (1.25, 1.75)})

        def test_replan_uses_identical_information_for_identical_observed_history(self):
            nominal, capacities = self.core.load_instance(DATA / "hand_checkable")
            result = self.core.solve(nominal, capacities, iterations=10)
            order = execution_order(result["schedule"])
            first = order[0]
            observed = []

            def observe(*args):
                order_after = revise(*args)
                _, _, _, pending, running, instant, *_ = args
                observed.append((list(pending), dict(running), instant, order_after))
                return order_after

            with patch("schedule_replanning.revise", side_effect=observe):
                for factor in (1.1, 1.2):
                    realized = {task: dict(data, duration=data["duration"] *
                                           (1.25 if task == first else factor if task == order[-1] else 1))
                                for task, data in nominal.items()}
                    schedule, instant, _ = execute_replanning(self.core, order, nominal, realized,
                                                             capacities, 0.25, 522, 10)
                    self.assertIsNotNone(instant)
                    self.core.validate_schedule(realized, capacities, schedule)
            self.assertEqual(len(observed), 2)
            self.assertEqual(observed[0], observed[1])

        def test_execution_order_is_unchanged_without_overruns(self):
            nominal, capacities = self.core.load_instance(DATA / "development_small")
            result = self.core.solve(nominal, capacities, iterations=10)
            order = execution_order(result["schedule"])
            fixed = execute_fixed(order, nominal, capacities)
            replanned, instant, _ = execute_replanning(self.core, order, nominal, nominal,
                                                       capacities, 0, 522, 10)
            self.assertIsNone(instant)
            self.assertEqual(replanned, fixed)

        def test_saved_inputs_pair_all_policies_and_generate_plot(self):
            with tempfile.TemporaryDirectory() as folder:
                report = run_experiment(DATA / "hand_checkable", Settings(scenarios=30, iterations=20),
                                        Path(folder))
                self.assertEqual(report["status"], "complete", report.get("message"))
                run = Path(report["output_dir"])
                with (run / "scenario_inputs.csv").open(newline="", encoding="utf-8") as stream:
                    inputs = {(row["scenario"], row["activity_id"]): float(row["realized_duration"])
                              for row in csv.DictReader(stream)}
                seen = set()
                with (run / "scenario_schedules.csv").open(newline="", encoding="utf-8") as stream:
                    for row in csv.DictReader(stream):
                        key = row["scenario"], row["activity_id"]
                        self.assertEqual(float(row["realized_duration"]), inputs[key])
                        seen.add((row["method"], *key))
                self.assertEqual(seen, {(policy, *key) for policy in POLICIES for key in inputs})
                self.assertEqual(report["scenario_schedules_checked"], 30 * len(POLICIES))
                self.assertTrue((run / "scenario_comparison.png").read_bytes().startswith(b"\x89PNG"))
                self.assertTrue((run / "milestone_delay_comparison.png").read_bytes().startswith(b"\x89PNG"))
                self.assertTrue(all(not row["scenarios_with_violations"] for row in report["risk"].values()))

    if __name__ == "__main__" and not mo.running_in_notebook():
        unittest.main()


@app.cell(hide_code=True)
def test_controls(mo):
    test_button = mo.ui.run_button(label="Run automated tests")
    mo.vstack([mo.md("# Schedule validation tests"), test_button])
    return (test_button,)


@app.cell(hide_code=True)
def test_results(Path, mo, test_button):
    import subprocess
    import sys

    mo.stop(not test_button.value)
    _root = Path(mo.notebook_dir() or Path.cwd())
    if _root.name == "tests":
        _root = _root.parent
    with mo.status.spinner(title="Running the test suite"):
        _result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=_root, capture_output=True, encoding="utf-8",
        )
    mo.vstack([mo.md(f"**Exit code** {_result.returncode}"), mo.plain(_result.stderr + _result.stdout)])
    return


if __name__ == "__main__":
    app.run()
