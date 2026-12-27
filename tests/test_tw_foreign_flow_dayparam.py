from unittest import mock

from collectors import asia_foreign_flow_collector as c


class _R:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


def test_requests_day_param_and_rejects_mismatched_date():
    ok = {"stat": "OK", "date": "20261120", "data": [["外資及陸資(不含外資自營商)", "1", "2", "-9,510,543,572"]]}
    with mock.patch.object(c.requests, "get", return_value=_R(ok)) as g:
        assert c._fetch_twse_day("20261120") == -9510543572.0
        assert g.call_args.kwargs["params"]["dayDate"] == "20261120"
    stale = dict(ok, date="20261125")  # TWSE returns the latest day when the date is ignored
    with mock.patch.object(c.requests, "get", return_value=_R(stale)):
        assert c._fetch_twse_day("20261120") is None
