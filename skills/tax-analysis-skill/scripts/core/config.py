"""运行配置与源注册表唯一权威：环境变量、SourceSpec、壳端口选择。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Config", "SourceSpec", "SOURCES", "pick_shell_port"]


class Config:
    """运行配置唯一权威：全部从环境变量读取，默认面向任意本机而非特定安装。"""

    DEFAULT_CDP_PORT = 9333
    DEFAULT_WEB_PORT = 8765
    DEFAULT_VERIFY_WEB_PORT = 8795
    DEFAULT_VERIFY_CDP_PORT = 9355
    DEFAULT_BOOTSTRAP_WEB_PORT = 8791
    DEFAULT_BOOTSTRAP_CDP_PORT = 9341

    @classmethod
    def cdp_port(cls) -> int:
        return int(os.environ.get("TAX_CDP_PORT") or cls.DEFAULT_CDP_PORT)

    @classmethod
    def cdp_endpoint(cls) -> str:
        return (os.environ.get("TAX_CDP_ENDPOINT")
                or f"http://127.0.0.1:{cls.cdp_port()}").rstrip("/")

    @classmethod
    def web_port(cls) -> int:
        return int(os.environ.get("TAX_WEB_PORT") or cls.DEFAULT_WEB_PORT)

    @classmethod
    def verify_web_port(cls) -> int:
        return int(os.environ.get("TAX_VERIFY_PORT") or cls.DEFAULT_VERIFY_WEB_PORT)

    @classmethod
    def verify_cdp_port(cls) -> int:
        return int(os.environ.get("TAX_CDP_PORT") or cls.DEFAULT_VERIFY_CDP_PORT)

    @classmethod
    def bootstrap_web_port(cls) -> int:
        return int(os.environ.get("TAX_BOOTSTRAP_WEB_PORT") or cls.DEFAULT_BOOTSTRAP_WEB_PORT)

    @classmethod
    def bootstrap_cdp_port(cls) -> int:
        return int(os.environ.get("TAX_BOOTSTRAP_CDP_PORT") or cls.DEFAULT_BOOTSTRAP_CDP_PORT)

    @classmethod
    def rank_profile(cls) -> str:
        """聚合排序 profile（后端开关，不暴露为界面控件）：TAX_RANK_PROFILE。

        缺省 guard_band（相关度档第一维 + 同档内废止件沉底护栏，见
        scripts/aggregate/rank_profile.py::RECOMMENDED_PROFILE）；设 TAX_RANK_PROFILE=legacy
        可逐位回退到旧版排序；其余实验 profile 见 rank_profile.PROFILES。
        非法值由 get_profile 报错，不做静默回退，避免灰度开关写错却以为已生效。
        """
        return (os.environ.get("TAX_RANK_PROFILE") or "").strip() or "guard_band"

@dataclass(frozen=True)
class SourceSpec:
    """单个源的静态描述：路径、权威层级、条数参数、页码基准与分组/能力属性。

    分组与展示属性均随注册表单点维护，供聚合层与 Web 层派生，避免多处硬编码清单。
    """
    name: str
    tier: str
    limit_flag: str = "-n"
    page_base: int = 0
    path: Path | None = None
    label: str = ""
    group: str = "law"                 # law / practice
    http_read: bool = True             # 支持纯 HTTP 详情正文读取
    cdp_background: bool = False       # 需 CDP 兜底后台取数
    official_interpretation: bool = False  # 列入官方解读白名单
    default_aggregate: bool = True     # 进入默认六源聚合
    fast_http: bool = False            # 支持进程内纯 HTTP 快通道取数（零 CDP 壳）

    @property
    def script_dir(self) -> Path:
        return self.path or (Path(__file__).resolve().parents[2] / "search_source" / self.name)

SOURCES: dict[str, SourceSpec] = {
    "chinatax": SourceSpec("chinatax", "T1", "-n", 0, label="国家税务总局",
                           official_interpretation=True, fast_http=True),
    "mof": SourceSpec("mof", "T1", "-n", 1, label="财政部",
                      official_interpretation=True, fast_http=True),
    "flk": SourceSpec("flk", "T1", "--size", 1, label="国家法律法规数据库",
                      official_interpretation=True, fast_http=True),
    "ctaxnews": SourceSpec("ctaxnews", "T2", "-n", 0, label="中国税务报", group="practice",
                           fast_http=True),
    "shui5": SourceSpec("shui5", "T4", "-n", 0, label="税屋", group="practice",
                        http_read=False, cdp_background=True),
    "wechat": SourceSpec("wechat", "T4", "-n", 0, label="微信公众号", group="practice",
                         http_read=False, cdp_background=True, fast_http=True),
    # 六源之外的备用源：广东省税务局（纯 HTTP，search5 同族，仅广东实证可解析）。
    # 单源精查可选；不进默认六源聚合（default_aggregate=False）。
    "local_tax": SourceSpec("local_tax", "T1", "-n", 0, label="广东省税务局",
                            http_read=False, default_aggregate=False),
}

def pick_shell_port(preferred=None, span=12, *, reusable=None, in_use=None):
    """统一壳端口选择：复用可用壳 → 沿用空闲首选端口 → 避让失效旧壳。

    reusable/in_use 由调用方注入（依赖倒置），避免 Config 依赖 shell 模块。
    """
    if reusable is None or in_use is None:
        raise ValueError("pick_shell_port 需要注入 reusable 与 in_use 探测函数")
    preferred = Config.cdp_port() if preferred is None else int(preferred)
    ok, _ = reusable(preferred)
    if ok:
        return preferred, True
    if not in_use(preferred):
        return preferred, False
    for port in range(preferred + 1, preferred + int(span)):
        if not in_use(port):
            os.environ["TAX_CDP_ENDPOINT"] = f"http://127.0.0.1:{port}"
            return port, False
    return preferred, False

