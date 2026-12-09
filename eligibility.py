import json
import re
from pathlib import Path

DATA = Path(__file__).parent / "data"
MAX_FIRST_YEAR_CREDITS = 7.0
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

def transcript_rows(student):
    """all transcript rows. In-progress courses are treated as completed (assumed passed) for simplicity"""
    return student["completed_courses"] + student["in_progress_courses"]

def passed_courses(student):
    """collect best grades for each course code"""
    best = {}
    for record in filter(credit_earned, transcript_rows(student)):
        code = structure_code(record["code"])
        # if new course, add it. If the course was retaken, replace it if the new grade is better
        if code not in best or grade_rank(record["grade"]) > grade_rank(best[code]):
            best[code] = record["grade"]
    return best

def year_standing(student):
    """Find student's year standing based on completed credits."""
    credits = sum(record["credits"] for record in transcript_rows(student) if credit_earned(record))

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
    """Returns True if the student meets the prerequisite tree"""
    # None: no prerequisites. str: unparsed (non-COMP) prereq text, assumed met
    if prereq is None or isinstance(prereq, str):
        return True
    if "course" in prereq:
        c = structure_code(prereq["course"])
        return c in passed and grade_ok(passed[c], prereq.get("min_grade"))
    if "other" in prereq:
        t = prereq["other"].lower()
        if "fourth-year standing" in t:
            return year >= 4
        return "grade 12" in t  # anything else is usually special permission / CGPA / internship
    if "and" in prereq:
        return all(prereq_met(req, passed, year) for req in prereq["and"])
    if "or" in prereq:
        return any(prereq_met(req, passed, year) for req in prereq["or"])
    # e.g. "Any two of COMP 2108, COMP 3004, COMP 3005, ..."
    if "n_of" in prereq:
        return sum(prereq_met(req, passed, year) for req in prereq["items"]) >= prereq["n_of"]
    raise ValueError(f"Unknown prereq {prereq}")


def codes_in(prereq):
    """Finds every course code mentioned in a prereq"""
    return {f"{a} {b}" for a, b in CODE_FROM_TEXT.findall(json.dumps(prereq))}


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
PROHIBITED_COURSES = {"BUSI 1401", "BUSI 2401", "BUSI 2402", "BUSI 3400", "CGSC 1005", "COMP 1001",
                      "ECON 1401", "MATH 1401", "ECON 1402", "MATH 1402", "MATH 1009", "MATH 1119"}
def is_prohibited(code):
    """Return True if B.C.S. students get no credit for this course."""
    if code in PROHIBITED_COURSES:
        return True
    if level(code) == 0:
        return True
    subject = code.split()[0]
    if subject in PROHIBITED_SUBJECTS:
        return True
    
    return False


def course_counts_toward(rule, course_code):
    """Return True if the course counts toward this rule (one entry of a requirement's "options" list)."""
    subject = course_code.split()[0]
    if "all" in rule:
        return any(course_counts_toward(sub_rule, course_code) for sub_rule in rule["all"])
    if "course" in rule:
        return structure_code(rule["course"]) == course_code
    if "subject" in rule:
        lvl, target = level(course_code), rule["level"]
        return subject == rule["subject"] and (lvl == target if rule["or_above"] else lvl == target) # changed so "or_above" temporarily means "exactly this level" 
    if "category" in rule:
        if is_prohibited(course_code):
            return False
        cat = rule["category"].lower()
        if cat == "free electives":
            return True
        if cat == "breadth electives":
            return subject not in NON_BREADTH
        return False
    return False


def course_credits(code, catalogue, student_rows):
    """Calculates how many credits a course is worth."""
    # check the course catalogue
    if code in catalogue:
        return catalogue[code]["credits"]
    # If not found, look through the student's transcript
    for row in student_rows:
        if structure_code(row["code"]) == code:
            return row["credits"]
    return 0.5


def is_specific_course(req):
    """Returns True if every option in the requirement lists a specific course."""
    for option in req["options"]:
        if "course" not in option:
            return False
    return True


def specificity(req):
    if is_specific_course(req):
        return 0
    for option in req["options"]:
        # usuallt asking for free or breadth electives which we want to fill last
        if "category" in option:
            return 2
    return 1

# Reads the transcript and counts number of credits taken in courses that are below the 2000 level, returns the number of first year credits taken
def first_year_credits_taken(student_rows):
    credits_by_course = {}
    for row in filter(credit_earned, student_rows):
        code = structure_code(row["code"])
        if level(code) < 2000 and not is_prohibited(code):
            credits_by_course.setdefault(code, row["credits"])
    return round(sum(credits_by_course.values()), 2)

# Finds all required first year courses in the program requirements
# Required so that they may be prioritized if the student has not yet taken them, and ensure it does not choose a first year course that is not required
def required_first_year_courses(program):
    required = set()
    for requirement in program["requirements"]:
        options = requirement["options"]
        if not all("credits" in option for option in options):
            continue
        if round(sum(option["credits"] for option in options), 2) != requirement["credits"]:
            continue
        for option in options:
            if "course" in option:
                code = structure_code(option["course"])
                if level(code) < 2000:
                    required.add(code)
    return required

def allocate(program, passed, catalogue, student_rows):
    """Returns remaining credits per requirement and which requirement each course filled"""
    remaining = {}
    for r in program["requirements"]:
        remaining[r["id"]] = r["credits"]
    used = {}

    requirements_ordered = sorted(program["requirements"], key=specificity)
    required_first_year = required_first_year_courses(program)
    first_year_left = MAX_FIRST_YEAR_CREDITS
    for code in sorted(passed, key=lambda course: (course not in required_first_year, course)):
        credits = course_credits(code, catalogue, student_rows)
        below_2000 = level(code) < 2000
        if below_2000 and (is_prohibited(code) or credits > first_year_left + 1e-9):
            continue
        for req in requirements_ordered:
            if remaining[req["id"]] > 0 and any(course_counts_toward(rule, code) for rule in req["options"]):
                remaining[req["id"]] = round(remaining[req["id"]] - credits, 2)
                used[code] = req["id"]
                if below_2000:
                    first_year_left -= credits
                break

    remaining_credits = {req_id: max(credits, 0) for req_id, credits in remaining.items()}
    return remaining_credits, used

### eligibility report - what courses can the student take next term? ###

def find_eligible_courses(catalogue, passed, year):
    status = {"eligible": [], "more_possible_electives": []}
    for code, course in catalogue.items():
        if level(code) >= 5000 or code in passed:
            continue  # this is grad course, or already taken
        prereq = course["prerequisites"]
        if not prereq_met(prereq, passed, year) or (codes_in(course["precludes"] or "") & passed.keys()):
            continue  # missing prereqs or precluded
        if isinstance(prereq, str):
            status["more_possible_electives"].append(code)
        else:
            status["eligible"].append(code)
    return status


def courses_for_requirements(program, remaining, candidates):
    """Find eligible courses for each unfinished program requirement.
    These courses are the domains that the CSP solver uses to fill each requirement (variable).
    Specific required courses are excluded from other requirements."""
    open_requirements = []
    for req in program["requirements"]:
        # If there are still ramining credits for this requirement, add it to the list of open requirements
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
            # allowed = not core courses that the student is eligible to take
            allowed = [c for c in candidates if c not in required_courses]

        matches = []
        for course in allowed:
            for rule in req["options"]:
                if course_counts_toward(rule, course):
                    matches.append(course)
                    break

        result.append({
            "id": req["id"],
            "text": req["text"],
            "credits_remaining": remaining[req["id"]],
            "elective": specificity(req) == 2,  # free/breadth elective pool
            "elective_category": next(
                (rule["category"].lower() for rule in req["options"] if "category" in rule),
                None,
            ),
            "candidates": sorted(matches)
        })

    return result

### build the eligibility report for CSP ###

def build_eligibility_report(student, program, catalogue, next_catalogue):
    passed = passed_courses(student)
    year = year_standing(student)

    student_rows = transcript_rows(student)
    remaining, allocation = allocate(program, passed, catalogue, student_rows)
    first_year_taken = first_year_credits_taken(student_rows)
    first_year_left = max(0.0, round(MAX_FIRST_YEAR_CREDITS - first_year_taken, 2))
    status = find_eligible_courses(catalogue, passed, year)
    candidates = [
        code for code in status["eligible"] + status["more_possible_electives"]
        if level(code) >= 2000
        or (first_year_left > 0 and not is_prohibited(code)
            and catalogue[code]["credits"] <= first_year_left + 1e-9)
    ]
    requirements = courses_for_requirements(program, remaining, candidates)
    needed = sorted({c for req in requirements for c in req["candidates"]})

    sections = {}
    for c in needed:
        sections[c] = catalogue[c]["sections"]

    return {
        "program": program["name"],
        "year_standing": year,
        "completed_courses": passed,                                    # includes in-progress courses
        "allocation": allocation,                                       # passed course -> requirement id it filled
        "first_year_credits_taken": first_year_taken,
        "first_year_credits_remaining": first_year_left,
        "remaining_requirements": requirements,
        **status,                                                       # eligible, more_possible_electives
        "sections": sections,                                           # meeting times the CSP schedules
        "credits": {c: catalogue[c]["credits"] for c in needed},        # both terms, so courses that are only offered next term will still count (still the CSP only schedules from `catalogue` which is the current term)
        "unlocks": reverse_prereq_map({**next_catalogue, **catalogue}), # course -> [courses that get unlocked by taking it this semester AND next semester, like 1.0 credit courses that unlock 0.5 credit courses next semester]
    }


def load_catalogue(name):
    return {structure_code(c["code"]): c for c in load(name)["courses"]}


def get_eligibility_report(student_file="gal_profile.json", catalogue_file="fall2026.json",
                           next_term_catalogue_file="winter2027.json"):
    student = load(student_file)
    return build_eligibility_report(student, find_program(student),
                                    load_catalogue(catalogue_file), load_catalogue(next_term_catalogue_file))


def save_report(report, path=None):
    """save report for debugging"""
    path = Path(path or DATA / "ravenplan_report.json")
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path
