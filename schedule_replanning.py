"""Event-driven execution with a single revision at the first observed overrun."""

import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium")


with app.setup(hide_code=True):
    import marimo as mo


    def revise(core, nominal, capacities, pending, running, now, spread, seed, iterations,
               method="annealing"):
        """Optimize remaining work with only elapsed time for unfinished activities."""
        remaining = set(pending) | running.keys()
        tasks = {}
        frozen = {}
        for task in sorted(remaining):
            data = nominal[task]
            duration = data["duration"]
            if task in running:
                elapsed = now - running[task]
                upper = duration * (1 + spread)
                lower = max(elapsed, duration * (1 - spread))
                duration = max(1e-8, (lower + upper) / 2 - elapsed)
                frozen[task] = (0, duration)
            due = data["due"]
            tasks[task] = dict(data, duration=duration,
                               due=None if due is None else due - now,
                               predecessors=data["predecessors"] & remaining,
                               successors=data["successors"] & remaining)
        if method == "baseline":
            times, _, _ = core.cpm(tasks)
            schedule, _ = core.build_schedule(tasks, capacities, {t: times[t]["LS"] for t in tasks},
                                              frozen=frozen)
        else:
            schedule = core.solve(tasks, capacities, iterations=iterations, seed=seed,
                                  frozen=frozen)["schedule"]
        return sorted(pending, key=lambda task: (schedule[task][0], task))


    def execute_replanning(core, order, nominal, realized, capacities, spread, seed, iterations,
                           method="annealing"):
        """Simulate reveals at completion and keep every started activity frozen."""
        pending = list(order)
        finished = {}
        running = {}
        starts = {}
        now = 0.0
        revision_time = None
        trigger_activity = None
        while pending or running:
            completed = sorted(task for task, finish in running.items() if finish <= now)
            for task in completed:
                finished[task] = (starts[task], running.pop(task))
            overruns = [task for task in completed
                        if finished[task][1] - starts[task] > nominal[task]["duration"] + 1e-8]
            if pending and overruns and revision_time is None:
                # Only running task identities and observed starts cross this boundary.
                observed_starts = {task: starts[task] for task in running}
                pending = revise(core, nominal, capacities, pending, observed_starts, now,
                                 spread, seed, iterations, method)
                revision_time, trigger_activity = now, overruns[0]

            usage = {resource: sum(nominal[t]["requirements"][resource] for t in running)
                     for resource in capacities}
            while pending:
                task = pending[0]
                data = nominal[task]
                demands = data["requirements"]
                if not data["predecessors"].issubset(finished) or any(
                    usage[resource] + demands[resource] > capacity
                    for resource, capacity in capacities.items()
                ):
                    break
                pending.pop(0)
                starts[task] = now
                running[task] = now + realized[task]["duration"]
                for resource in capacities:
                    usage[resource] += demands[resource]
            if running:
                now = min(running.values())
            elif pending:
                raise RuntimeError("Replanning execution could not start the next activity.")
        return finished, revision_time, trigger_activity


@app.cell(hide_code=True)
def replanning_controls(mo):
    replay_form = mo.ui.dictionary({
        "variation": mo.ui.number(start=1, stop=50, value=25, label="Duration increase (%)"),
        "method": mo.ui.dropdown(["baseline", "annealing"], value="annealing", label="Method"),
    }).form(submit_button_label="Compare orders")
    mo.vstack([
        mo.md("# Replanning demonstration\n"
              "Run one illustrative hand-checkable scenario with every duration increased "
              "by the selected percentage. Use the final experiment for independent random draws."),
        replay_form,
    ])
    return (replay_form,)


@app.cell(hide_code=True)
def replanning_result(execute_replanning, mo, replay_form):
    from types import SimpleNamespace
    from final_schedule_experiment import DATA, execute_fixed, execution_order
    from simulated_annealing import scheduling_core

    mo.stop(replay_form.value is None)
    _core = SimpleNamespace(**scheduling_core.run()[1])
    _nominal, _capacities = _core.load_instance(DATA / "hand_checkable")
    _spread = replay_form.value["variation"] / 100
    _realized = {_task: dict(_entry, duration=_entry["duration"] * (1 + _spread))
                 for _task, _entry in _nominal.items()}
    _method = replay_form.value["method"]
    if _method == "annealing":
        _plan = _core.solve(_nominal, _capacities)["schedule"]
    else:
        _times, _, _ = _core.cpm(_nominal)
        _plan, _ = _core.build_schedule(
            _nominal, _capacities, {_task: _times[_task]["LS"] for _task in _nominal})
    _order = execution_order(_plan)
    _fixed = execute_fixed(_order, _realized, _capacities)
    _revised, _revision, _trigger = execute_replanning(
        _core, _order, _nominal, _realized, _capacities, _spread, 522, 30, _method)
    mo.vstack([
        mo.md(f"**Revision**  \nDay {_revision:g} after {_trigger} finished." if _revision is not None
              else "The revision trigger did not fire."),
        mo.ui.table([{"Activity": _task, "Fixed start": _fixed[_task][0],
                      "Replanned start": _revised[_task][0], "Replanned finish": _revised[_task][1]}
                     for _task in sorted(_nominal)]),
    ])
    return


if __name__ == "__main__":
    app.run()
