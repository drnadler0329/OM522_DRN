# OM 522 Option 4 — Resource-constrained project scheduling

A project manager uses this tool to choose when to start each activity on a project with shared crews and equipment. The tool compares the published CPM latest-start rule with simulated annealing, checks both schedules, and uses a stress test to inform the recommendation. The planning horizon is the full project. For the stress test, we assume independent activity-duration variation and keep the rest of the instance fixed.

## Install and run

Run these commands from the folder containing `pixi.toml`, using PowerShell on Windows or Terminal on macOS or Linux. Install Pixi first. The submitted lockfile supports Windows x64, Linux x64, Apple silicon Macs, and Intel Macs.

```text
pixi install --locked
pixi run --locked browser
```

The second command starts the Scheduler and Checker. If no tab opens, visit [Project Schedule Lab](http://127.0.0.1:8765/). Keep the terminal open while using the app and press **Ctrl+C** to stop it. Choose a supplied instance or enter the path to a fresh copy. To export a plan and check it, select its saved decision in the **Checker** tab. The app saves runs under `final_schedule_runs/` and checker reports under `schedule_check_runs/`.

### Optional Marimo views

Open any file listed below with `pixi run --locked marimo edit PATH`. Use `marimo run` for the read-only view.

| Path | View |
|---|---|
| `critical_path_method.py` | CPM baseline |
| `simulated_annealing.py` | Simulated annealing |
| `check_decision.py` | Independent decision checker |
| `final_schedule_experiment.py` | Paired stress test |
| `schedule_replanning.py` | Optional replanning demonstration |
| `grading_workflow.py` | Held-out solve and reproduction commands |
| `schedule_browser.py` | Browser launch instructions and available cases |
| `tests/test_schedule.py` | Automated tests |

## Grading commands

The commands below run from the repository root. The grading commands include --locked so Pixi uses the dependency versions recorded in the submitted pixi.lock. If pixi.toml and pixi.lock are out of sync, Pixi stops and reports the mismatch. This runs the project with the same dependency versions tested.

| Purpose | Command |
|---|---|
| Install the submitted environment | `pixi install --locked` |
| Run the automated tests | `pixi run --locked test` |
| Regenerate the deterministic comparison and both stress-test plots | `pixi run --locked reproduce grading_reproduction` |
| Solve the instructor's held-out instance using the researched method | `pixi run --locked solve INPUT_DIR OUTPUT_DIR` |
| Independently check the exported decision | `pixi run --locked python -B check_decision.py --input-dir INPUT_DIR --decision OUTPUT_DIR/decision.json` |

Replace `INPUT_DIR` and `OUTPUT_DIR` with actual paths and quote paths that contain spaces. Use a fresh output directory for the solve command. The reproduction command requires a directory that does not yet exist. The submitted reference results are under [reproduced_results](reproduced_results).

The held-out command runs **simulated annealing** and writes a checked `decision.json` and a `summary.json`. Its defaults are seed 522 and 3,000 attempted moves. The search has a 120-second safety cap, and the grading wrapper applies a 300-second budget across scheduling and independent checking. Malformed input names the offending file and column where applicable, exits nonzero, and leaves no decision. Valid input with no feasible schedule reports “no feasible decision found,” exits zero, and leaves no decision.

Example using the supplied hand-checkable instance:

```text
pixi run --locked solve option_04_resource_constrained_project_scheduling/hand_checkable grading_output/hand_checkable
pixi run --locked python -B check_decision.py --input-dir option_04_resource_constrained_project_scheduling/hand_checkable --decision grading_output/hand_checkable/decision.json
```

### Input and output

Each instance contains `activities.csv`, `precedence.csv`, `resource_requirements.csv`, and `resource_capacities.csv`. Revised activity files omit `locked_start`. The readers also accept older files where that column is blank. See the [Option 4 brief](option_04_resource_constrained_project_scheduling/option-4-brief.pdf) and [data dictionary](option_04_resource_constrained_project_scheduling/DATA_DICTIONARY.md).

The deterministic decision schema is a `schedule` array with `activity_id`, `start`, and `completion` for each activity. The browser saves each method's canonical `decision.json` and a named copy, `baseline.json` or `annealing.json`. Pass the same input instance to the independent checker so it can recompute feasibility and measures from the source files and the decision.

## Scheduling methods

### Published rule to beat

The first method is the CPM latest-start rule from the Option 4 brief.

1. Use a precedence-only forward pass to compute earliest starts and finishes. The largest earliest finish is the CPM lower bound.
2. Work backward from that bound to compute latest starts. For an activity with successors, its latest finish is the smallest latest start among those successors.
3. From the activities whose predecessors have been placed, select the one with the smallest CPM latest start. Break ties by activity ID.
4. Insert the activity at the earliest start that satisfies precedence and resource capacity throughout its duration. Repeat until the activity list is scheduled or the instance is found infeasible.

The method is deterministic. Its priority rule can leave improvement opportunities when several activities compete for resources.

### Simulated annealing

The researched method starts from the CPM priority list. Its search represents a schedule as a precedence-feasible activity order, tries swaps and insertions, and decodes each valid order into a resource-feasible schedule. It sometimes accepts a worse current schedule according to a geometrically decreasing temperature and retains the best schedule found. It ranks schedules by project completion, then weighted milestone delay, then the number of late milestones. The search stops at the move limit or safety cap. It can tie the baseline and provides no optimality certificate.

A serial schedule generator fits this problem because it turns an activity order into a feasible allocation of shared crews and equipment. Annealing explores several such orders and can move past local improvements. [Kolisch on serial scheduling](https://doi.org/10.1016/0377-2217(95)00357-6) · [Hartmann and Kolisch on resource-constrained scheduling heuristics](https://doi.org/10.1016/S0377-2217(99)00485-3) · [Kirkpatrick, Gelatt, and Vecchi on simulated annealing](https://doi.org/10.1126/science.220.4598.671)

## Deterministic comparison

Both methods passed the independent checker on all four cases below. The table uses annealing's default seed, 522. Completion is in working days, delay is in priority-weighted working days, and planning time is in seconds.

| Instance | CPM completion | Annealing completion | CPM weighted delay | Annealing weighted delay | CPM time | Annealing time |
|---|---:|---:|---:|---:|---:|---:|
| Hand-checkable | 15 | 15 | 0 | 0 | <0.001 | 0.035 |
| Small | 43 | 43 | 0 | 0 | <0.001 | 0.356 |
| Medium | 191 | 174 | 153 | 0 | 0.002 | 6.314 |
| Large | 458 | 443 | 590 | 270 | 0.055 | 16.993 |

The methods tied on the two smaller instances. Annealing improved completion and milestone delay on the medium and large instances at the cost of longer computation. The run used Windows x64 on an Intel machine recorded in the environment file. Planning times exclude input loading, decision writing, and standalone checking. The annealing search cap was 120 seconds. The optional five-seed comparison remains available in the individual runs and summary files. [Individual runs](reproduced_results/deterministic_runs.csv) · [Summary](reproduced_results/deterministic_summary.csv) · [Environment](reproduced_results/run_environment.json)

## Required fixed-plan stress test

The experiment uses the **medium development instance**. Before either method runs, the program uses seed **522** to save **30 scenarios**. In each scenario it independently multiplies each planned duration by a factor drawn uniformly between **0.75 and 1.25**. The two methods face the same saved durations scenario by scenario. [Scenario inputs](reproduced_results/uncertainty/scenario_inputs.csv)

For each method, the fixed execution rule sorts activities by planned start and breaks ties by activity ID. It starts each activity as early as real predecessor completions and resource availability permit, subject to the start of the preceding activity in that order. Actual starts can move as durations change, while the order stays fixed.

| Fixed plan | Mean completion | P90 completion | Mean weighted delay | P90 weighted delay | Hard-constraint violations |
|---|---:|---:|---:|---:|---:|
| CPM | 191.05 | 197.02 | 153.15 | 171.05 | 0 of 30 |
| Simulated annealing | 175.81 | 180.53 | 0.00 | 0.00 | 0 of 30 |

Each mean and 90th percentile is across that plan's 30 scenarios. Compared with their nominal schedules, mean completion rose by 0.05 days for fixed CPM and 1.81 days for fixed annealing. [Per-scenario results](reproduced_results/uncertainty/scenario_metrics.csv) · [Completion plot](reproduced_results/uncertainty/scenario_comparison.png) · [Weighted milestone delay plot](reproduced_results/uncertainty/milestone_delay_comparison.png) · [Full summary](reproduced_results/uncertainty/summary.json)

### Recommendation

For the medium-case conditions tested, the project manager should use the **fixed simulated annealing plan**. It saved **15.24 working days on average** against fixed CPM across the 30 paired scenarios and reduced weighted milestone delay to zero. The tradeoff is extra planning time. Reassess the recommendation if activity durations move outside the tested range, delays become correlated, or resource capacity changes.

### Optional replanning analysis

Both methods can make one revision at the first observed duration overrun if any activity remains unstarted. Running and completed work stays frozen, and the revision estimates remaining durations from observations and nominal inputs. The optional start-shift measure counts activities whose observed start moves by more than one working day from the plan. In the medium stress test, CPM replanning tied fixed CPM and annealing replanning took 12.40 more days on average than fixed annealing. The two optional policies use the same scenarios and appear in the detailed outputs and plots.

## Verification and AI disclosure

OpenAI Codex assisted with the browser interface, scenario generation, fixed-plan replay, optional replanning, grading commands, and automated tests. The independent checker recomputes feasibility and measures directly from the input and exported decision. Run `pixi run --locked test` to verify the required worked-example match, infeasible edge-case response, and rejection of a missing required column. Additional tests cover revised files without `locked_start`, fractional resource handoffs, scenario pairing, and replanning with only observed information.

## Final video and submission

Submit the **repository link** and **unlisted YouTube video link** through Blackboard. The video must be viewable without requesting access, stay available through grading, and run at most **15 minutes**. For a private repository, grant GitHub user `nkfreeman` access.

- Show the app running on a fresh copy of a supplied instance, both methods and their exported decisions, and the independent checker.
- Present the deterministic comparison and fixed-plan stress-test results. Explain the recommendation and one limitation that could change it.
- Each member walks through one coding-agent-drafted component, identifies one thing that was wrong or unclear in the draft, and explains how the team checked it.

Submit the peer evaluation separately if working on a team. Each student also submits the required reviews of the other teams' final videos.
