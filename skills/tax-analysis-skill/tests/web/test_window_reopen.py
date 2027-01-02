"""回归：工具/原文浮窗关闭后再次点击须重新弹出；连续切换工具可反复打开。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from web.ui import original  # noqa: E402


class _ClosedEvent:
    """仿 pywebview Event：关闭后 is_set() 变 True，直到窗口被丢弃重建。"""

    def __init__(self):
        self._set = False

    def set(self):
        self._set = True

    def is_set(self):
        return self._set


class _FakeWindow:
    def __init__(self, title, url):
        self.title = title
        self.url = url
        self.events = type("Events", (), {"closed": _ClosedEvent()})()
        self.loaded = []
        self.shown = 0

    def load_url(self, url):
        self.url = url
        self.loaded.append(url)

    def show(self):
        self.shown += 1


def _api(monkeypatch):
    created = []

    def fake_create(title, url, **kw):
        win = _FakeWindow(title, url)
        created.append(win)
        return win

    monkeypatch.setattr(original.webview, "create_window", fake_create)
    monkeypatch.setattr(original.webview, "token", "tok", raising=False)
    return original.Api(base_url="http://127.0.0.1:8765"), created


def test_tool_window_reopens_after_close(monkeypatch):
    """关闭官网工具浮窗后再次点击，必须新建浮窗并加载新链接（旧实现静默失效）。"""
    api, created = _api(monkeypatch)
    first = "https://12366.chinatax.gov.cn/"
    second = "https://inv-veri.chinatax.gov.cn/"

    assert api.open_external(first, "tok") is True
    assert len(created) == 1 and created[0].url == first

    created[0].events.closed.set()  # 用户关闭浮窗

    assert api.open_external(second, "tok") is True
    assert len(created) == 2 and created[1].url == second
    assert created[0].loaded == []


def test_tool_window_switches_repeatedly_and_reuses_when_open(monkeypatch):
    """未关闭时复用同一浮窗切换链接；关闭后再开新窗，反复切换均能弹出。"""
    api, created = _api(monkeypatch)
    urls = ["https://12366.chinatax.gov.cn/", "https://fgk.chinatax.gov.cn/",
            "https://etax.chinatax.gov.cn/"]

    api.open_external(urls[0], "tok")
    api.open_external(urls[1], "tok")  # 未关闭：复用并切换链接
    assert len(created) == 1 and created[0].url == urls[1]
    assert created[0].loaded == [urls[1]]

    created[-1].events.closed.set()
    api.open_external(urls[2], "tok")
    assert len(created) == 2 and created[1].url == urls[2]

    created[-1].events.closed.set()
    api.open_external(urls[0], "tok")
    assert len(created) == 3 and created[2].url == urls[0]


def test_original_window_reopens_after_close(monkeypatch):
    """原文浮窗同样支持关闭后再次打开，不再复用已销毁的窗口。"""
    api, created = _api(monkeypatch)
    api.open_original("/original?title=%E5%A2%9E%E5%80%BC%E7%A8%8E%E6%B3%95", "tok")
    assert len(created) == 1 and "original" in created[0].url

    created[0].events.closed.set()
    api.open_original("/original?title=%E6%B6%88%E8%B4%B9%E7%A8%8E%E6%B3%95", "tok")
    assert len(created) == 2 and created[1].title == "消费税法"
