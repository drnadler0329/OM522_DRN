The decision owner is the project manager responsible for scheduling activities on a project with limited resources. Each activity has a duration, crew/equipment requirements, and predecessors if applicable. Based on this information, the tool recommends a complete activity schedule so the manager can coordinate work, communicate milestone expectations, and allocate the available resources without scheduling more work than those resources can support.

For construction projects in the bid process, the preconstruction team creates an estimate for cost and duration of the project, which is evaluated by the owner. This tool can be run prior to groundbreaking when the preconstruction team has an idea of all of the activities required for job completion, and it can give a rough schedule for the entire project duration.

Larger activities, such as a pouring a concrete slab, can be broken down into smaller activities like layout, grading, forming, ironwork, and finishing. If there are multiple slabs needing to be poured and a crew for each of the sub-activities, the project manager can run the tool each week to determine which order the carpenters should work on forming for the pours or when the ironworkers should tie the rebar.

Activities on a construction project are always changing, so it can also be rerun whenever a new activity comes up or if the expected crew requirement changes.

The project manager can compare the baseline critical path method schedule with the simulated annealing schedule, and selects a feasible plan with the earliest completion. When completion times tie, weighted milestone delay and then the number of late milestones distinguish the plans. The manager also reviews milestone delays before authorizing the chosen plan.

Constraints every recommended schedule must satisfy
1. Every input activity is scheduled exactly once.
2. Each activity runs without interruption for its full input duration.
3. An activity starts only after all of its predecessors have completed.
4. The combined requirement of running activities never exceeds the available capacity of any resource, including crew and equipment.
5. Deterministic start times are nonnegative whole working days. A resource released by an activity finishing at a time can be reused by an activity starting at that same time.

Milestone due dates are targets, but not determinants of feasibility. Missing one increases the reported delay but does not by itself make a schedule infeasible. Locked starts, purchasing extra resources, alternative ways to perform an activity, and detailed staffing are not accounted for in the model.

The primary measure is project completion time, which is the largest completion time among all activities. The main secondary measure is weighted milestone delay. For each activity with a milestone due date, its days late is the maximum of zero and completion minus due date. That delay is multiplied by the activity's priority weight and summed across milestones. The weights are priority scores per day of delay, not monetary costs. The number of late milestones provides a second view of missed commitments.

These secondary measures reveal a practical tradeoff: assigning scarce resources to shorten the overall project may delay an important intermediate milestone. Assigning resources to a smaller predecessor before the final activity in an important milestone may reduce the total project duration, but it could also cause that milestone to finish late.

The reports also include the CPM duration, which is a lower bound calculated from durations and dependencies while ignoring resource limits. A resource- feasible schedule may take longer than CPM predicts. Scheduling computation time is reported separately from the independent checker's validation time.

Assumptions: Activity durations are fixed, Precedence relationships are fixed, Resource requirements are fixed, Resource capacities are fixed, Milestone dates and weights are fixed, Activities are not interrupted, Time is measured in working days.

On a real project, none of these things are actually fixed. The owner can change the requirements, more people can be hired, equipment can be bought, equipment breaks down, whether pauses work, unforeseen issues arise that affect other work, etc.

## Planned final experiment

The final experiment will relax the assumption that activity durations are known exactly. One possible design multiplies each activity's planned duration by an independent random factor within some probability distribution. This represents  durations that can be shorter or longer than planned. Realized durations, and therefore scenario execution times, may be fractional working days.

CPM latest start baseline

`critical_path_method.py` calculates early start, early finish, late start, late finish, and slack using CPM forward and backward passes. It then implements the option's exact rule to beat: select the eligible activity with the smallest CPM latest start, breaking ties by activity ID only, and place it at its earliest resource-feasible time. An eligible activity has all predecessors already placed in the schedule; its actual start still waits for their completions.

Simulated annealing

`simulated_annealing.py` starts from the exact baseline activity sequence and improves complete sequences using precedence-feasible swaps and insertions. Each candidate is converted to a resource-feasible schedule. The search sometimes accepts a worse current solution to explore other sequences, while retaining the best solution found. Defaults are 3,000 attempted moves, random seed 522, a 120-second search safety cap, and geometric cooling. The cap is checked between moves; loading, checking, and writing add overhead. Neither method guarantees an optimal schedule or a strict improvement on every instance.

Independent decision checking

`check_decision.py` is a separate program. It reads the original input CSVs and an exported `decision.json`, independently checks the required constraints, and recomputes the project measures. It does not import or run either scheduling method.

## Inputs and outputs

Each instance directory under
`option_04_resource_constrained_project_scheduling` contains these input CSVs:

- `activities.csv`: activity IDs, durations, optional milestone dates, priority
  weights, and the unused locked-start column.
- `precedence.csv`: predecessor relationships; repeated relationships add no
  additional requirement.
- `resource_requirements.csv`: resource units occupied by each activity.
- `resource_capacities.csv`: available units of each resource.

Each method writes a `decision.json` containing one `activity_id`, `start`, and `completion` per activity. Its output folder also holds a CSV and a JSON summary. Annealing additionally writes its search history. Reusing an output folder overwrites successful results, so use separate folders for methods, cases, and experiment runs.

Running the tool

```powershell
pixi run python critical_path_method.py --case development_medium --output-dir cpm_output/development_medium
pixi run python simulated_annealing.py --case development_medium --output-dir simulated_annealing_output/development_medium

pixi run python check_decision.py --case development_medium --decision cpm_output/development_medium/decision.json --report cpm_output/development_medium/check_report.json
pixi run python check_decision.py --case development_medium --decision simulated_annealing_output/development_medium/decision.json --report simulated_annealing_output/development_medium/check_report.json
```

The checker must receive the **same input case that generated the decision**.
It prints validation status and recomputed measures; `--report` saves a separate
JSON check report. Its validation time is not the method's scheduling runtime.


## Final submission

The material above records the prototype and planned experiment. The sections below describe the implemented final version and the commands to use for grading. The final application uses the CPM baseline in `simulated_annealing.py` for both the browser and the experiment. The earlier standalone CPM command is retained above as part of the prototype workflow.

The shipped comparison varies activity durations and pairs 30 saved scenarios across both fixed plans and both replanning policies. The application and the independent checker run locally through Pixi.

### Run the browser app on Windows, macOS, or Linux

Install Pixi, then open PowerShell on Windows or Terminal on macOS or Linux in the project folder, where `pixi.toml` is located. The same commands work on Windows x64, Linux x64, Apple silicon Macs, and Intel Macs. The lockfile already includes all four platforms.

```text
pixi --version
pixi install --locked
pixi run --locked browser
```

The last command opens the Scheduler and Checker in your default browser. If it does not open a tab, visit [the local app](http://127.0.0.1:8765/). Keep the terminal open while you use the app. Press **Ctrl+C** to stop it. If port 8765 is in use, run `pixi run --locked browser --port 8766` and open the address printed in the terminal.

The browser supports either nominal method separately and a comparison mode that runs the uncertainty experiment with an adjustable default of 30 scenarios. It accepts an instance folder with the option's four required CSVs. The [input package data dictionary](option_04_resource_constrained_project_scheduling/DATA_DICTIONARY.md) defines the fields. Saved browser runs are under `final_schedule_runs`, and checker reports are under `schedule_check_runs`.

### Open the Python files in Marimo

From the project folder, run `pixi run --locked marimo edit PATH` with any file below. Use `marimo run` in place of `marimo edit` to open the notebook without editing it.

| Path | Marimo view |
|---|---|
| `critical_path_method.py` | CPM baseline |
| `simulated_annealing.py` | Simulated annealing |
| `check_decision.py` | Independent decision checker |
| `final_schedule_experiment.py` | Run the paired uncertainty experiment |
| `schedule_replanning.py` | Demonstrate a fixed and replanned schedule on one scenario |
| `grading_workflow.py` | Run the held-out or reproduction task |
| `schedule_browser.py` | See available cases and open the separately started browser app |
| `tests/test_schedule.py` | Run and view the automated tests |

### Grading commands

From the project folder, install the locked dependencies, run the tests, and regenerate the submitted comparisons and plot.

```text
pixi install --locked
pixi run --locked test
pixi run --locked reproduce grading_reproduction
```

The reproduction command requires a new output directory. If `grading_reproduction` already exists, choose a different directory name. It runs the hand-checkable, small, medium, and large cases with one deterministic baseline and five annealing seeds per case. It then runs the 30-scenario experiment on `development_medium` using the default method settings. The tables below summarize the submitted reference run. See the individual runs (`reproduced_results/deterministic_runs.csv`), the mean and range by measure (`reproduced_results/deterministic_summary.csv`), and the runtime environment (`reproduced_results/run_environment.json`). All 24 nominal decisions were independently checked. Scheduling time excludes loading, decision writing, and the standalone recheck. That recheck has its own time column. The measurements come from the system recorded in the runtime environment file and may differ on another host.

#### Held-out command

The better method selected for grading is **simulated annealing**.

```text
pixi run --locked solve INPUT_DIR OUTPUT_DIR
```

Use a new output directory or one without an existing `decision.json`. With seed 522, the search stops after 3,000 attempted moves unless it hits its 120-second safety cap. The wrapper budgets 300 wall-clock seconds across loading, search, decision generation, and external checking, then publishes the checked `decision.json`, CSVs, and summary. Malformed input returns nonzero and names the offending file and fields when available. Evidence of infeasibility returns zero and appears in `summary.json`. These outcomes publish no decision.

```text
pixi run --locked python -B check_decision.py --input-dir INPUT_DIR --decision OUTPUT_DIR/decision.json
```

Replace `INPUT_DIR` with the grading instance folder and `OUTPUT_DIR` with the chosen results folder. Quote paths containing spaces. To try both commands on a supplied example first, use a fresh output folder.

```text
pixi run --locked solve option_04_resource_constrained_project_scheduling/hand_checkable grading_output/hand_checkable
pixi run --locked python -B check_decision.py --input-dir option_04_resource_constrained_project_scheduling/hand_checkable --decision grading_output/hand_checkable/decision.json
```

The standalone checker reloads the raw input and exported decision. It recomputes coverage, durations, precedence, resource peaks, and the decision measures without reading the scheduler's totals.

### Methods

#### CPM latest-start baseline

1. Topologically sort activities and compute earliest starts and finishes from predecessor completions.
2. Set the CPM lower bound to the largest earliest finish. Traverse backward, giving sinks that lower bound as their latest finish and giving other activities the smallest latest start of their successors. Subtract duration to obtain each latest start.
3. Select the eligible unscheduled activity with the smallest CPM latest start. An activity is eligible when all predecessors have been placed. Break ties by activity ID.
4. Place it at the earliest time after all predecessors finish with capacity available over its full duration. Treat finish times as exclusive. Repeat until all activities are placed.
5. Export one start and completion per activity. Stop with evidence if an activity alone exceeds a resource's capacity.

#### Simulated annealing

The search represents a decision as a precedence-feasible activity list. It starts from the CPM construction order and explores swaps and insertions. Insertions stay between direct predecessors and successors. A swap that violates precedence is a counted no-op. The serial decoder gives every candidate noninterruptible, resource-feasible starts. Nominal durations and capacities are fixed, and nominal starts are whole working days.

Candidates are ranked by project completion, weighted milestone delay, then number of late milestones. The temperature decreases geometrically from the greater of one working day or 5% of baseline completion to 0.05. Improving moves are accepted and worsening moves may be accepted with a temperature-dependent probability. The best feasible plan encountered is retained. The search can tie the baseline or miss a better plan. It provides no optimality certificate.

Kolisch's analysis supports the use of a serial schedule generator to convert activity priorities into resource-feasible schedules. Hartmann and Kolisch's experiments motivate comparing activity-list heuristics across instance sizes. Kirkpatrick, Gelatt, and Vecchi provide the basis for accepting occasional worsening moves to explore beyond local improvements. Together they motivate this implementation choice and the use of empirical comparisons.

- Kolisch, R. (1996). *Serial and parallel resource-constrained project scheduling methods revisited: Theory and computation*. European Journal of Operational Research, 90(2), 320–333. [Article](https://doi.org/10.1016/0377-2217(95)00357-6)
- Hartmann, S., and Kolisch, R. (2000). *Experimental evaluation of state-of-the-art heuristics for the resource-constrained project scheduling problem*. European Journal of Operational Research, 127(2), 394–407. [Article](https://doi.org/10.1016/S0377-2217(99)00485-3)
- Kirkpatrick, S., Gelatt, C. D., and Vecchi, M. P. (1983). *Optimization by simulated annealing*. Science, 220(4598), 671–680. [Article](https://doi.org/10.1126/science.220.4598.671)

### Deterministic comparison

| Case | Baseline completion | Annealing mean across five seeds | Annealing range |
|---|---:|---:|---:|
| Hand-checkable | 15 | 15.0 | 15–15 |
| Small | 43 | 43.0 | 43–43 |
| Medium | 191 | 174.6 | 174–177 |
| Large | 458 | 438.4 | 433–443 |

All times are working days. The smallest cases tied on completion. Medium and large took longer to search and showed improvements across all five tested seeds. Mean annealing search time rose from about 0.02 seconds on the hand-checkable case to about 7 seconds on the large case on the recorded computer. These four instances do not establish performance on all projects or the held-out instance.

### Paired experiment and recommendation

Before either nominal method runs, the program saves one complete realized duration vector per scenario in scenario_inputs.csv (`reproduced_results/uncertainty/scenario_inputs.csv`). A separate RNG stream seeded from the documented experiment seed (522) draws one independent uniform factor from 0.75 to 1.25 for each activity. Precedence, capacities, milestone targets, and resource demands remain fixed. All four policies read the same saved realizations. Each scenario is one observation.

The fixed policies follow planned start order, with activity ID breaking ties. Each activity starts as early as precedence and resource availability allow, subject to the preceding activity's start in that order. Actual processing times may be fractional. The replanning policies start from their corresponding nominal orders. At the first observed completion whose elapsed processing exceeds its planned duration, they revise once if any activity remains unstarted. Completed and running work stays frozen. Unstarted durations use nominal estimates. Running activities reserve resources at their conditional expected remaining duration given elapsed processing and the assumed uniform model. The decision rule cannot see their actual completion times. Actual dispatch waits for observed completions and resource releases. CPM reruns the residual construction, and the annealing revision attempts 30 moves on the residual work.

Read the per-scenario measures (`reproduced_results/uncertainty/scenario_metrics.csv`), summary (`reproduced_results/uncertainty/summary.json`), and completion plot (`reproduced_results/uncertainty/scenario_comparison.png`). Percentiles are across the 30 medium-case scenarios for each policy. Each frequency uses those 30 scenarios as its denominator. Stability counts activities that moved by more than one working day from the corresponding nominal start. The results also record triggers, milestones, and hard constraint violations.

| Policy | Mean completion, days | P90 completion, days | Mean starts shifted | Scenarios with violations |
|---|---:|---:|---:|---:|
| Fixed CPM | 191.05 | 197.02 | 30.90 | 0 of 30 |
| Fixed annealing | 175.81 | 180.53 | 29.93 | 0 of 30 |
| CPM with replanning | 191.05 | 197.02 | 30.90 | 0 of 30 |
| Annealing with replanning | 188.20 | 196.08 | 36.10 | 0 of 30 |

Each replanning policy revised in all 30 scenarios. CPM replanning tied fixed CPM on completion in every scenario. Compared with their nominal plans, fixed CPM finished 0.05 working days later on average and fixed annealing finished 1.81 working days later on average.

For the medium-case conditions tested, the project manager should use the **fixed annealing plan**. It saves 15.24 working days on average versus the fixed CPM plan across 30 scenarios. Its 90th-percentile completion is 180.53 days, versus 197.02 for fixed CPM. The tradeoff is extra nominal planning time and retaining the activity order even after an overrun. Annealing replanning took about 12.40 more days on average than fixed annealing and increased the average number of starts moving by more than one day from 29.93 to 36.10. The revision uses estimated remaining times and a short search, so it can discard a useful original order. These results support the fixed plan under the sampled independent ±25% duration variation and constant capacities. Reconsider if variation falls outside that range, delays become correlated, or crew or equipment availability changes.

### Verification and AI disclosure

OpenAI Codex assisted with drafting the code used for these programs. The programs were tested against human-created additional inputs to ensure that the programs work with data that was not provided.

Codex helped implement the browser interface, scenario generation, fixed-plan replay, event-driven replanning, grading commands, and automated tests. The tests compare the baseline schedule and independently recomputed measures with the supplied worked example, exercise malformed and infeasible inputs, and verify that a fresh copy of an instance can be solved. They also check fractional resource handoffs, compare each policy's realized durations with the saved scenario inputs, and verify that changing future durations with the same observed history leaves the replanning decision unchanged. The reproduction workflow independently checks all 24 deterministic schedules. The uncertainty run checked all 120 scenario schedules for feasibility and recorded zero hard-constraint violations.
