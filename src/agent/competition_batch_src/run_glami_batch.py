"""Run normalized GLAMI JSONL records through the existing image+text agent."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from shein_agent import load_local_env, run_audit


def main() -> int:
    load_local_env()
    parser=argparse.ArgumentParser()
    parser.add_argument('--input-jsonl', type=Path, required=True)
    parser.add_argument('--output-jsonl', type=Path, required=True)
    parser.add_argument('--provider', choices=('mock','api'), default='mock')
    parser.add_argument('--limit', type=int, default=10)
    args=parser.parse_args()
    args.output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    results=[]
    try:
        with args.input_jsonl.open(encoding='utf-8-sig') as stream:
            for line_no,line in enumerate(stream,1):
                if len(results)>=args.limit: break
                if not line.strip(): continue
                try:
                    product=json.loads(line)
                    if not isinstance(product,dict): raise ValueError('record must be a JSON object')
                    image_path=product.get('image_path')
                    if image_path and not Path(image_path).is_absolute():
                        product['_resolved_image_path']=str((args.input_jsonl.parent / image_path).resolve())
                    elif image_path:
                        product['_resolved_image_path']=image_path
                    results.append(run_audit(product,args.provider))
                except Exception as exc:
                    results.append({'status':'error','line':line_no,'error_type':type(exc).__name__,'error':str(exc)})
        args.output_jsonl.write_text(''.join(json.dumps(item,ensure_ascii=False)+'\n' for item in results),encoding='utf-8')
        summary={'status':'ok','count':len(results),'errors':sum(1 for x in results if x.get('status')=='error'),'output_jsonl':str(args.output_jsonl)}
        print(json.dumps(summary,ensure_ascii=False))
        return 1 if summary['errors'] else 0
    except Exception as exc:
        print(json.dumps({'status':'error','error_type':type(exc).__name__,'error':str(exc)},ensure_ascii=False),file=sys.stderr)
        return 2

if __name__=='__main__':
    raise SystemExit(main())
