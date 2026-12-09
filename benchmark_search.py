import argparse
from inspect import signature
from math import isclose
from pathlib import Path
import sys

def timetable_keys(schedules):
    return {
        tuple(sorted(
            (option["course"], option["section"], tuple(option["components"]))
            for option in schedule.values()
            if option is not None
        ))
        for schedule in schedules
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="RavenPlan checkout folder")
    parser.add_argument("--profile", default="student_profile.json",
                        help="Absolute path or filename inside RavenPlan data")
    parser.add_argument("--prefs", default="prefs.json",
                        help="Absolute path or filename inside RavenPlan data")
    args = parser.parse_args()

    repo = args.repo.resolve()
    for filename in ("CSP_solver.py", "eligibility.py", "schedule_scoring.py"):
        if not (repo / filename).is_file():
            parser.error(f"{filename} was not found in {repo}")

    sys.path.insert(0, str(repo))
    from CSP_solver import choose_fixed_order, solve
    from eligibility import get_eligibility_report, load
    from schedule_scoring import measure_schedule, score_schedule

    if "variable_selector" not in signature(solve).parameters:
        parser.error("CSP_solver.solve() needs the variable_selector keyword. "
                     "Default it to choose_variable and call it inside search().")

    report = get_eligibility_report(args.profile)
    preferences = load(args.prefs)
    requirements = {req["id"]: req for req in report["remaining_requirements"]}
    weights = preferences.get("weights")

    def score(schedule):
        measurements = measure_schedule(schedule, preferences, requirements)
        return score_schedule(measurements, weights)[0]

    fixed, fixed_scores, fixed_stats = solve(
        report, preferences, schedule_score=score, variable_selector=choose_fixed_order,
    )
    heuristic, heuristic_scores, heuristic_stats = solve(
        report, preferences, schedule_score=score,
    )

    print(f"{'Metric':<20}{'Fixed order':>14}{'MRV + degree':>16}")
    print(f"{'Runtime (seconds)':<20}{fixed_stats['runtime']:>14.3f}{heuristic_stats['runtime']:>16.3f}")
    print(f"{'Search nodes':<20}{fixed_stats['nodes']:>14,}{heuristic_stats['nodes']:>16,}")
    print(f"{'Backtracks':<20}{fixed_stats['backtracks']:>14,}{heuristic_stats['backtracks']:>16,}")
    print(f"{'Valid timetables':<20}{len(fixed):>14,}{len(heuristic):>16,}")

    fixed_best = max(fixed_scores, default=None)
    heuristic_best = max(heuristic_scores, default=None)
    fixed_label = f"{fixed_best:.3f}" if fixed_best is not None else "N/A"
    heuristic_label = f"{heuristic_best:.3f}" if heuristic_best is not None else "N/A"
    print(f"{'Best score':<20}{fixed_label:>14}{heuristic_label:>16}")

    same_timetables = timetable_keys(fixed) == timetable_keys(heuristic)
    if fixed_best is None or heuristic_best is None:
        same_best_score = fixed_best is heuristic_best
    else:
        same_best_score = isclose(fixed_best, heuristic_best)

    print(f"Same set of timetables: {'yes' if same_timetables else 'no'}")
    if not same_timetables or not same_best_score:
        raise SystemExit("Search results differ. Check before comparing performance.")


if __name__ == "__main__":
    main()
