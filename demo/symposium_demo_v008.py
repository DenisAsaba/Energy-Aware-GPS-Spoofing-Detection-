"""Fast V008 demonstration calling the unchanged research detector modules.

No simulation, training, tuning, label editing or research-source writes occur.
Outputs are demonstration-only; accepted metrics are loaded as saved results.
"""
from __future__ import annotations
from pathlib import Path
import argparse,csv,json,hashlib,os,sys,time,uuid
sys.dont_write_bytecode=True
os.environ['PYTHONDONTWRITEBYTECODE']='1'
HERE=Path(__file__).resolve().parent
ASSETS=HERE/'demo_assets'
CONDITIONS=('normal','offset','jump','drift','map_valid')
def read_csv(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def locate_research():
    candidates=[]
    if os.environ.get('EV_GPS_RESEARCH_ROOT'):candidates.append(Path(os.environ['EV_GPS_RESEARCH_ROOT']))
    for base in (HERE,Path.cwd(),*HERE.parents):candidates.extend([base/'research',base/'Energy-Aware-GPS-Spoofing-Detection-',base])
    for root in candidates:
        if (root/'src/detection/m8_detector.py').is_file() and (root/'src/experiments/m10_phase4_adapters.py').is_file():return root.resolve()
    raise FileNotFoundError('Research source not found. Open the full V008 implementation package or set EV_GPS_RESEARCH_ROOT to the verified nested repository.')
def load_implementation():
    root=locate_research();sys.path.insert(0,str(root))
    from src.experiments.m10_phase4_adapters import predict,read_gps
    from src.detection.gps_only import extract_gps_features
    from src.detection.m8_detector import extract_m8_features
    from src.detection.m9_hybrid import align_and_fuse
    import src.detection.m8_detector as module
    if not Path(module.__file__).resolve().is_relative_to(root):raise RuntimeError('A different src package is already loaded. Restart the kernel/terminal and select the intended research root.')
    return root,predict,read_gps,extract_gps_features,extract_m8_features,align_and_fuse
def write_csv(path,records):
    fields=list(dict.fromkeys(k for r in records for k in r if not k.startswith('_')))
    with Path(path).open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(records)
def prediction_signature(rr):return [(float(r['time_s']),r['vehicle_id'],None if r.get('predicted_attack') in ('',None) else int(r['predicted_attack'])) for r in rr]
def run_demo(condition='jump',output_dir=None,include_fusion=False,quiet=False):
    start=time.perf_counter();root,predict,read_gps,extract,extract8,fuse=load_implementation()
    if condition not in CONDITIONS:raise ValueError('Unknown condition')
    target=Path(output_dir) if output_dir else HERE/'outputs'/('demo_'+time.strftime('%Y%m%dT%H%M%S')+'_'+uuid.uuid4().hex[:8])
    target.mkdir(parents=True,exist_ok=False)
    gps=ASSETS/condition/'gps_delivered.csv';settings=json.loads((ASSETS/'frozen_settings.json').read_text())['settings']
    observations=read_gps(gps);features=extract(gps);extended=extract8(gps,rolling_speed_window=settings['rolling_speed_window'])
    assert set(observations[0])=={'time_s','vehicle_id','gps_x_m','gps_y_m'}
    predictions={d:predict(gps,d,settings) for d in ('M5','M8')}
    for d,rr in predictions.items():
        write_csv(target/(d+'_predictions.csv'),rr)
        saved=read_csv(ASSETS/condition/(d+'_frozen_predictions.csv'))
        if prediction_signature(rr)!=prediction_signature(saved):raise AssertionError(d+' demonstration differs from its frozen prediction stream')
    # Only after predictions are saved may evaluation-only labels be read.
    labels=read_csv(ASSETS/condition/'evaluation_labels.csv');assert len(labels)==len(observations)
    event={}
    for d,rr in predictions.items():
        eligible=[(p,l) for p,l in zip(rr,labels) if p['eligible']]
        counts=dict(tp=0,tn=0,fp=0,fn=0)
        for p,l in eligible:
            assert (float(p['time_s']),p['vehicle_id'])==(float(l['time_s']),l['vehicle_id'])
            counts[{(1,1):'tp',(0,0):'tn',(0,1):'fp',(1,0):'fn'}[int(l['attack_active']),int(p['predicted_attack'])]]+=1
        event[d]={'eligible':len(eligible),'alarm_samples':sum(int(p['predicted_attack']) for p,l in eligible),**counts}
    fusion_rows=None
    if include_fusion:
        cfg=json.loads((ASSETS/'historical_m9_settings.json').read_text())
        fusion_rows=fuse(predictions['M5'],predictions['M8'],association_window=cfg['association_window'],clear_after_joint_clean=cfg['clear_after_joint_clean'])
        write_csv(target/'historical_M9_fusion.csv',fusion_rows)
    metrics=read_csv(ASSETS/'verified_overall_metrics.csv')
    sources=['src/detection/gps_only.py','src/detection/m8_detector.py','src/experiments/m10_phase4_adapters.py']+(['src/detection/m9_hybrid.py'] if include_fusion else [])
    report={'scope':'DEMONSTRATION ONLY: existing detectors executed on one saved GPS case; global metrics are saved canonical reconstruction, not a fresh campaign','condition':condition,'case':'heavy__m10_route_01','input_samples':len(observations),'representative_results':event,'matched_frozen_predictions':True,'source_root':str(root),'source_hashes':{s:digest(root/s) for s in sources},'gps_sha256':digest(gps),'elapsed_s':time.perf_counter()-start,'simulation_executed':False,'training_or_tuning':False,'historical_M9_executed':include_fusion}
    with (target/'DEMONSTRATION_RUN.json').open('x',encoding='utf-8') as f:json.dump(report,f,indent=2)
    if not quiet:
        print('V008 LIVE DETECTOR EXECUTION — demonstration data only')
        print('Research source:',root);print('GPS condition:',condition,'| Samples:',len(observations),'| Units: local network meters, seconds')
        print('Operational input columns:',', '.join(observations[0]));print('GPS example:',observations[min(90,len(observations)-1)])
        print('Actual derived feature example:',{k:extended[min(91,len(extended)-1)].get(k) for k in ('time_s','estimated_speed_mps','speed_change_mps','heading_change_deg','signed_acceleration_mps2','speed_consistency_mps')})
        for d,r in event.items():print(d,r,'| predictions match saved frozen stream')
        print('\nSAVED ACCEPTED OVERALL RESULTS — not generated by this one-case live execution')
        for r in metrics:print(r['detector'], 'accuracy='+r['accuracy_pct']+'%', 'precision='+r['precision_pct']+'%', 'recall='+r['recall_pct']+'%', 'F1='+r['f1_pct']+'%', 'normal FPR='+r['normal_only_fpr_pct']+'%')
        print('Majority accuracy: 89.642624%; attack recall: 0%. General energy savings were not demonstrated.')
        print('M9 is historical detector-output fusion, not physical sensor fusion or a required M10 routing component.')
        print('Output:',target);print(f'Actual in-process runtime: {report["elapsed_s"]:.3f} s')
    return {'report':report,'observations':observations,'features':features,'m8_features':extended,'predictions':predictions,'fusion':fusion_rows,'saved_overall_metrics':metrics,'output_dir':target}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--condition',choices=CONDITIONS,default='jump');p.add_argument('--output-dir',type=Path);p.add_argument('--include-fusion',action='store_true');args=p.parse_args();run_demo(args.condition,args.output_dir,args.include_fusion)
if __name__=='__main__':main()
