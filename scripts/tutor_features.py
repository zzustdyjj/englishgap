"""Explicit local operator switch. No default data directory and no public admin endpoint."""
import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--data-dir',required=True,help='Explicit application storage root')
    parser.add_argument('--account',required=True,help='owner or internal account UUID; not login name')
    parser.add_argument('--enable',nargs='*',default=[])
    parser.add_argument('--disable',nargs='*',default=[])
    args=parser.parse_args()
    root=Path(args.data_dir).resolve()
    if not root.is_dir():parser.error('Storage directory must already exist')
    os.environ['DATA_DIR']=str(root)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from app import tenant
    from app.db import init_db,SessionLocal
    from app.tutor.features import FEATURES,set_feature,feature_enabled
    if set(args.enable)&set(args.disable):parser.error('Cannot enable and disable the same feature')
    if (set(args.enable)|set(args.disable))-FEATURES:parser.error('Unknown feature')
    with tenant.scope(args.account):
        from app import config
        if not config.DB_PATH.exists():parser.error('This account database does not exist')
        init_db()
        with SessionLocal() as db:
            for name in args.enable:set_feature(db,name,True)
            for name in args.disable:set_feature(db,name,False)
            if feature_enabled(db,'voice_evidence') and not feature_enabled(db,'audio_control'):
                parser.error('voice_evidence requires audio_control')
            if feature_enabled(db,'audio_control') and not feature_enabled(db,'teaching_policy'):
                parser.error('audio_control requires teaching_policy')
            db.commit()
            print(json.dumps({name:feature_enabled(db,name) for name in sorted(FEATURES)}))


if __name__=='__main__':main()
