"""A-103 DDL drift plan; dry-run only."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.review.build_field_verification_20261003 import UNVERIFIABLE_DDL
def main(): print({'mode':'dry-run','db_writes':0,'ddl_source':'build_field_verification_20261003.UNVERIFIABLE_DDL','required_reason_code':'UNVERIFIABLE_SOURCE_INCONSISTENT','alter_required_if_existing_check_is_old':True})
if __name__=='__main__': main()
