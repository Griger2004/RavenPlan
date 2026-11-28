from eligibility import get_eligibility_report, save_report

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
