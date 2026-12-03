# 中国税务报网络报（数字报）的形状与实测读数

本文件只记实测到的形状。读数来自两轮：**2026-11-24 那八轮只读探针**（脚本与原始输出留在 `D:\DeepSeek Harness WorkSpace\.tmp-inspect\netpaper-probe23*.txt`）与 **2026-11-26 那一轮复跑**（六把 `probe41a`–`probe41f`，约 90 次请求，逐把读数落 `.tmp-inspect\probe41*-run.txt`，页面存证 `netpaper-node06-20261125.pdf`）。工作流在 `search_source/netpaper/SKILL.md`。

## 一、地址形状与出版日历

- **这一站与第六源是两台主机。** `www.ctaxnews.net.cn` 是中国税务报的报纸电子阅览版（方正数字报）；`www.ctaxnews.com.cn` 是中国税网（见 `search_source/ctaxnews/`）。两边模板不共用：`.com.cn` 的正文在 `<article>` / `article-main`，`founder-content` 与 `newsdetatext` 全不存在；数字报反过来——`founder-content`、`newsdetatext` 在，`<article>` 不在。抽取器绝不能互相复用。
- 版面页：`https://www.ctaxnews.net.cn/paper/pc/layout/YYYYMM/DD/node_NN.html`（**带日段**）。裸月段与缺日段的写法实测 403/404；2026-11-26 复量：带日段 200／36,192 字节，裸月段与缺日段各 404／353 字节，一字不差。
- 文章页：`…/paper/pc/con/YYYYMM/DD/content_<id>.html`（是 `con/`，不是 `layout/`）。版面页里的 href 是 `../../../con/…`（**三级上跳**），必须按版面页 URL 做 base 解析；写成两级会拼出 `/paper/pc/layout/con/…`，实测 404。
- 每天版面数恒定 8（node_01..08），但**栏目名逐日漂移**：11-17 的第 6 版是「税案传真」、11-18 是「税务研究」、11-20 是「实践探索」。所以栏目只能从页面「第NN版：xxx」字面现读，绝不按版面号硬编。2026-11-26 八版现读：11-25＝`税收要闻/要闻/税务新闻/税务新闻/财税理论专刊/实践探索/税务研究/博览`，11-23＝`税收要闻/要闻/税务新闻/税务新闻/税收文化专刊/新青年/税史春秋/税苑`，11-24＝`税收要闻/要闻/税务新闻/广告/税收法治专刊/税案传真/法治视点/税收诚信`。
- **同一天可以有两个版面同名**（11-23 与 11-25 的 node_03 与 node_04 都叫「税务新闻」）。⇒ 按栏目名反推版面号一定会撞，只能版面号与名字各记各的。这条是 2026-11-26 量到的，上一轮没记。
- **node_04 可以是「广告」版**（11-24 那一期），那一版整版只 2 篇：1 篇真稿（3,574 字）+ 1 篇图片稿（正文 0 字）。⇒ 「按版面号取当天要闻」这条路会撞进广告版。
- 出版日历：30 天连扫第 1 版，200 共 18 天，周几分布 Mon5 / Tue5 / Wed4 / **Thu0** / Fri4 / Sat0 / Sun0。周四、周六、周日实测不发报。**404 是"当天没出报"这条日历事实，不是取数失败**，代码里落成 `no-issue` 一档，别让它冒充当页失败。2026-11-26 复量 11-01..11-30：出报 15 天＝`25,24,23,20,18,17,16,13,11,10,9,6,4,3,2`，未出 15 天＝`30,29,28,27,26,22,21,19,15,14,12,8,7,5,1`；本轮这 15 天里周四／周六／周日一枚都不在 200 之列，与旧记同向。**这条缺口 2026-11-30 由期次清单补上**（清单见第三节）：202611 的 16 期＝`02,03,04,06,09,10,11,13,16,17,18,20,23,24,25,27`、202610 的 13 期、202512 的 19 期，三个月的星期分布都只有 Mon/Tue/Wed/Fri，**周四／周六／周日停刊连验三月**，不再依赖 2026-11-24 那一轮的读数。
- 首页 `http(s)://www.ctaxnews.net.cn/` 回 585 字节壳页（一段 UA 分流 JS），真正的入口是 `/paper/pc/layout/`。

## 二、抽取：正文、标题与图片稿

- **正文在 `<founder-content>…</founder-content>` 里**，实测当天 43 篇全部取到（53~3509 字）。`<div class="newsdetatext">` 那层是壳，直接从它取只拿到十来个字。
- 标题有三种摆法，实测 43/43 全中且互不排斥：`<!--enpproperty … <title>x</title>/enpproperty-->` 注释块、`<h3>`、`<div class="newsdetatit">`。**enpproperty 是注释体**，正则锚点不能带尖括号。
- 元信息同在那块注释里：`<date>`、`<author>`、`<id>`、`<nodeid>`、`<nodename>`、`<siteid>`、`<url>`、`<keyword>`。
- **图片稿**（当天 14/43）：`founder-content` 里的正文为空，`<title>` 是「一版图一」这类占位名，真正可读的字在 `<div class="pic">` 里的图注 `<p>`。本源把它们标 `_image_piece` 并把图注当 content 交回；聚合与判重都不该拿占位名当标题。
- 版面页与文章页的**响应头不带 charset**（`Content-Type: text/html`），`requests` 于是按 ISO-8859-1 解 ⇒ 直接用 `r.text` 判中文锚，一枚都判不中（2026-11-26 亲测：版面页 `r.text` 里「税收要闻」False、「第01版」False，而同一份 `r.content` 按 utf-8 解 True）。生产 `_http_get` 已经把这类响应补成 utf-8，**复测必须走 `_http_get`，别自己拿 requests 读 `.text` 再判中文**。
- **整版 PDF：版面页每版挂一枚，址在 `data-url` 上**（2026-11-26 量到，改写此前那句假话）。逐字形状：

  ```html
  <em>第01版：税收要闻</em>
  <a href="javascript:;" class="pdf-btn" onclick="downloadPDF(this)"
     data-url="../../../att/202611/25/c963147d-a52a-4509-a201-861d4308ad79.pdf"
     target="_self"></a>
  <span class="download-warning">您没有下载权限</span>
  ```

  - 覆盖度：三天 × 八版 **24/24 每版恰一枚**，全部 `200` / `application/pdf` / 头字节 `%PDF`；最小 844,149 字节（11-25 node_06）、最大 5,236,296 字节（11-24 node_04 那版广告）。全量下过最小那枚验完整性：Content-Length 与实际字节相符、尾含 `%%EOF`。
  - **址不可预测**：文件名是 uuid4，逐版互不相干。三种直觉拼法（`…/att/202611/25/node_01.pdf`、`/att/202611/25/<uuid>.pdf`、`/paper/att/…`）实测**全 404／353 字节** ⇒ 只能现读版面页的 `data-url`，不许猜。
  - 文章页确实没有：三篇样本里 `data-url` 0 枚、`att/` 字样 0 处 ⇒ PDF 只在版面页。
  - **那句「您没有下载权限」不拦 HTTP**：前端 `downloadPDF(obj)` 只在 `hasAuthorize` 为真时才 `window.open(data-url)`，否则弹提示；权限判定走 `GET <xyUrl>/amuc/api/read/ifAccess`（带 `mid_fouNder` 这枚 SSO cookie 当 uid）。干净会话（`session.cookies` 数 0）直取该址实测 **200 / `%PDF`** ⇒ 页面上那行文案不是取不到的证据。
  - 本层**只交回链接、不下载**：一版 0.8～5.2MB×8，且本机没有可用的 PDF 文本层解析器（`references/source_defects.md` 记过这台机器只有 pdfplumber 解得动、`pypdf`/`fitz` 未装、Read 工具读 PDF 因缺 poppler 必失败）。
  - 生产落点：`scripts/engines/tax_paper.py` 的 `_PDF_DATA_URL_RE` / `_edition_pdf(node_html, base_url)`；`fetch_edition` 交回的字典多一枚 `pdf_url`（读不到是空串，不猜）。
  - 此前这句是**假话**（2026-11-24 记）：「版面页与文章页都没有任何 `.pdf` 链接」。它的成因是只扫了 `href` 与 `src` 两类属性——版面页里 `.pdf` 字样其实有 3 处（CSS 类名 `.pdf-btn`、上面那枚 `data-url`、JS 里的 `$('.pdf-btn')`），`href` 含 .pdf 与 `src` 含 .pdf 才各是 0。**教训已固化成用例**：`test_href_and_src_alone_would_have_missed_it` 与 `test_the_css_and_js_mentions_are_not_a_link`。「报纸=有 PDF 版」这个常识这次站得住，只是它挂在 `data-*` 上。
- `/paper/pc/rss/`、`rss.xml`、`node_01_print.html` 全 404（2026-11-26 复量同数：404／353 字节）。

## 三、站内检索没有，但哪天出报有清单

- 版面页里的检索表单指向 `https://180.76.243.174:8081/servlet/SearchServlet.do`（POST，字段 `contentKey` + hidden `op=single`/`siteID`/`sort=date`）。**这枚接口五种打法全灭**：https（verify  True/False 都试）、根路径、GET 参数四路全是 `SSLError(SSLEOFError(8, '[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1032)'))`；http 明文回 502、0 字节。不是证书配对问题，是 TLS 被直接掐断。2026-11-26 复打五路，仍是同一组读数。
- 当天版面页 19 枚 `<script src>` 全抓下来逐枚看过，唯一接口线索是 `common.js` 里的 `https://sso.ctaxnews.net.cn:9080/SSOv2/`——那是登录口，不是检索（2026-11-26 复量该址 200／14,385 字节）。版面页里另外那枚 `/amuc/api/read/ifAccess` 是下载权限判定，不是检索。

- **检索接口 2026-11-30 复打：死法变了。** 此前记的是 TLS 被掐（`SSLEOFError(8, UNEXPECTED_EOF_WHILE_READING)`）与 http 明文 502／0 字节；本轮 socket 直接 `TimeoutError: timed out`、浏览器侧 `net::ERR_CONNECTION_TIMED_OUT`——**从握手期失败恶化成 TCP 层不通**。这一档只改「怎么死」，不改「不可用」这个结论，`search_paper` 仍不许依赖它。
- **但「哪天出报」有清单，此前那句「没有版面清单 API」是错的（2026-11-30 改口）**：`GET /paper/pc/layout/YYYYMM/period.xml` 回整月期次表。逐字形状（`202611` 实测 200／3,162 字节）：

  ```xml
  <?xml version="1.0" encoding="UTF-8"?>

  <periodlist>
    <period id="02">
      <paper_id>1</paper_id>
      <period_date>2026-11-02</period_date>
      <period_name>2026-11-02</period_name>
      <front_page>node_01.html</front_page>
    </period>
  ```

  **期次日期在 `<period_date>` 子元素里，不是属性**——按 `period_date="…"` 写正则解出来是 0 枚（本轮踩过）。`paper_id` 恒 `1`、`front_page` 恒 `node_01.html`、`period_name` 16/16 与日期同串。
- 读数：202611＝200／16 期、202610＝200／13、202609＝200／17、202512＝200／19（**2026-12-02 复看：202611 已变 17 期**——站点把 11-30 那期补上了；同一轮 202612＝200／2 期＝12-01、12-02。清单会长，别把某轮枚数当定值，判据只看「不列＝没报」这条方向）；**202612／202613／000000 各 404／0 字节**——未来月与非法月都是 404，不是 500 也不是空表，所以「过去的月份回 404」只能读成**档案读不到**，不能读成那个月一枚报都没有（`list_period_dates` 对这两种 404 分别交回 True／False，兜底路径不同）。
- **清单只列已经出报的日子**：06:15 取 202611 清单时它既不列 11-30 也不列 11-28，06:16 取 11-30 版面页正是 404——两件事一致，所以「清单不列这天」可以直接当「这天没报」用；**反过来不行**（当天正在上版时可能清单已列而版面还没好，那种日子扫到 404 由 `fetch_edition` 的 `no-issue` 一档接住）。凌晨扫必然全 404，**「今天不出报」与「今天还没上版」这两种成因这份清单分不开**，别把它读成站点承诺。
- **为什么历轮没发现它**：这枚 xml 是版面页运行时的一枚 XHR，**不在版面 HTML 里**。历轮按「19 枚静态 `<script src>` 逐枚看过」取证，天然扫不到它。同理那 19 枚也不是脚本全集——`…/static/js/foundermbduba.min.js`（184,644 字节）是运行时插进来的，只在浏览器动态面里出现。**写「这站没有某类接口」这种否定断言之前，先跑一次带网络面的探针（`pw.mjs reverse` 的 `report.requests`）看动态面**，只看静态 HTML 会漏。逐串扫过动态面：`SearchServlet`／`contentKey`／`searchkey` 仍零命中 ⇒ 「检索接口没有、唯一接口线索是 SSO 登录口」这条至今成立。
- 生产落点：`scripts/engines/tax_paper.py` 的 `PERIOD_URL`／`_PERIOD_DATE_RE`／`list_period_dates`／`_period_window`；`days_with_issue` 与 `search_paper` 都先问清单（30 天窗口 30 发 → 1～2 发），**清单读不到就退回逐日扫**——一条优化不许变成新的单点。
- 因此 `search_paper` 的成本是「天数 × 版面数」再加命中的文章页；`fetch_edition` 有六小时缓存，全绿与 `no-issue` 都落缓存，**partial 不落**（半张版面钉六小时等于把一次抖动固化成六小时的错读数）。
- **`_status` 是四档不是一档**（`tax_paper.fetch_edition`）：`""`＝全绿；
  `no-issue：<日期> 当天没出报（版面页 404）`＝404 是**出版日历**不是失败，周四／周六／周日
  整站不发，读成失败会天天误报；`partial｜N 篇取到、M 篇没取到：…`＝版面到了个别文章页失手，
  lost 逐枚点名；`failed｜…`＝日期形状不认（只收两式）或版面页本身没取到。
  `search_paper` 出口里的 `partial｜…` 是把逐日这些档拼起来的，`total` 恒为 `null`
  （没有站内计数，报数会把"扫了几天"当成"库里共几条"）。
- **这一源没有可用的站内检索**：关键词只能靠逐日扫版面。接口复活判据见第五节末行；
  通了之后 `search_paper` 应先问站内、扫版面退为兜底。

## 四、与第六源的重叠裁定（为什么不进聚合）

- 可比 29 枚（图片稿占位名已排除），用三式去 .com.cn 检索（`match=title` 原样带标点 / `q=` 原样整串 / `q=` 前 12 字），判据取标题字面互相包含：**同稿仅 6 枚、定位不到 23 枚**（命中率 20.7%）。
- **反证**：取三式全空的 8 枚，拿专名（即墨税务、邗江税务、福建税务、雄安新区离境…）配 11-20..11-24 日期窗全文检索，**八枚全 `total=0`** ⇒ 数字报大面积独占，不是"第六源已经装着同一堆料"。
- 证据强度如实记：单日样（2026-11-24），且 `.com.cn` 的 `q` 不分词、按整串匹配，使"搜不到"不等于"库里必无"；但专名反证足以坐实独占这件事的方向。

- 这一节 **2026-12-02 已扩样重做**（上面两条原读数留着作对照）。扩样＝两天 × 三版
  （2026-11-24 与 2026-12-01 × 头版／税务全版／实务版）。版面页一天只三发：
  `<a class="td*">` 的锚文本就是文章标题，排掉「六版图一」这类占位图题即可，
  可比标题 **25 枚**；检索仍三式（A `match=title` 原样带标点／B `q=` 整串／
  C `q=` 前 12 字，先打 A、C，两式都空才补 B），判据不变（去空白与中文标点后
  标题字面互相包含）。实发 67 发，另 9 发做下面两条反证。
  ⇒ 同稿 **8 枚／定位不到 17 枚＝32.0%**（单日样那轮 6/29＝20.7%；两轮都只是
  「这几天这几版的样」，都不是站场重叠率）。
- **支撑「不进聚合」的重心换到按版次拆开那一维**：头版 **6/10＝60%**、税务全版
  **2/7＝29%**、实务版 **0/8＝0%**。⇒ 重叠集中在**要闻版**（总局网站把报纸要闻
  再发一遍），专刊版（第 8 版这类）在 `www.chinatax.gov.cn` 上一篇都定位不到。
  于是上面那句「大面积独占」有了边界：**在专刊版成立、在要闻版不成立**——
  按版次说，别说整类。
- 三式的相对关系这轮有了数：A 命中而 C 不中 **0 枚**；**C 命中而 A 不中 1 枚**
  （全题「国家税务总局召开党委理论学习中心组学习（扩大）会议 专题学习研讨党的
  二十届五中全会精神」，A 式 `total=0`、C 式 `total=12`）⇒ **别只靠 A 式下
  「站点没有」的结论**，长题面必须再用前 12 字打一遍。三式都定位不到而 `total`
  非零的仅 1 枚（「加大信息采集力度 强化直播电商监管」，C/B 各 `total=1`，
  首行命中的是别稿「挖出真实“金主”…」）。
- 两条承重件这轮重打（不是沿用旧账）：①专名反证六枚（河南制造业／雄安新区离境退税／
  直播电商监管／省委党校讲税课／「双提醒」／近千万未缴税款）配 2026-11-27..12-02 窗
  全文检索**全 `total=0`**、`_status` 均「0 条：这一词（连同本轮限定）在站内没有命中」；
  不带窗复打三枚仍 0／0／1（那 1 命中的是别稿）⇒ 不是窗口筛掉的，**这个 0 是可信的
  出口**。②同稿异题的实锤仍在（全题 vs 半题「从医药推广费用风险核查入手」，下一行）。
- 顺带一条真机新缺陷（不是重叠问题，账记在 `search_source/ctaxnews/NOTE.md`）：
  `.com.cn` 的检索把带 `<p>…</p>` 的串原样放在 `title` 字段里（同一枚长题 12 行里
  6 行如此、跨期次同形），而这一层的 `_row_from_json` 原先只 strip 不剥标签——
  题面正是聚合层去重键，带标签会把同一篇分成两条。本批已修并立尺
  `tests/test_ctax_title_markup.py`。
- **同稿异题**是接入方式的决定因素：同一篇稿 `.com.cn` 用全题「本溪高新区税务分局强化医药行业税收监管——从医药推广费用风险核查入手」，数字报用半题「从医药推广费用风险核查入手」。聚合层按标题字符三元 Jaccard 去重（阈值 0.7），进了聚合就会把两条不同地址的稿子错并成一条 ⇒ 本源只走独立取数口（`POST /api/paper`、`tax-doc papers`、MCP `read_tax_paper`），不进 `DEFAULT_SOURCES`。
- 拿正文短语去重搜也不可靠：取正文开头 16 字当短语，命中的三枚里两枚是栏目套话（「■税案评析 本案是一起较为典」`foundNum=18`，首行还是别日别稿）⇒ 正文短语法不能作重叠判据。

## 五、复测入口

- 取一天整版：`python scripts/engines/tax_paper.py --date 2026-11-24 --edition 6`；对照缓存复用看输出里的 `network` 与 `_from_cache`，`pdf_url` 那一枚一并看。
- 关键词扫版：`python scripts/engines/tax_paper.py "虚开" --days 10 --editions 6,7`。
- 出报日历：`python scripts/engines/tax_paper.py --list-days --from 2026-11-16 --to 2026-11-24`；它现在走 `period.xml`，要验兜底就把清单打成非 200 再看请求数是否回到逐日。
- 期次清单本身：`curl https://www.ctaxnews.net.cn/paper/pc/layout/202611/period.xml`（判据＝`<period_date>` 子元素枚数与逐日扫出的 200 天数相等；2026-11-26 那轮 16＝15+11-27，2026-12-02 复看已是 17 枚——站点后补了 11-30，见第三节）。
- 整版 PDF 那一层：现读版面页 `data-url` 枚数（要 24/24 才叫没改版）、只发 HEAD 或首段字节验魔数，**不要默认全量下**（一版到 5MB）；页面文案「您没有下载权限」不计入失败。判据走 `tax_paper._http_get`（第三节末与第二节那条 charset 坑）。
- 检索接口是否复活：照第一节第三行那五种打法重打一次；接口通了，`search_paper` 就该改成先问站内、扫版面退为兜底。
- 第四节那套重叠裁定现在有常驻探针件：`python search_source/netpaper/probe_netpaper.py`
  （全项 **84** 发，`--items 2` 单跑重叠、`--days`／`--editions` 换样本，
  `--out <仓外路径>` 才落逐枚读数——默认只打屏，与其余六源的探针一致）。四项＝
  ①版面页取样（读 `<a href="…content_<数字>.html">` 的锚文本当标题、排掉「…图一」
  占位；一天三版三发）；②三式检索（A 整题配 `match=title`／C 前 12 字配 `match=content`／
  两式都空才补 B 整串；`.com.cn` 那侧一律走 `tax_ctax.search_ctax` 生产路径，
  别手写 GET——直接 GET 那个口已死，见第一节）；③专名反证（六枚长词配出报窗，
  看 `total=0` 与那句出口话术）；④期次清单。判据在探针里重算 NOTE 那三条：
  **总命中率、按版次拆开、A/C 分歧枚数**——只看总命中率会把「头版重叠高、专刊版
  全独占」这个结构折掉（同 `tabList` 那枚被段级取样折掉的老毛病）。
- 外部线索的教训留档：GitHub `blueadark/tax2.0` 那条硬编 `/paper/pc/layout/202604/node_03.html` 缺日段实测 404，它写的 chinatax 正则 `content/\d+\.html` 与真实形状 `/c5253027/content.html` 不匹配。**外部项目的地址与正则一律实测再抄。**
