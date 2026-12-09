import argparse
from datetime import time
from heapq import nlargest
from math import isfinite

from CSP_solver import choose_fixed_order, choose_variable, solve
from eligibility import get_eligibility_report, load

"""Gives each schedule a score based on various preferences"""
DEFAULT_WEIGHTS = {
    "avoid_days": 1,
    "time_window": 1,
    "gaps": 1,
    "elective_variety": 1,
}

"""Extracts all time blocks from a schedule"""
def _blocks(schedule):
    return [block for option in schedule.values() if option is not None
            for block in option["blocks"]]

#Extracts the number of minutes from a time string
def _minutes(value):
    parsed = time.fromisoformat(value)
    if parsed.tzinfo is not None or parsed.second or parsed.microsecond:
        raise ValueError("Times must be local hours and minutes, such as 09:00.")
    return parsed.hour * 60 + parsed.minute

#Score schedules based on days to avoid
def avoid_days(schedule, preferences):
    """Fraction of meeting occurrences not on a day the student wants to avoid."""
    avoided_days = preferences.get("days_to_avoid")
    if avoided_days is None:
        return None
    valid_days = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}
    if not isinstance(avoided_days, list) or not all(day in valid_days for day in avoided_days):
        raise ValueError("days_to_avoid must be a list of day names such as Mon and Fri.")
    if not avoided_days:
        return None
    blocks = _blocks(schedule)
    # loop through all blocks and count how many are NOT part of avoided days. Divide that by total blocks
    return sum(day not in avoided_days for day, _, _ in blocks) / len(blocks) if blocks else 1.0

#Score schedules based on preferred time windows
def time_window(schedule, preferences):
    """Fraction of meetings entirely within the preferred time window."""
    earliest = preferences.get("preferred_start")
    latest = preferences.get("preferred_end")
    if earliest is None and latest is None:
        return None
    start_limit = _minutes(earliest) if earliest is not None else None
    end_limit = _minutes(latest) if latest is not None else None
    if start_limit is not None and end_limit is not None and start_limit >= end_limit:
        raise ValueError("preferred_start must be earlier than preferred_end.")
    blocks = _blocks(schedule)
    if not blocks:
        return 1.0
    # Count how many blocks are within the preferred time window and divide by total blocks
    matches = sum(
        (start_limit is None or _minutes(start) >= start_limit)
        and (end_limit is None or _minutes(end) <= end_limit)
        for _, start, end in blocks
    )
    return matches / len(blocks)


#Score schedules based on gaps between classes
def gaps(schedule, preferences):
    """Prefer shorter total gaps between classes on the same day."""
    enabled = preferences.get("minimize_gaps", False)
    if not isinstance(enabled, bool):
        raise ValueError("minimize_gaps must be true or false.")
    if not enabled:
        return None
    by_day = {}
    for day, start, end in _blocks(schedule):
        by_day.setdefault(day, []).append((_minutes(start), _minutes(end)))
    total_minutes = 0
    for meetings in by_day.values():
        meetings.sort()
        # pair each meeting with the next one and add the gap between them
        for previous, current in zip(meetings, meetings[1:]):
            total_minutes += max(0, current[0] - previous[1])

    # score = 1 / (1 + total_hours or gaps in the schedule), so a b2b schedule gets 1, 1h gap gets 0.5, 2h gap gets 0.33.
    return 1 / (1 + total_minutes / 60)


#Score schedules based on elective variety
def elective_variety(schedule, preferences, requirements):
    """Score multi-subject electives."""
    enabled = preferences.get("prefer_variety", False)
    if not isinstance(enabled, bool):
        raise ValueError("prefer_variety must be true or false.")
    if not enabled:
        return None
    # collect all courses in the schedule that are electives
    courses = [
        option["course"]
        for (requirement_id, _), option in schedule.items()
        if option is not None and requirements[requirement_id]["elective"]
    ]
    if len(courses) < 2:
        return None
    subjects = {course.split()[0] for course in courses}
    # score = (number of unique subjects - 1) / (number of courses - 1)
    return (len(subjects) - 1) / (len(courses) - 1)

def measure_schedule(schedule, preferences, requirements):
    """Return applicable 0–1 measurements for a solver schedule."""
    measurements = {
        "avoid_days": avoid_days(schedule, preferences),
        "time_window": time_window(schedule, preferences),
        "gaps": gaps(schedule, preferences),
        "elective_variety": elective_variety(schedule, preferences, requirements),
    }
    return {name: value for name, value in measurements.items() if value is not None}

"""Score a schedule based on measurements and weights"""
def score_schedule(measurements, weights=None):
    # Creates a copy of the default weights so that we are not modifying the original dictionary
    scoring_weights = DEFAULT_WEIGHTS.copy()
    # If weights are provided, update the scoring_weights with the new weights (from prefs)
    if weights is not None:
        scoring_weights.update(weights)

    for weight in scoring_weights.values():
        if not isinstance(weight, (int, float)) or not isfinite(weight) or weight < 0:
            raise ValueError("Weights must be finite non-negative numbers.")
    # only consider measurements that have a positive weight
    active = {name: weight for name, weight in scoring_weights.items()
              if name in measurements and measurements[name] is not None and weight > 0}
    # check that all active measurements are between 0 and 1
    for name in active:
        value = measurements[name]
        if not isinstance(value, (int, float)) or not isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"Measurement {name} must be between 0 and 1.")
    total_weight = sum(active.values())
    # each criterion contributes value * weight / total_weight
    points_dict = {name: measurements[name] * weight / total_weight for name, weight in active.items()}
    return sum(points_dict.values()), points_dict

"""Rank multiple schedules based on their scores"""
def rank_schedules(options, *, top_n=3, weights=None):
    # Return up to n top_n options, the course with the highest score comes first. Each option is a (schedule, measurements) pair
    # If scores are equal, the input order is maintained
    if top_n < 0:
        raise ValueError("The value for top_n must be 0 or greater.")

    # This functions calls the score_schedule function for each option and yields a dictionary containing the schedule, score, and points
    def scored_options():
        for schedule, measurements in options:
            score, points = score_schedule(measurements, weights)
            yield {
                "schedule": schedule,
                "score": score,
                "points": points,
            }

    # Utilizes nlargest to return the top_n options based on their scores, using a lambda function to extract the score from each option
    # Using nlargest allows us to see a list of ranked options, rather than just the single highest scoring option
    return nlargest(top_n, scored_options(), key=lambda option: option["score"])

def rank_valid_schedules(report, preferences, *, top_n=10, weights=None, variable_selector=choose_variable):
    """Find all valid schedules and return the highest-scoring unique schedules and stats."""
    if top_n < 0:
        raise ValueError("The value for top_n must be 0 or greater.")
    if weights is None:
        weights = preferences.get("weights")
    requirements = {req["id"]: req for req in report["remaining_requirements"]}
    measure_schedule({}, preferences, requirements)
    score_schedule({}, weights)

    def measure(schedule):
        return measure_schedule(schedule, preferences, requirements)

    def score(schedule):
        return score_schedule(measure(schedule), weights)[0]

    schedules, scores, stats = solve(report, preferences, schedule_score=score, variable_selector=variable_selector)
    # Reuse the search's scores; only the winners are measured again, for their points breakdown.
    best = nlargest(top_n, range(len(schedules)), key=scores.__getitem__)
    return rank_schedules(((schedules[i], measure(schedules[i])) for i in best),
                          top_n=top_n, weights=weights), stats


def main():
    parser = argparse.ArgumentParser(description="Find and rank valid schedules.")
    parser.add_argument("--profile", default="student_profile.json", help="Profile JSON relative to data")
    parser.add_argument("--prefs", default="prefs.json", help="Preferences JSON relative to data")
    parser.add_argument("--search", choices=("mrv", "fixed"), default="mrv")
    args = parser.parse_args()

    selectors = {"mrv": choose_variable, "fixed": choose_fixed_order}
    ranked, stats = rank_valid_schedules(get_eligibility_report(args.profile), load(args.prefs), variable_selector=selectors[args.search],)
    print(f"Found {len(ranked)} top schedules. Search stats: {stats}")
    for index, result in enumerate(ranked, 1):
        print(f"\n{index}. Score: {result['score']:.3f}")
        for (req_id, _), option in result["schedule"].items():
            if option is not None:
                print(f"  {req_id}: {option['course']} {option['section']} "
                      f"{' + '.join(option['components'])} {option['blocks'] or 'async'}")


if __name__ == "__main__":
    main()