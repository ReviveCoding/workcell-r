"""Bounded synthetic contract exercise, explicitly not ABC/PHT model training."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from .contracts import (calibrate_actuator_catalog, resolve_actuator_catalog,
    ActuatorSupportAttestation, catalog_fingerprint, calibrate_occupancy_residuals,
    TaskFrameTransform, corrected_occupancy_observation)


CATALOG=((.04,8.),(.10,8.),(.04,4.),(.10,4.))
CONFIG={'namespace':[20261126,1002,71],'calibration_parents':400,'test_parents':200,
    'coverage':.99,'catalog':CATALOG,'telemetry_noise_std':.3,
    'fixed_external_score_scale':.35,'abc_physical_residual_radius':.05,
    'scope':'bounded synthetic fixtures only; no real detector, PHT LSTM, hardware calibration or deployment validation'}


def probabilities(measured):
    logits=-.5*((measured[:,None]-np.arange(4)[None,:])/.35)**2
    logits-=logits.max(axis=1,keepdims=True)
    p=np.exp(logits);return p/p.sum(axis=1,keepdims=True)


def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    protocol={'config':CONFIG,'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'contracts_sha256':hashlib.sha256(Path(__file__).with_name('contracts.py').read_bytes()).hexdigest()}
    p=out/'protocol.json'
    if p.exists() or (out/'results.json').exists():
        raise ValueError('Preserve previous fixture outputs; choose a new empty output directory')
    p.write_text(json.dumps(protocol,indent=2)+'\n')
    rng=np.random.default_rng(np.random.SeedSequence(CONFIG['namespace']))
    n,m=CONFIG['calibration_parents'],CONFIG['test_parents']
    actual=rng.integers(0,4,n+m)
    sensor=actual+rng.normal(0,CONFIG['telemetry_noise_std'],n+m)
    prob=probabilities(sensor)
    cal=calibrate_actuator_catalog(prob[:n],actual[:n],CATALOG,[f'health-cal-{i}' for i in range(n)],
        model_id='fixed-synthetic-telemetry-score',evidence_id='bounded-synthetic-calibration',
        evidence_kind='synthetic_fixture',coverage=CONFIG['coverage'])
    records=[]
    for i in range(m):
        args=dict(probabilities=prob[n+i],calibration=cal,catalog=CATALOG,
            model_id='fixed-synthetic-telemetry-score',captured_at=1.,available_at=1.01,
            valid_until=5.,now=1.02,required_until=5.)
        default=resolve_actuator_catalog(**args)
        unverified=resolve_actuator_catalog(**args,allow_synthetic=True)
        # This exact support comes from the fixture's fixed plant definition. It
        # is an oracle external contract, deliberately not claimed as learned.
        att=ActuatorSupportAttestation(catalog_fingerprint(CATALOG),(int(actual[n+i]),),
            f'synthetic-fixed-plant-spec-{i}','synthetic_fixture',0.,5.)
        supported=resolve_actuator_catalog(**args,allow_synthetic=True,support_attestation=att)
        records.append({'test_parent':f'health-test-{i}','actual_model':int(actual[n+i]),
            'predicted_probabilities':prob[n+i].tolist(),'proposed_indices':unverified['proposed_indices'],
            'default_models':len(default['models']),'unverified_models':len(unverified['models']),
            'supported_indices':supported['applied_indices'],'supported_reason':supported['reason'],
            'proposed_includes_actual':int(actual[n+i]) in unverified['proposed_indices'],
            'supported_includes_actual':int(actual[n+i]) in supported['applied_indices']})
    # Corrected 3D centers with a declared physical radius, independently drawn
    # calibration and test points. This is a geometry contract fixture only.
    true=rng.normal(size=(n+m,3));direction=rng.normal(size=(n+m,3))
    direction/=np.linalg.norm(direction,axis=1,keepdims=True)
    residual=direction*rng.uniform(0,.05,n+m)[:,None]
    corrected=true+residual
    oc=calibrate_occupancy_residuals(corrected[:n],true[:n],[f'abc-cal-{i}' for i in range(n)],
        model_id='synthetic-corrected-center',evidence_id='synthetic-independent-center-calibration',
        evidence_kind='synthetic_fixture',coverage=CONFIG['coverage'])
    tr=TaskFrameTransform('camera','task',0,np.eye(4),0.,0.,1.01,5.,'synthetic-known-transform','synthetic_fixture')
    geometry=[]
    for i in range(m):
        args=dict(center=corrected[n+i],extent_radius=.1,calibration=oc,transform=tr,
            capture_id=f'abc-test-{i}',captured_at=1.,available_at=1.01,source_frame='camera',
            map_revision=0,map_id=0,model_id='synthetic-corrected-center',now=1.02,allow_synthetic=True)
        unsupported=corrected_occupancy_observation(**args)
        supported=corrected_occupancy_observation(**args,physical_residual_bound=.05,
            physical_support_evidence_id='synthetic-generator-residual-support',
            physical_support_evidence_kind='synthetic_fixture')
        err=float(np.linalg.norm(corrected[n+i]-true[n+i]))
        geometry.append({'parent':f'abc-test-{i}','residual_norm':err,
            'statistical_covered':bool(oc['radius'] is None or err<=oc['radius']),
            'uncertified_rejected':not unsupported['accepted'],
            'physical_bound_covered':bool(err+.1<=supported['observation'].error_radius+1e-12)})
    report={'scope':CONFIG['scope'],'calibration':cal,'actuator_test':records,
        'actuator_summary':{'n':m,
            'proposed_empirical_inclusion':float(np.mean([r['proposed_includes_actual'] for r in records])),
            'default_always_full_catalog':all(r['default_models']==4 for r in records),
            'uncertified_proposal_always_full_catalog':all(r['unverified_models']==4 for r in records),
            'supported_empirical_inclusion':float(np.mean([r['supported_includes_actual'] for r in records])),
            'supported_mean_catalog_size':float(np.mean([len(r['supported_indices']) for r in records])),
            'supported_narrowed':sum(len(r['supported_indices'])<4 for r in records),
            'support_is_oracle_fixed_plant_fixture_not_learned':True},
        'occupancy_calibration':oc,'occupancy_test':geometry,
        'occupancy_summary':{'n':m,'statistical_coverage':float(np.mean([v['statistical_covered'] for v in geometry])),
            'all_unsupported_rejected':all(v['uncertified_rejected'] for v in geometry),
            'all_physical_support_contained':all(v['physical_bound_covered'] for v in geometry)}}
    (out/'results.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k.endswith('summary') or k=='scope'},indent=2))
    return report


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',required=True)
    run(ap.parse_args().out)
