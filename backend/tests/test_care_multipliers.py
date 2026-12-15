from copy import deepcopy
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlmodel import Session
from app.models import CareProfile, CareRecord
from app.utils.time import kst_now
from app.services.care_context_service import apply_care_context, build_care_snapshot
from app.services.care_timing_policy import POLICY_VERSION, timing_multiplier, context_multipliers
from app.services.child_profile_service import age_policy


@pytest.mark.parametrize('elapsed,expected',[(0,.1),(30,.1),(60,.2),(120,.4),(180,.7),(240,1),(300,1.2),(360,1.5),(480,1.5),(481,1)])
def test_meal_curve_knots_interpolation_and_stale_cutoff(elapsed, expected):
    assert timing_multiplier(elapsed,240,.1)==pytest.approx(expected)


@pytest.mark.parametrize('elapsed,expected',[(0,.5),(30,.5),(60,.6),(90,.7),(135,.85),(180,1),(225,1.2),(270,1.5)])
def test_sleep_curve(elapsed, expected):
    assert timing_multiplier(elapsed,180,.5)==pytest.approx(expected)


@pytest.mark.parametrize('elapsed,expected',[(0,.1),(30,.1),(45,.55),(60,1),(300,1)])
def test_no_pattern_only_uses_recent_record_and_never_amplifies(elapsed, expected):
    assert timing_multiplier(elapsed,None,.1)==pytest.approx(expected)


def test_short_sleep_weakens_suppression_without_extra_user_input():
    context={'minutesSinceWake':10,'lastSleepDurationMinutes':30,'typicalSleepDurationMinutes':90}
    assert context_multipliers(context)['sleep']==pytest.approx(5/6)
    context['lastSleepDurationMinutes']=5
    assert context_multipliers(context)['sleep']==1


@pytest.mark.parametrize('field,minutes,state,expected',[
    ('minutesSinceMeal',359,'feeding',1.495),
    ('minutesSinceMeal',360,'feeding',1),
    ('minutesSinceMeal',361,'feeding',1),
    ('minutesSinceWake',479,'sleep',1.5),
    ('minutesSinceWake',480,'sleep',1),
    ('minutesSinceWake',481,'sleep',1),
])
def test_expiration_boundaries(field,minutes,state,expected):
    context={field:minutes,'typicalMealGapMinutes':240,'typicalAwakeGapMinutes':180}
    assert context_multipliers(context)[state]==pytest.approx(expected)


def test_expired_record_does_not_disable_the_other_fresh_record():
    context={'enabled':True,'policyVersion':POLICY_VERSION,'minutesSinceMeal':360,
             'minutesSinceWake':225,'typicalAwakeGapMinutes':180}
    out=apply_care_context(result(),context)
    assert out['careContext']['recordFreshness']=={'feeding':'expired','sleep':'fresh'}
    assert out['careContext']['multipliers']['feeding']==1
    assert out['careContext']['multipliers']['sleep']==1.2
    context['minutesSinceWake']=480
    out=apply_care_context(result(),context)
    assert not out['careContext']['applied']
    assert out['topPredictions']==result()['topPredictions']
    context['recordedSleepingAtCapture']=True
    context['minutesSinceWake']=300
    assert context_multipliers(context)['sleep']==1


def result():
    return {'need':'feeding','emotion':'배고픔','confidence':.6,'normalOverride':False,'topPredictions':[
        {'need':'feeding','emotion':'배고픔','confidence':.6},
        {'need':'sleep','emotion':'졸림','confidence':.3},
        {'need':'care','emotion':'불편함','confidence':.06},
        {'need':'stable','emotion':'안정','confidence':.04}]}


def test_simultaneous_weights_normalize_once_and_preserve_model_snapshot():
    raw=result();original=deepcopy(raw)
    context={'enabled':True,'policyVersion':POLICY_VERSION,'minutesSinceMeal':20,
             'minutesSinceWake':10,'lastSleepDurationMinutes':90}
    adjusted=apply_care_context(raw,context)
    scores={row['need']:row['confidence'] for row in adjusted['topPredictions']}
    assert scores['feeding']==pytest.approx(.06/.31,abs=1e-6)
    assert scores['sleep']==pytest.approx(.15/.31,abs=1e-6)
    assert sum(scores.values())==pytest.approx(1,abs=2e-6)
    assert adjusted['need']=='sleep'
    assert raw==original and adjusted['careContext']['modelPrediction']['confidence']==.6
    assert adjusted['careContext']['scoreMethod']=='simultaneous_multiply_then_normalize'


def test_zero_scores_stay_zero_missing_candidates_are_not_created_and_old_policy_is_unchanged():
    raw=result();raw['topPredictions'][1]['confidence']=0
    context={'enabled':True,'policyVersion':POLICY_VERSION,'minutesSinceWake':270,'typicalAwakeGapMinutes':180}
    assert not apply_care_context(raw,context)['careContext']['applied']
    context['minutesSinceMeal']=10
    out=apply_care_context(raw,context)
    assert next(r for r in out['topPredictions'] if r['need']=='sleep')['confidence']==0
    context['policyVersion']='care-age-v2'
    assert apply_care_context(raw,context)['topPredictions']==raw['topPredictions']


@pytest.mark.parametrize('months,enabled',[(0,False),(1,True),(2,True),(3,True),(10,True),(36,False)])
def test_age_support_includes_one_to_three_months(months,enabled):
    assert age_policy(months)['timingEligible'] is enabled


def test_one_month_snapshot_actually_applies_recent_meal_and_stays_user_scoped(db):
    now=kst_now()
    with Session(db) as session:
        session.add(CareProfile(user_id=1,child_age_months=1,age_recorded_on=now.date()))
        session.add(CareRecord(id=str(uuid4()),user_id=1,kind='feeding',meal_type='milk',started_at=now-timedelta(minutes=20)))
        session.add(CareRecord(id=str(uuid4()),user_id=2,kind='feeding',meal_type='milk',started_at=now-timedelta(minutes=1)))
        session.commit()
        snapshot=build_care_snapshot(session,1,now)
        assert snapshot['ageMonths']==1 and snapshot['enabled']
        assert snapshot['minutesSinceMeal']==20
        out=apply_care_context(result(),snapshot)
        assert out['careContext']['multipliers']['feeding']==.1


def test_personal_patterns_exclude_night_and_short_clusters_and_retain_nap_duration(db):
    now=kst_now();day=now.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=1)
    with Session(db) as session:
        session.add(CareProfile(user_id=1,child_age_months=10,age_recorded_on=day.date()))
        for hour in [1,4,7,10,13,16,19]:
            session.add(CareRecord(id=str(uuid4()),user_id=1,kind='feeding',meal_type='meal',started_at=day+timedelta(hours=hour)))
        for hour in [6,9,12,15,18]:
            session.add(CareRecord(id=str(uuid4()),user_id=1,kind='sleep',started_at=day+timedelta(hours=hour),ended_at=day+timedelta(hours=hour+1)))
        session.commit();snapshot=build_care_snapshot(session,1,day+timedelta(hours=20),now=kst_now())
        assert snapshot['typicalMealGapMinutes']==180
        assert snapshot['typicalAwakeGapMinutes']==120
        assert snapshot['typicalSleepDurationMinutes']==60
