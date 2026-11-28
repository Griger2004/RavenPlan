from eligibility import get_eligibility_report, save_report


def solve(report):
    """CSP section scheduling would go here
    needed: variables, domains, constraints, backtracking, heuristics."""
    raise NotImplementedError


def main():
    report = get_eligibility_report()
    print(f"Program: {report['program']} ")
    print(f"Year: {report['year_standing']}")
    print(f"{len(report['completed_courses'])} courses passed, {len(report['in_progress_courses'])} in progress")
    print("Remaining requirements:")
    for r in report["remaining_requirements"]:
        print(f"  req {r['id']}: {r['credits_remaining']} credits left, {len(r['candidates'])} candidate courses")
    print(f"debugging report saved to {save_report(report)}")
    # solve(report)


if __name__ == "__main__":
    main()
