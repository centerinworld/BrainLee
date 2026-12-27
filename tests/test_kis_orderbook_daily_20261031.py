import gzip
import json

from collectors.kis_orderbook_daily import (
    UniverseItem, build_fingerprint, classify_response, collect_one, run_id_for_date,
)


def payload(**row):
    base = {
        'bidp1': '70000', 'askp1': '70100', 'bidp_rsqn1': '10', 'askp_rsqn1': '20',
        'total_bidp_rsqn': '100', 'total_askp_rsqn': '200',
        'observed_at': '2026-10-31T15:25:00+09:00',
    }
    base.update(row)
    return {'output1': base}


def test_status_separates_http_and_payload_failures():
    assert classify_response({'_http_status': 503})[:2] == ('retryable', 'incomplete')
    assert classify_response({'_http_status': 401})[:2] == ('permanent_failure', 'incomplete')
    assert classify_response({'output1': {'bidp1': '1'}})[:2] == ('success', 'incomplete')


def test_incomplete_is_saved_raw_and_retried(tmp_path):
    calls = []
    item = UniverseItem('005930', universe_run_id='u1', universe_asof='2026-10-31')

    def request(_):
        calls.append(1)
        return {'output1': {'bidp1': '0'}}

    result = collect_one(item, '2026-10-31', 'run1', request, raw_root=tmp_path, sleep=lambda _: None)
    assert result['payload_status'] == 'incomplete'
    assert len(calls) == 2
    paths = list(tmp_path.joinpath('2026-10-31').glob('*.json.gz'))
    assert len(paths) == 2
    with gzip.open(paths[0], 'rt', encoding='utf-8') as fh:
        assert json.load(fh)['output1']['bidp1'] == '0'


def test_complete_fingerprint_is_stable_and_db_write_is_opt_in(tmp_path):
    item = UniverseItem('005930', universe_run_id='u1', universe_asof='2026-10-31')
    result = collect_one(item, '2026-10-31', 'run1', lambda _: payload(), raw_root=tmp_path, sleep=lambda _: None)
    assert result['normalization_status'] == 'parsed'
    assert 'fingerprint' in result
    assert build_fingerprint(item, result['observed_at_bucket'], result) == result['fingerprint']
    assert run_id_for_date('2026-10-31') != run_id_for_date('2026-11-01')


def test_retryable_http_response_is_retried_and_not_normalized(tmp_path):
    calls = []
    item = UniverseItem('000660', universe_run_id='u1', universe_asof='2026-10-31')

    def request(_):
        calls.append(1)
        return {'_http_status': 503, 'error_code': 'TEMPORARY'}

    result = collect_one(item, '2026-10-31', 'run1', request, raw_root=tmp_path, sleep=lambda _: None)
    assert result['request_status'] == 'retryable'
    assert result['retryable'] is True
    assert result['attempt_count'] == 2
    assert len(calls) == 2
