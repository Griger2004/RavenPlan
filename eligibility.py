import json
import re
from pathlib import Path

DATA = Path(__file__).parent / "data"
CODE_FROM_TEXT = re.compile(r"\b([A-Z]{4}) ?(\d{4})\b")
GRADES = ["F", "D-", "D", "D+", "C-", "C", "C+", "B-", "B", "B+", "A-", "A", "A+"]
NOT_PASSED = {"F", "FND", "WDN", "ABS", "DEF", "NR", "UNS", "AUD"}

### helpers

def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))

def structure_code(code):
    m = CODE_FROM_TEXT.search(code.upper().replace("-", " "))
    return f"{m[1]} {m[2]}" if m else code.strip().upper()

def grade_rank(grade):
    """ranks grades for when a prerequisite asks for a minimum grade. CR/SAT/CUR are treated as passing"""
    return GRADES.index(grade) if grade in GRADES else len(GRADES)

def credit_earned(row):
    """returns True if a transcript row is a passed attempt"""
    return not row.get("set_aside") and row["grade"] not in NOT_PASSED

### Analyze student transcript

def passed_courses(student, include_in_progress=True):
    """collect best grades for each course code from completed courses + in-progress courses"""
    rows = student["completed_courses"] + (student["in_progress_courses"] if include_in_progress else [])
    best = {}
    for record in filter(credit_earned, rows):
        code = structure_code(record["code"])
        # if new course, add it. If the course was retaken, replace it if the new grade is better
        if code not in best or grade_rank(record["grade"]) > grade_rank(best[code]):
            best[code] = record["grade"]
    return best

def year_standing(student):
    """Find student's year standing based on completed credits."""
    credits = sum(record["credits"] for record in student["completed_courses"] if credit_earned(record))

    if credits < 4:
        return 1
    elif credits < 9:
        return 2
    elif credits < 14:
        return 3
    else:
        return 4


def find_program(student):
    """Finds the program JSON file that matches the student's program"""
    stream = (student["program"].get("stream") or "").lower() # get stream name or "" if no stream
    honours = "honours" in student["program"]["degree"].lower()
    for f in (DATA / "programs").glob("*.json"):
        if f.name == "categories.json":
            continue
        program = json.loads(f.read_text(encoding="utf-8"))
        name = program["name"].lower()
        if name.startswith("computer science"):
            if ("honours" in name) == honours:
                if not stream and "stream" in name:
                    continue
                if stream and stream not in name:
                    continue
                return program

    raise ValueError(f"No program matches {student['program']}")


### prerequisites ###

def grade_ok(actual_grade, needed):
    """helper that checks if student grade meets the minimum grade prereq"""
    return needed is None or grade_rank(actual_grade) >= GRADES.index(needed)


def prereq_met(prereq, passed, year):
    """Returns (ok, reasons) where reasons explains what is missing"""
    # prereq is None when there are no prerequisites for a course
    if prereq is None:
        return True, []
    # prereq is a string as default. This is the case for non COMP courses, which prereqs were not parsed. We will treat them as unverified and assume met
    if isinstance(prereq, str):
        return True, [f"unverified: {prereq}"]
    
    if "course" in prereq:
        c = structure_code(prereq["course"])
        needed = prereq.get("min_grade")
        if c not in passed:
            return False, [f"{c} not completed"]
        if not grade_ok(passed[c], needed):
            return False, [f"grade too low in {c}"]
        return True, []
    
    if "other" in prereq:
        t = prereq["other"].lower()
        if "fourth-year standing" in t:
            return (year >= 4), ([] if year >= 4 else ["fourth-year standing required"])
        if "grade 12" in t:
            return True, []
        return False, ["permission required"]  # usually special permission needed / CGPA / internship

    # returns True if all of the sub prereqs are met, and collects all reasons for unmet sub prereqs
    if "and" in prereq:
        results = [prereq_met(req, passed, year) for req in prereq["and"]]
        return all(ok for ok, _ in results), [r for _, rs in results for r in rs]

    # returns True if any of the sub prereqs are met (keeping its "unverified" note, if any)
    # returns False if none of the sub prereqs are met
    if "or" in prereq:
        results = [prereq_met(req, passed, year) for req in prereq["or"]]
        if any(ok for ok, _ in results):
            return True, next(rs for ok, rs in results if ok)
        return False, ["prerequisites not met"]
    
    # Used for prerequisites like "Any two of COMP 2108, COMP 3004, COMP 3005, COMP 3008, (COMP 3105 or SYSC 4415), COMP 3106, COMP 3804"
    # Returns True if at least n of the sub prereqs are met
    if "n_of" in prereq:
        met = sum(prereq_met(req, passed, year)[0] for req in prereq["items"])
        if met >= prereq["n_of"]:
            return True, []
        return False, ["prerequisites not met"]
    raise ValueError(f"Unknown prereq {prereq}")


def codes_in(prereq):
    """Finds every course code mentioned in a prereq"""
    if isinstance(prereq, str):
        return {f"{a} {b}" for a, b in CODE_FROM_TEXT.findall(prereq)}
    if isinstance(prereq, list):
        return set().union(*map(codes_in, prereq))
    if isinstance(prereq, dict):
        return set().union(*({structure_code(v)} if k == "course" else codes_in(v)
                             for k, v in prereq.items() if k not in ("min_grade", "other")))
    return set()


def reverse_prereq_map(catalogue):
    """returns {course: [taking this course unlocks these courses]}.
    this is useful because we want to prioritize courses that unlock future courses"""
    rev = {}
    for code, c in catalogue.items():
        if isinstance(c["prerequisites"], dict):
            for p in codes_in(c["prerequisites"]):
                rev.setdefault(p, []).append(code)
    return rev


### eligibility report for CSP solver ###

def build_eligibility_report(student, program, catalogue, next_catalogue):
    return {
        "program": program["name"],
        "year_standing": year_standing(student),
        "completed_courses": passed_courses(student, include_in_progress=False),
        "in_progress_courses": {structure_code(r["code"]): r["grade"] for r in student["in_progress_courses"]},
        # both terms, so courses only offered next term still count; the CSP only schedules from `catalogue`
        "unlocks": reverse_prereq_map({**next_catalogue, **catalogue}),
    }


def load_catalogue(name):
    return {structure_code(c["code"]): c for c in load(name)["courses"]}


def get_eligibility_report(student_file="student_profile.json", catalogue_file="fall2026.json",
                           next_term_catalogue_file="winter2027.json"):
    student = load(student_file)
    return build_eligibility_report(student, find_program(student),
                                    load_catalogue(catalogue_file), load_catalogue(next_term_catalogue_file))


def save_report(report, path=None):
    """save report for debugging"""
    path = Path(path or DATA / "ravenplan_report.json")
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path
