from collectors.kis_trade_ticks import (
    KIS_H0STCNT0_FIELDS, KIS_REALTIME_TR_ID, TradeTick, aggregate_ticks,
    classify_response, collect_one, idempotency_key, normalize_tick,
    parse_kis_h0stcnt0_row, tick_fingerprint,
)


def test_request_and_payload_status_are_separate():
    assert classify_response({'_http_status': 503})[:2] == ('retryable', 'incomplete')
    assert classify_response({'_http_status': 401})[:2] == ('permanent_failure', 'incomplete')
    assert classify_response({'output': []})[:2] == ('success', 'incomplete')


def test_incomplete_is_retried_and_raw_is_not_overwritten(tmp_path):
    calls = []

    def request(_):
        calls.append(1)
        return {'output': []}

    result = collect_one('005930', '2026-10-31', 'run1', request, raw_root=tmp_path, sleep=lambda _: None)
    assert result['attempt_count'] == 2
    assert len(list((tmp_path / '2026-10-31').glob('*.json.gz'))) == 2
    assert len(calls) == 2


def test_fingerprint_and_sequence_keep_same_time_ticks_distinct():
    a = normalize_tick({'traded_at': '2026-10-31T09:00:00+09:00', 'price': '100', 'quantity': '2', 'sequence': '1'}, '005930')
    b = normalize_tick({'traded_at': '2026-10-31T09:00:00+09:00', 'price': '100', 'quantity': '2', 'sequence': '2'}, '005930')
    assert a and b
    fa, fb = tick_fingerprint(a), tick_fingerprint(b)
    assert fa != fb
    assert idempotency_key(a, fa)[-1] == '1'
    assert idempotency_key(b, fb)[-1] == '2'


def test_missing_side_is_not_inferred():
    tick = normalize_tick({'traded_at': '2026-10-31T09:00:00+09:00', 'price': 100, 'quantity': 2}, '005930')
    assert tick and tick.side is None
    bar = aggregate_ticks([tick])[0]
    assert bar['buy_volume'] is None and bar['sell_volume'] is None


def test_one_and_five_minute_bars_are_deterministic():
    ticks = [
        TradeTick('005930', '2026-10-31T09:00:10+09:00', 100, 2, side='BUY'),
        TradeTick('005930', '2026-10-31T09:00:40+09:00', 110, 3, side='SELL'),
        TradeTick('005930', '2026-10-31T09:01:00+09:00', 105, 1, side='BUY'),
        TradeTick('005930', '2026-10-31T09:05:00+09:00', 120, 1),
    ]
    one = aggregate_ticks(ticks, 1)
    five = aggregate_ticks(ticks, 5)
    assert one[0]['open'] == 100 and one[0]['close'] == 110 and one[0]['volume'] == 5
    assert one[0]['vwap'] == (100 * 2 + 110 * 3) / 5
    assert five[0]['trade_count'] == 3 and five[1]['open'] == 120


def test_kis_h0stcnt0_wire_row_maps_official_fields_and_session():
    row = ['005930', '090001', '70000'] + ['0'] * (len(KIS_H0STCNT0_FIELDS) - 3)
    row[12] = '25'       # CNTG_VOL
    row[13] = '1000'     # ACML_VOL
    row[14] = '70000000' # ACML_TR_PBMN
    row[-1] = '2'        # MARKET_CLS_CODE: regular session
    tick, envelope = parse_kis_h0stcnt0_row(row, trade_date='2026-11-02', received_at='2026-11-02T09:00:01+09:00')
    assert tick and tick.source == KIS_REALTIME_TR_ID
    assert tick.traded_at == '2026-11-02T09:00:01+09:00'
    assert tick.quantity == 25 and tick.cumulative_volume == 1000
    assert tick.market_session == '2'
    assert envelope['raw']['MKSC_SHRN_ISCD'] == '005930'

