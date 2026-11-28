import json
import re
from pathlib import Path

DATA = Path(__file__).parent / "data"
CODE_FROM_TEXT = re.compile(r"\b([A-Z]{4}) ?(\d{4})\b")
GRADES = ["F", "D-", "D", "D+", "C-", "C", "C+", "B-", "B", "B+", "A-", "A", "A+"]
NOT_PASSED = {"F", "FND", "WDN", "ABS", "DEF", "NR", "UNS", "AUD"}
# subjects that can't count as B.C.S. breadth electives (CS, math, engineering, etc.)
NON_BREADTH = {"COMP", "CSEC", "DATA", "MATH", "STAT", "ECOR", "SYSC", "ELEC", "CIVE", "MECH", "AERO",
               "ENVE", "BIOM", "ARCH", "ARCC", "ARCN", "ARCU", "IDES", "IRM", "ITEC", "NET", "OSS", "PLT"}

### helpers

def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))

def structure_code(code):
    m = CODE_FROM_TEXT.search(code.upper().replace("-", " "))
    return f"{m[1]} {m[2]}" if m else code.strip().upper()

def level(code):
    """COMP 3106 -> 3000"""
    return int(code.split()[1][0]) * 1000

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


### requirements - what has the student done and what does the student still need to graduate? ###

PROHIBITED_SUBJECTS = {"BIT", "IMD", "IRM", "MPAD", "NET", "OSS", "PLT", "ITEC"}
def is_prohibited(code, course_categories):
    """Return True if B.C.S. students get no credit for this course."""
    prohibited_codes = set()
    for entry in course_categories["B.C.S."]["Prohibited Courses"]["courses"]:
        for c in [entry["course"], *entry.get("also", [])]:
            prohibited_codes.add(structure_code(c))

    on_list = code in prohibited_codes
    level_zero = level(code) == 0
    banned_subject = code.split()[0] in PROHIBITED_SUBJECTS
    return on_list or level_zero or banned_subject


def option_matches(option, code, course_categories):
    """Return True if the course counts toward this requirement option."""
    subject = code.split()[0]
    if "all" in option:
        return any(option_matches(o, code, course_categories) for o in option["all"])
    if "course" in option:
        return structure_code(option["course"]) == code
    if "subject" in option:
        lv, target = level(code), option["level"]
        return subject == option["subject"] and (lv >= target if option["or_above"] else lv == target)
    if "category" in option:
        if is_prohibited(code, course_categories):
            return False
        cat = option["category"].lower()
        if cat == "free electives":
            return True
        if cat == "breadth electives":
            return subject not in NON_BREADTH
        group = next((v for k, v in course_categories["B.C.S."].items() if k.lower() == cat), None)
        return bool(group) and any(structure_code(x["course"]) == code for x in group["courses"])
    return False


def course_credits(code, catalogue, student_rows):
    """calculates how many credits a course is worth"""
    if code in catalogue:
        return catalogue[code]["credits"]
    # look it up in the student's transcript
    return next((r["credits"] for r in student_rows if structure_code(r["code"]) == code), 0.5)


def is_specific_course(req):
    """returns True if the requirement lists specific courses"""
    return all("course" in option for option in req["options"])


def specificity(req):
    if is_specific_course(req):
        return 0
    for option in req["options"]:
        if "category" in option:
            return 2
    return 1


def allocate(program, passed, catalogue, course_categories, student_rows):
    """Returns remaining credits and which requirement each course filled"""
    remaining = {}
    for r in program["requirements"]:
        remaining[r["id"]] = r["credits"]
    used = {}
    # most specific requiremnt first so a mandatory course isn't used up on a 4000-level or free elective slot
    requirements_ordered = sorted(program["requirements"], key=specificity)
    for code in sorted(passed):
        for req in requirements_ordered:
            if remaining[req["id"]] > 0 and any(option_matches(option, code, course_categories) for option in req["options"]):
                remaining[req["id"]] = round(remaining[req["id"]] - course_credits(code, catalogue, student_rows), 2)
                used[code] = req["id"]
                break
    # build new dict where for each requirement, if remaining credits is negative, set it to 0
    remaining_credits = {req_id: max(credits, 0) for req_id, credits in remaining.items()}
    return remaining_credits, used

### eligibility report - what courses can the student take next term? ###

def find_eligible_courses(catalogue, completed, with_in_progress, year):
    status = {"eligible": [], "conditional": [], "unverified": [], "ineligible": {}}
    for code, course in catalogue.items():
        if level(code) >= 5000 or code in with_in_progress:
            continue  # this is grad course, or already taken
        prereq = course["prerequisites"]
        ok, reasons = prereq_met(prereq, with_in_progress, year)
        precluded = codes_in(course["precludes"] or "") & with_in_progress.keys()
        if precluded:
            status["ineligible"][code] = [f"precluded by {', '.join(sorted(precluded))}"]
        elif not ok:
            status["ineligible"][code] = reasons
        elif isinstance(prereq, str):
            status["unverified"].append(code)
        elif not prereq_met(prereq, completed, year)[0]:
            status["conditional"].append(code)
        else:
            status["eligible"].append(code)
    return status


def courses_for_requirements(program, remaining, candidates, course_categories):
    """Find eligible courses for each unfinished program requirement.
    These courses are the domains that the CSP solver uses to fill each requirement (variable).
    Specific required courses are excluded from other requirements."""
    open_requirements = []
    for req in program["requirements"]:
        if remaining[req["id"]] > 0:
            open_requirements.append(req)

    required_courses = set()

    # if a requirement lists specific courses, they are "required" and can't be used to fill other requirements
    for req in open_requirements:
        if is_specific_course(req):
            for option in req["options"]:
                # add the specific course to the set of required courses
                required_courses.add(structure_code(option["course"]))

    result = []

    for req in open_requirements:
        allowed = candidates
        if not is_specific_course(req):
            # exclude required courses from the list of allowed candidates (already used to fill other requirements)
            allowed = [c for c in candidates if c not in required_courses]

        matches = []
        for course in allowed:
            for option in req["options"]:
                if option_matches(option, course, course_categories):
                    matches.append(course)
                    break

        result.append({
            "id": req["id"],
            "text": req["text"],
            "credits_remaining": remaining[req["id"]],
            "candidates": sorted(matches)
        })

    return result

### build the eligibility report for CSP ###

def build_eligibility_report(student, program, catalogue, next_catalogue, course_categories):
    completed = passed_courses(student, include_in_progress=False)
    # planning next term, so in-progress courses are assumed passed
    with_in_progress = passed_courses(student)
    year = year_standing(student)
    rows = student["completed_courses"] + student["in_progress_courses"]

    remaining, allocation = allocate(program, with_in_progress, catalogue, course_categories, rows)
    status = find_eligible_courses(catalogue, completed, with_in_progress, year)
    candidates = status["eligible"] + status["conditional"] + status["unverified"]
    requirements = courses_for_requirements(program, remaining, candidates, course_categories)
    needed = sorted({c for req in requirements for c in req["candidates"]})

    return {
        "program": program["name"],
        "year_standing": year,
        "completed_courses": completed,
        "in_progress_courses": {structure_code(r["code"]): r["grade"] for r in student["in_progress_courses"]},
        "allocation": allocation,  # passed course -> requirement id it filled
        "remaining_requirements": requirements,
        **status,  # eligible, conditional, unverified, ineligible
        "sections": {c: catalogue[c]["sections"] for c in needed},  # meeting times the CSP schedules
        # both terms, so courses only offered next term still count; the CSP only schedules from `catalogue`
        "unlocks": reverse_prereq_map({**next_catalogue, **catalogue}),
    }


def load_catalogue(name):
    return {structure_code(c["code"]): c for c in load(name)["courses"]}


def get_eligibility_report(student_file="student_profile.json", catalogue_file="fall2026.json",
                           next_term_catalogue_file="winter2027.json"):
    student = load(student_file)
    return build_eligibility_report(student, find_program(student),
                                    load_catalogue(catalogue_file), load_catalogue(next_term_catalogue_file),
                                    load("programs/categories.json"))


def save_report(report, path=None):
    """save report for debugging"""
    path = Path(path or DATA / "ravenplan_report.json")
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path
