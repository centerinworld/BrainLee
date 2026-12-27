from scripts.review.refetch_major_reports_a_20261107 import decode_zip
import zipfile

def test_zip_ratio_parser(tmp_path):
    p=tmp_path/'001020.zip'
    with zipfile.ZipFile(p,'w') as z: z.writestr('doc.xml','10 대 1 무상감자 (주식병합)')
    assert decode_zip(p)['before']==10 and decode_zip(p)['after']==1
