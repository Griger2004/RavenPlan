# This function utilizes heuristic scoring to evaluate a given schedule based on a set of measurements and weights
def score_schedule(measurements, weights=None):
    # Creates a copy of the default weights so that we are not modifying the original dictionary
    scoring_weights = DEFAULT_WEIGHTS.copy()
    # If weights are provided, update the scoring_weights with the new weights
    if weights is not None:
        scoring_weights.update(weights)

    points = {}
    # For each weight, calculate the points contributed by that measurement and store it in the points dictionary
    for name in scoring_weights:
        points[name] = measurements.get(name, 0) * scoring_weights[name]

    return sum(points.values()), points