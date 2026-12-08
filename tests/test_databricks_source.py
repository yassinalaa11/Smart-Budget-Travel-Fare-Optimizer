from dashboard.databricks_source import DatabricksSource


class FakeRunner:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def __call__(self, statement, params):
        self.calls.append((statement, params))
        return self.rows


def test_routes_are_built_from_flight_table():
    runner = FakeRunner([{"origin": "CAI", "destination": "DXB"}])
    source = DatabricksSource(runner, "workspace.smartfare")
    assert source.get("/api/v1/routes") == [{"route_id": "CAI-DXB", "origin_iata": "CAI", "destination_iata": "DXB"}]
    assert "workspace.smartfare.cai_international_flights" in runner.calls[0][0]


def test_route_values_are_passed_as_parameters():
    runner = FakeRunner([])
    source = DatabricksSource(runner)
    result = source.get("/api/v1/routes/CAI-LHR/booking-curve?source=auto")
    assert result["points"] == [] and result["route_id"] == "CAI-LHR"
    assert runner.calls[0][1] == {"origin": "CAI", "destination": "LHR"}


def test_unknown_paths_and_bad_route_ids_fall_back():
    source = DatabricksSource(FakeRunner([]))
    assert source.get("/api/v1/models/status") is None
    assert source.get("/api/v1/routes/CAI-DXB/departures") is None
    assert source.get("/api/v1/routes/x';drop/price-history") is None


def test_snapshot_limit_is_clamped():
    runner = FakeRunner([])
    DatabricksSource(runner).get("/api/v1/serpapi/flights?limit=999999")
    assert runner.calls[0][1] == {"limit": 5000}


def test_schema_name_is_validated():
    try:
        DatabricksSource(FakeRunner([]), "bad schema; drop")
    except ValueError:
        return
    raise AssertionError("expected ValueError")
