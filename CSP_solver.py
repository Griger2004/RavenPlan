from eligibility import get_eligibility_report, save_report, level
from itertools import product
from math import ceil

MAX_ELECTIVE_LEVEL = 2000

# Checks whether two meetings conflict
# Each meeting is a tuple, that looks like (day, start_time, end_time) --> ("Mon", 09:00, 10:30)
def overlaps(first, second):
    first_day, first_start, first_end = first
    second_day, second_start, second_end = second
    # Returns true when all three conditions are met
    # Meetings are same day, first meeting starts before second meeting ends
    # Second meeting starts before first meeting ends
    return (
        first_day == second_day
        and first_start < second_end
        and second_start < first_end
    )

# Given a course, generate all possible combinations of their sections, as well as their corresponding tutorials if available
def section_bundles(course, report):
    bundles = []
    # For each course section, find all possible combinations of linked components (e.g. one tutorial)
    # So for COMP 1805 A, we would generate COMP 1805 A with A1 or with A2
    for section in report["sections"][course]:
        # Define a dictionary for storing components
        by_type = {}
        for component in section["tutorials"]:
            # gets the type of the component, and if it doesn't exist, creates a new list for it
            # Then adds the component to the list for that type
            by_type.setdefault(component["type"], []).append(component)

        # For each combination, generate a tuple of the section and components, and then yield it
        for components in product(*by_type.values()):
            bundle = (section, *components)
            times = meeting_times(bundle)
            if times is None:
                continue
            bundles.append({
                "course": course["code"],
                "section": section["section"],
                "components": [component["section"] for component in components],
                "blocks": times,
            })
    
    return bundles

# Create a block of meeting times for a given set of sections
# For example, if we have a course with a lecture and a tutorial, we can generate a block of meeting times for both the lecture and tutorial
# This allows the program to check for conflicts between courses by comparing their meeting times
def meeting_times(sections):
    meetings = []
    for section in sections:
        # If the section is async, then it will not have any conflicts with other sections, so we can skip it
        if not section["meetings"] and section["delivery"] != "async":
            return None
        # For each meeting in the section, generate a tuple and add it to the list of meetings
        for meeting in section["meetings"]:
            for day in meeting["days"]:
                meetings.append((day, meeting["start"], meeting["end"]))
    return meetings

### Building CSP

def build_csp(report, courses, prefs=None):
    """Retrun variables, domains, and remaining requirement credits."""
    variables, domains, credits_left = [], {}, {}

    for req in report["remaining_requirements"]:
        values = []
        for course in req["candidates"]:
            if report["credits"].get(course, 0) > 0:
                options = section_bundles(course, report["sections"][course])
                for o in options:
                    values.append(o)
            
        if not values:
            continue
        
        credits_left[req["id"]] = req["redicts_remaining"]
        n_slots = min(len({o["course"] for o in values}),
                      ceil(req["credits_remaining"] / 0.5), courses)

        for k in range(n_slots):
            var = (req["id"], k)
            variables.append(var)
            domains[var] = values + [None]

    return variables, domains, credits_left

def solve(report):
    """CSP section scheduling would go here
    needed: variables, domains, constraints, backtracking, heuristics."""
    raise NotImplementedError


def main():
    report = get_eligibility_report()
    print(f"Program: {report['program']} ")
    print(f"Year: {report['year_standing']}")
    print(f"{len(report['completed_courses'])} courses passed (inc in progress)")
    print("Remaining requirements:")
    for r in report["remaining_requirements"]:
        print(f"  req {r['id']}: {r['credits_remaining']} credits left, {len(r['candidates'])} candidate courses")
    print(f"debugging report saved to {save_report(report)}")
    # solve(report)


if __name__ == "__main__":
    main()
