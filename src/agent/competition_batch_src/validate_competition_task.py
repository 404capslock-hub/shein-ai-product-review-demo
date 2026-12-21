"""Validate one contest task and resolve its exact rule version from JSONL."""
import argparse, json, sys
from pathlib import Path
from competition_adapter import validate_audit_task, select_rule_version, build_execution_stub

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--task',type=Path,required=True)
    ap.add_argument('--rules-jsonl',type=Path,required=True)
    ap.add_argument('--output',type=Path)
    args=ap.parse_args()
    try:
        task=json.loads(args.task.read_text(encoding='utf-8-sig'))
        rules=[json.loads(line) for line in args.rules_jsonl.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        rule=select_rule_version(task,rules)
        result=build_execution_stub(task,rule)
        text=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(text,encoding='utf-8')
        else: print(text,end='')
        return 0 if result.get('execution_status')=='not_evaluated' else 2
    except Exception as exc:
        print(json.dumps({'execution_status':'error','label':None,'error_code':'INPUT_OR_RULES_ERROR','error':str(exc)},ensure_ascii=False),file=sys.stderr)
        return 2
if __name__=='__main__': raise SystemExit(main())
