from heapq import nlargest

# Defined default weights for scoring different aspects of an ideal schedule. These weights can be adjusted based on the user's preference or requirements
DEFAULT_WEIGHTS = {
    "degree_credits": 10,
    "preferred_days_off": 3,
    "early_classes": -1,
    "gap_minutes": -0.02,
}

# This function utilizes heuristic scoring to evaluate a given schedule based on a set of measurements and weights
def score_schedule(measurements, weights=None):
    # Creates a copy of the default weights so that we are not modifying the original dictionary
    scoring_weights = DEFAULT_WEIGHTS.copy()
    # If weights are provided, update the scoring_weights with the new weights
    if weights is not None:
        scoring_weights.update(weights)

    points = {}
    # For each measurement in the scoring_weights, calculate the score by multiplying the measurement value by its corresponding weight
    for name in scoring_weights:
        value = measurements.get(name)
        if value is None:
            continue
        points[name] = value * scoring_weights[name]

    return sum(points.values()), points

# Takes a list of schedule options, and ranks them based on their scores calculated by the score_schedule function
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