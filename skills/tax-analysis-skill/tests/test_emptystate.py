import json
from taxweb.ui import UI, _empty_state

def test_fetch_failed_without_error():
    # Simulate a fetch_failed scenario without _error
    data = {"keyword": "test", "result": {"_fetch_failed": "this request failed"}}
    result = _empty_state(data, result, had_items=False)
    # Should NOT show the "没有检索到" tail
    html = str(result)
    assert "没有检索到" not in html, "fetch_failed without _error should suppress tail"
    # Should show the _fetch_failed note
    assert "⚠️" in html, "should show warning"
    # Should show the _fetch_failed note in meta-rows
    assert "⚠️" in html, "should show _fetch_failed note"
    print("✓ fetch_failed without _error test passed")

def test_error_without_fetch_failed():
    # Simulate _error without _fetch_failed
    data = {"keyword": "test", "result": {"_error": "bad request"}}
    result = _empty_state(data, result, had_items=False)
    html = str(result)
    assert "⚠️ " + "bad request" in html, "should show _error note"
    # Should show the "没有检索到" tail
    assert "没有检索到" in html, "should show tail when _error present"
    print("✓ _error without _fetch_failed test passed")

if __name__ == "__main__":
    test_fetch_failed_without_error()
    test_error_without_fetch_failed()
    print("All tests passed!")