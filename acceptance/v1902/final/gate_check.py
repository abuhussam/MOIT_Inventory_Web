"""Fail closed on missing, incomplete or mismatched external release evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re

GATES = {f'G{i:02d}' for i in range(1,13)}


def evaluate(manifest, directory, sha):
    if not re.fullmatch(r'[a-f0-9]{40}',sha):
        raise ValueError('Full source commit SHA required')
    reasons=[]
    if manifest.get('source_sha') != sha:
        reasons.append('source SHA mismatch')
    entries=manifest.get('gates',{})
    for gate in sorted(GATES):
        row=entries.get(gate,{})
        if row.get('status')!='PASS':
            reasons.append(f'{gate}: {row.get("status","NOT_RUN")}')
            continue
        if row.get('source_sha')!=sha or not row.get('evidence'):
            reasons.append(f'{gate}: missing or mismatched evidence')
            continue
        for artifact in row['evidence']:
            path=(directory/artifact.get('path','')).resolve()
            if not path.is_relative_to(directory.resolve()) or not path.is_file():
                reasons.append(f'{gate}: artifact missing or outside evidence directory')
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest()!=artifact.get('sha256'):
                reasons.append(f'{gate}: artifact digest mismatch')
    return reasons


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--sha',required=True)
    args=parser.parse_args()
    reasons=evaluate(json.loads(args.manifest.read_text(encoding='utf-8')),args.manifest.parent,args.sha)
    for reason in reasons:
        print(reason)
    print('NO-GO' if reasons else 'Evidence manifest structurally complete; independent review still required')
    raise SystemExit(1 if reasons else 0)


if __name__=='__main__':
    main()
