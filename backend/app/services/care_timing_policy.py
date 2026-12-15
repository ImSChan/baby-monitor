"""Engineering score weights, not clinical hunger/sleep probabilities."""
import math

POLICY_VERSION = 'care-time-multiplier-v3'
RECORD_VALIDITY_MINUTES = {'feeding': 360, 'sleep': 480}


def interpolate(minutes, points):
    if minutes <= points[0][0]:
        return points[0][1]
    for (start, low), (end, high) in zip(points, points[1:]):
        if minutes <= end:
            return low + (high - low) * (minutes - start) / (end - start)
    return points[-1][1]


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def record_freshness(context):
    statuses = {}
    for state, field in [('feeding', 'minutesSinceMeal'), ('sleep', 'minutesSinceWake')]:
        minutes = number(context.get(field))
        statuses[state] = ('missing' if minutes is None or minutes < 0 else
                           'expired' if minutes >= RECORD_VALIDITY_MINUTES[state] else 'fresh')
    return statuses


def timing_multiplier(minutes, baseline, recent):
    minutes, baseline = number(minutes), number(baseline)
    if minutes is None or minutes < 0:
        return 1.0
    # Short clusters/night gaps must not become a full personal timing curve.
    if baseline is None or not 90 <= baseline <= 360:
        # One recent record is sufficient for short-lived suppression only.
        # With no personal baseline, recover smoothly to neutral at 60 minutes.
        return interpolate(minutes, [(0, recent), (30, recent), (60, 1.0)])
    if minutes > max(480, baseline * 2):
        return 1.0  # missing later records must not imply endless amplification
    return interpolate(minutes, [
        (0, recent), (30, recent), (baseline * .5, .4 if recent == .1 else .7),
        (baseline * .75, .7 if recent == .1 else .85),
        (baseline, 1.0), (baseline * 1.25, 1.2), (baseline * 1.5, 1.5),
    ])


def context_multipliers(context):
    freshness = record_freshness(context)
    meal = (timing_multiplier(context.get('minutesSinceMeal'), context.get('typicalMealGapMinutes'), .1)
            if freshness['feeding'] == 'fresh' else 1.0)
    sleep = 1.0
    if freshness['sleep'] == 'fresh' and not context.get('recordedSleepingAtCapture'):
        sleep = timing_multiplier(context.get('minutesSinceWake'), context.get('typicalAwakeGapMinutes'), .5)
        duration = number(context.get('lastSleepDurationMinutes'))
        typical = number(context.get('typicalSleepDurationMinutes'))
        if sleep < 1:
            # A brief nap must not erase a strong sleepy classification.
            if duration is None or duration < 15:
                sleep = 1.0
            elif typical and typical > 0:
                sleep = 1 + (sleep - 1) * min(1, duration / typical)
    return {'feeding': meal, 'sleep': sleep, 'care': 1.0, 'stable': 1.0}
