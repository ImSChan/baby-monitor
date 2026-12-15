"""Age-aware care context. Source guidance is not an hourly diagnostic rule.

Personal timing weights rescale existing model scores; no record creates a
label, a medical recommendation, or a training target. Version snapshots remain
unchanged after a parent edits/deletes a log.
"""
from copy import deepcopy
from datetime import datetime, timedelta
from statistics import median
import hashlib
import json
from sqlalchemy import text
from sqlmodel import select
from app.models import CareRecord, CareProfile
from app.utils.time import KST, kst_now

from app.services.child_profile_service import age_months, age_policy

from app.services.care_timing_policy import POLICY_VERSION, RECORD_VALIDITY_MINUTES, context_multipliers, number, record_freshness
SOURCES = ['https://www.childcare.go.kr/?menuno=429', 'https://www.childcare.go.kr/?menuno=431',
           'https://www.childcare.go.kr/?menuno=449', 'https://www.childcare.go.kr/?menuno=451',
           'https://www.cdc.gov/sleep/about/', 'https://www.who.int/health-topics/complementary-feeding',
           'https://www.nichd.nih.gov/health/topics/sleep/conditioninfo/how-much']


def to_kst(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('Timezone required')
    return value.astimezone(KST).replace(tzinfo=None)


def stamp(value):
    return value.replace(tzinfo=KST).isoformat() if value else None


def typical(gaps, minimum=90):
    # Engineering safeguards, NOT childcare.go.kr's recommended meal/wake times.
    valid = [gap for gap in gaps if minimum <= gap <= 360]
    return round(median(valid)) if len(valid) >= 4 else None


def build_care_snapshot(session, user_id, reference, allowed=True, now=None, respect_preference=True):
    now = now or kst_now()
    snapshot = {'policyVersion': POLICY_VERSION, 'ageMonths': None, 'asOf': stamp(reference),
                'sources': SOURCES, 'enabled': False, 'reason': 'capture_time_unknown',
                'recordedSleepMinutes24h': None, 'sleepCoverage': 'not_confirmed'}
    if not allowed:
        return snapshot
    if respect_preference and session.get_bind().dialect.name == 'postgresql':
        session.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': 910000000 + user_id})
    profile = session.get(CareProfile, user_id)
    months = age_months(profile, reference)
    policy = age_policy(months)
    snapshot.update(ageMonths=months, ageEstimated=months is not None, agePolicy=policy)
    if respect_preference and profile and not profile.context_enabled:
        return {**snapshot, 'reason': 'parent_disabled'}
    if reference > now + timedelta(minutes=2) or reference < now - timedelta(days=30):
        return {**snapshot, 'reason': 'capture_time_out_of_range'}
    rows = session.exec(select(CareRecord).where(CareRecord.user_id == user_id,
        CareRecord.deleted_at == None, CareRecord.started_at <= reference,
        CareRecord.started_at >= reference - timedelta(days=14), CareRecord.created_at <= now)
        .order_by(CareRecord.started_at.desc(), CareRecord.id).limit(3000)).all()
    rows = list(reversed(rows))
    if not rows:
        return {**snapshot, 'reason': 'no_records'}
    # Never compare habits across developmental stages, or combine milk/solid intervals.
    same_stage = [r for r in rows if age_policy(age_months(profile, r.started_at))['stage'] == policy['stage']]
    same_stage_ids = {r.id for r in same_stage}
    meal_types = {'milk'} if months is not None and months < 6 else {'milk', 'meal'}
    meals = [r for r in same_stage if r.kind == 'feeding' and r.meal_type in meal_types]
    if meals:
        meals = [r for r in meals if r.meal_type == meals[-1].meal_type]
    sleeps = [r for r in rows if r.kind == 'sleep' and r.ended_at]
    ended = [r for r in sleeps if r.ended_at <= reference and r.id in same_stage_ids]
    def daytime(a, b):
        return a.date() == b.date() and 6 <= a.hour < 22 and 6 <= b.hour < 22
    meal_gaps = [(b.started_at - a.started_at).total_seconds() / 60 for a, b in zip(meals, meals[1:])
                 if daytime(a.started_at, b.started_at)]
    awake_gaps = [(b.started_at - a.ended_at).total_seconds() / 60 for a, b in zip(ended, ended[1:])
                  if daytime(a.ended_at, b.started_at)]
    sleep_durations = [(r.ended_at-r.started_at).total_seconds()/60 for r in ended
                       if daytime(r.started_at, r.ended_at) and 15 <= (r.ended_at-r.started_at).total_seconds()/60 <= 180]
    last_meal, last_sleep = meals[-1] if meals else None, ended[-1] if ended else None
    start = reference - timedelta(hours=24)
    # Sum the union, never double-count even if legacy rows overlap.
    intervals = sorted((max(start, r.started_at), min(reference, r.ended_at)) for r in sleeps
                       if r.ended_at > start and r.started_at < reference)
    merged = []
    for a, b in intervals:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    timing = {
        'minutesSinceMeal': round((reference-last_meal.started_at).total_seconds()/60) if last_meal else None,
        'minutesSinceWake': round((reference-last_sleep.ended_at).total_seconds()/60) if last_sleep else None,
    }
    return {**snapshot, 'enabled': policy['timingEligible'],
        'recordFreshness': record_freshness(timing), 'recordValidityMinutes': dict(RECORD_VALIDITY_MINUTES),
        'reason': 'child_age_missing' if months is None else ('records_available' if policy['timingEligible'] else 'age_timing_not_supported'),
        'lastMealAt': stamp(last_meal.started_at) if last_meal else None,
        'minutesSinceMeal': round((reference - last_meal.started_at).total_seconds() / 60) if last_meal else None,
        'lastSleepEndedAt': stamp(last_sleep.ended_at) if last_sleep else None,
        'minutesSinceWake': round((reference - last_sleep.ended_at).total_seconds() / 60) if last_sleep else None,
        'lastSleepDurationMinutes': round((last_sleep.ended_at - last_sleep.started_at).total_seconds() / 60) if last_sleep else None,
        'recordedSleepingAtCapture': any(r.started_at <= reference < r.ended_at for r in sleeps),
        'typicalSleepDurationMinutes': round(median(sleep_durations)) if len(sleep_durations) >= 4 else None,
        'typicalMealGapMinutes': typical(meal_gaps), 'typicalAwakeGapMinutes': typical(awake_gaps),
        'recordedSleepMinutes24h': round(sum((b-a).total_seconds()/60 for a,b in merged)),
        'recordCount': len(rows), 'recordSetHash': hashlib.sha256(json.dumps(
            [(r.id, r.revision) for r in rows], separators=(',', ':')).encode()).hexdigest()}


def apply_care_context(result, snapshot):
    output = deepcopy(result)
    context = deepcopy(snapshot or {'policyVersion': POLICY_VERSION, 'reason': 'snapshot_missing', 'enabled': False})
    context.pop('recordVersions', None)  # full snapshot is private request metadata
    context['recordFreshness'] = record_freshness(context)
    context['recordValidityMinutes'] = dict(RECORD_VALIDITY_MINUTES)
    context.update({'applied': False, 'winnerChanged': False, 'adjustments': [],
        'modelPrediction': {key: deepcopy(result.get(key)) for key in ('emotion','need','confidence','topPredictions')}})
    output['careContext'] = context
    if not context.get('enabled') or context.get('policyVersion') != POLICY_VERSION:
        return output
    if result.get('normalOverride') or result.get('need') == 'stable':
        context['skipReason'] = 'model_stability_preserved'
        return output
    candidates = deepcopy(result.get('topPredictions') or [])
    multipliers = context_multipliers(context)
    context['multipliers'] = {key: round(value, 6) for key, value in multipliers.items()}
    # Only rescale recorded model candidates. A care record cannot create a label.
    if (not candidates or any(row.get('need') not in multipliers or
            number(row.get('confidence')) is None or not 0 <= row['confidence'] <= 1
            for row in candidates) or len({row['need'] for row in candidates}) != len(candidates)):
        context['skipReason'] = 'invalid_model_scores'
        return output
    original_total = sum(row['confidence'] for row in candidates)
    weighted_total = sum(row['confidence'] * multipliers[row['need']] for row in candidates)
    if original_total <= 0 or weighted_total <= 0:
        context['skipReason'] = 'invalid_model_scores'
        return output
    if not any(row['confidence'] > 0 and abs(multipliers[row['need']]-1) > 1e-9 for row in candidates):
        context['skipReason'] = 'insufficient_timing_or_model_evidence'
        return output
    for candidate in candidates:
        key, base = candidate['need'], candidate['confidence']
        normalized_base = base / original_total
        adjusted = round(base * multipliers[key] / weighted_total, 6)
        candidate.update(confidence=adjusted, modelConfidence=base,
                         timingMultiplier=round(multipliers[key], 6))
        if multipliers[key] != 1 and base > 0:
            direction = '낮추는' if multipliers[key] < 1 else '높이는'
            label = '식사' if key == 'feeding' else '수면'
            reason = f'{label} 시간 기록으로 해당 상태의 비중을 {direction} 배율 ×{multipliers[key]:.2f}를 적용했어요.'
            context['adjustments'].append({'need': key, 'multiplier': round(multipliers[key], 6),
                'modelScore': base, 'normalizedModelScore': round(normalized_base, 6),
                'adjustedScore': adjusted, 'delta': round(adjusted-normalized_base, 6), 'reason': reason})
    candidates.sort(key=lambda row: (row['confidence'], row['need'] == result.get('need')), reverse=True)
    best = candidates[0]
    context['applied'] = True
    context['scoreMethod'] = 'simultaneous_multiply_then_normalize'
    context['winnerChanged'] = best.get('need') != result.get('need')
    output.update({key: best[key] for key in ('emotion','need','confidence','message') if key in best})
    output['topPredictions'] = candidates
    output['fusion_method'] = f"{result.get('fusion_method', 'model')}+{POLICY_VERSION}"
    return output
