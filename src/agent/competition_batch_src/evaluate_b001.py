"""Run B001 rule inference against local smoke fixtures and report gold-set availability."""
import argparse,json,sys
from pathlib import Path
from b001_inference import infer_b001

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--rules',type=Path,default=Path('kb/b001_rule_specs.jsonl'))
 ap.add_argument('--cases',type=Path,default=Path('benchmarks/b001_smoke_cases.jsonl'))
 ap.add_argument('--gold',type=Path,default=Path('kb/b001_public_dev_labels.jsonl'))
 ap.add_argument('--output-dir',type=Path,default=Path('outputs/b001_eval'))
 args=ap.parse_args()
 specs=[json.loads(x) for x in args.rules.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
 by_version={x['rule_version']:x for x in specs}
 cases=[json.loads(x) for x in args.cases.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
 results=[]; correct=0
 for case in cases:
  pred=infer_b001(case['task'],case['facts'],by_version[case['task']['rule_version']])
  ok=pred.get('label')==case['expected_label'] and pred.get('applicability')==case['expected_applicability']
  correct+=int(ok)
  results.append({'case_id':case['case_id'],'prediction':pred,'expected_label':case['expected_label'],'expected_applicability':case['expected_applicability'],'correct':ok,'basis':case['basis'],'is_official_gold':False})
 gold=[json.loads(x) for x in args.gold.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
 args.output_dir.mkdir(parents=True,exist_ok=True)
 (args.output_dir/'smoke_predictions.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in results),encoding='utf-8')
 report={'smoke_test':{'passed':correct,'total':len(cases),'accuracy':correct/len(cases) if cases else None,'official_evaluation':False},'official_public_dev':{'gold_reference_rows':len(gold),'prediction_rows':0,'status':'blocked_missing_official_task_materials','metrics':None,'reason':'The supplied workbook includes B001 unit IDs and gold labels/reasons but no material images or full task inputs; prediction cannot be run.'}}
 (args.output_dir/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(report,ensure_ascii=False,indent=2))
 return 0 if correct==len(cases) else 1
if __name__=='__main__':raise SystemExit(main())
