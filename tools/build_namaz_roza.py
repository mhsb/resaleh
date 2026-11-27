#!/usr/bin/env python3
"""
افزودن «رساله نماز و روزه» (EPUB سایت leader.ir، کتاب ۱۸۰) به data/lessons.json
به‌صورت بخش‌هایی با part='C' و شناسه‌ی n1، n2، ...

اجرا:  python3 tools/build_namaz_roza.py <booklet_180.epub> [lessons.json]
(اگر بخش‌های part='C' از قبل باشند، جایگزین می‌شوند.)
"""
import html, json, re, sys, zipfile
from pathlib import Path

args = [a for a in sys.argv[1:] if not a.startswith("--")]
EPUB = Path(args[0])
OUT = Path(args[1]) if len(args) > 1 else Path(__file__).resolve().parent.parent / "data" / "lessons.json"
LIMIT = 2000  # بیشینه‌ی واژه در هر بخش؛ بزرگ‌تر از آن به زیربخش‌ها شکسته می‌شود

FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
VERBS = (r"(?:شود|شوند|کند|کنند|توان|تواند|توانند|باشد|باشند|رسد|رسند|گیرد|گیرند|دهد|دهند|گویند|گوید|خورد|خواهد|"
         r"دانند|داند|بیند|آید|آیند|کرد|شد|شدند|بایست|توانست|پذیرد|پذیرند|افتد|ماند|مانند|گذارد|گذارند|خواند|خوانند|"
         r"رود|روند|نویسد|سازد|سازند|گردد|گردند|نماید|نمایند|فرستد|کشد|کشند|زند|زنند|پردازد|یابد|یابند|دارد|دارند|"
         r"داشت|ریزد|ریزند|بخشد|بخشند|خرد|خرند|فروشد|فروشند|داد|دادند|گرفت|گرفتند|آورد|آورند|بخواند|رفت|گفت|دید)")
MI = re.compile(r"(?<![ء-ی])(ن?می)[\s\u200c]+(?=" + VERBS + r"(?![ء-ی]))")


def norm(t):
    t = html.unescape(t)
    t = t.replace("\u00ad", "").replace("\u200e", "").replace("\u200f", "").replace("\xa0", " ")
    t = t.translate(str.maketrans({"ك": "ک", "ي": "ی", "ى": "ی"}))
    t = re.sub(r"\u200c\s+", " ", t)
    t = MI.sub("\\1\u200c", t)
    t = re.sub(r"(?<![ء-ی])(ن?می)(?=" + VERBS + r"(?![ء-ی]))", "\\1\u200c", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def fa(s):
    return s.translate(FA)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


z = zipfile.ZipFile(EPUB)
ncx = z.read("OEBPS/book.ncx").decode("utf8")
nodes = []
for m in re.finditer(r'<navLabel>\s*<text>([^<]*)</text>.*?<content src="([^"]*)"', ncx, re.S):
    lab = norm(m.group(1))
    mm = re.match(r"^([\d.]+)\)\s*(.*)$", lab)
    num, title = (mm.group(1), mm.group(2)) if mm else ("", lab)
    nodes.append({"num": num, "title": title.strip(), "src": m.group(2), "depth": num.count(".") + 1, "kids": []})
for n in nodes:
    n["title"] = re.sub(r"^\d+\.\s*", "", n["title"]) if n["depth"] >= 3 else n["title"]
# درخت
stack = []
for n in nodes:
    while stack and stack[-1]["depth"] >= n["depth"]:
        stack.pop()
    if stack:
        stack[-1]["kids"].append(n)
    n["parent"] = stack[-1] if stack else None
    stack.append(n)


def page_body(src):
    try:
        t = z.read("OEBPS/" + src).decode("utf8")
    except KeyError:
        return ""
    m = re.search(r"<body[^>]*>(.*)</body>", t, re.S)
    return m.group(1) if m else ""


def parse_notes(raw):
    raw = re.sub(r"<br\s*/?>|</p>|</div>|</small>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    raw = html.unescape(raw)
    notes, cur = {}, None
    for ln in raw.split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        m = re.match(r"^\[?\(?(\d+)\)?\]?\s*[.\-ـ]?\s*(.*)$", ln)
        if m and (cur is None or int(m.group(1)) == cur + 1 or int(m.group(1)) == 1):
            cur = int(m.group(1)); notes[cur] = norm(m.group(2))
        elif cur is not None:
            notes[cur] += " " + norm(ln)
    return notes


def parse_page(src, title=""):
    """-> (lines، یادداشت‌ها)  که هر خط ممکن است نشانگر پانویس \x01N\x02 داشته باشد."""
    b = page_body(src)
    if not b.strip():
        return [], {}
    notes_raw = ""
    k = b.find("<hr")
    if k < 0:
        k = b.find("<small>")
    if k >= 0:
        b, notes_raw = b[:k], b[k:]
    # عنوان صفحه را حذف کن
    b = re.sub(r'<(p|h5)[^>]*class="subTitle"[^>]*>.*?</\1>', "", b, count=1, flags=re.S)
    b = re.sub(r"<sup[^>]*>\s*\(?\[?(\d+)\]?\)?\s*</sup>", lambda m: "\x01" + m.group(1) + "\x02", b)
    b = re.sub(r"<br\s*/?>|</p>|</h5>|</div>", "\n", b)
    b = re.sub(r"<[^>]+>", "", b)
    lines = [norm(x) for x in b.split("\n")]
    lines = [x for x in lines if re.sub(r"^\d+\.\s*", "", x) != title]
    return lines, (parse_notes(notes_raw) if notes_raw else {})


def to_blocks(lines, notes, fn_base):
    """خط‌ها را به HTML بلوک‌های اپ تبدیل می‌کند. پانویس‌ها پیوسته شماره می‌خورند."""
    blocks, items, bullets, last_blank = [], [], [], True
    used = []

    def mapref(txt):
        def f(m):
            n = int(m.group(1))
            if n not in notes:
                return ""
            if n not in used:
                used.append(n)
            return '<sup class="fr">%s</sup>' % fa(str(fn_base + used.index(n) + 1))
        return re.sub(r"\x01(\d+)\x02", f, esc(txt))

    def flush_items():
        nonlocal items
        if items:
            blocks.append('<div class="ol">' + "".join(items) + "</div>")
            items = []

    def flush_bul():
        nonlocal bullets
        if bullets:
            h = "<ul>" + "".join("<li>%s</li>" % x for x in bullets) + "</ul>"
            if items:
                items[-1] = items[-1][:-12] + h + "</div></div>"
            else:
                blocks.append(h)
            bullets = []

    for ln in lines:
        if not ln or ln == "\x01":
            last_blank = True
            continue
        m = re.match(r"^مسأله\s*(\d+)\s*\)\s*(.*)$", ln)
        mb = re.match(r"^(?:[*•]|\d+\s*[.\-])\s*(.+)$", ln)
        if m:
            flush_bul()
            num = {"8003": "803"}.get(m.group(1), m.group(1))  # غلط تایپی در متن منبع
            items.append('<div class="ni"><span class="n">%s</span><div>%s</div></div>' % (fa(num), mapref(m.group(2))))
        elif mb and (items or bullets):
            bullets.append(mapref(mb.group(1)))
        elif items and not last_blank:
            flush_bul()
            items[-1] = items[-1][:-12] + "<br>" + mapref(ln) + "</div></div>"
        else:
            flush_bul(); flush_items()
            if len(ln) < 70 and not re.search(r"[.؟!:]$", ln) and not re.search(r"\x01", ln):
                blocks.append("<h3>%s</h3>" % esc(ln))
            else:
                blocks.append("<p>%s</p>" % mapref(ln))
        last_blank = False
    flush_bul(); flush_items()
    fns = [(fn_base + i + 1, notes[n]) for i, n in enumerate(used)]
    return blocks, fns


def own(node, fn_base):
    lines, notes = parse_page(node["src"], node["title"])
    blocks, fns = to_blocks(lines, notes, fn_base)
    if fns:
        blocks.append('<div class="fns">' + "".join('<p><span class="fnn">%s</span>%s</p>' % (fa(str(i)), esc(t)) for i, t in fns) + "</div>")
    return blocks, len(fns)


def words(blocks):
    return len(re.sub(r"<[^>]+>", " ", " ".join(blocks)).split())


def collect(node, fn_base=0, top=True):
    """بلوک‌های گره و همه‌ی فرزندانش (با عنوان فرعی)."""
    blocks, nf = own(node, fn_base)
    out = list(blocks)
    for k in node["kids"]:
        out.append("<h3>%s</h3>" % esc(k["title"]))
        sub, nf2 = collect(k, fn_base + nf, False)
        out += sub; nf += nf2
    return out, nf


def subtree_words(node):
    return words(collect(node)[0])


sections = []


def emit(node, title, group):
    blocks, _ = collect(node)
    if subtree_words(node) <= LIMIT or not node["kids"]:
        sections.append({"title": title, "group": group, "blocks": blocks})
        return
    ob, _ = own(node, 0)
    if words(ob) > 20:
        sections.append({"title": title, "group": group, "blocks": ob})
    for k in node["kids"]:
        emit(k, title + ": " + k["title"], group)


tops = [n for n in nodes if n["depth"] == 1 and n["src"] != "Log.html"]
for t in tops:
    group = "رساله نماز و روزه: " + t["title"]
    ob, _ = own(t, 0)
    if words(ob) > 15:
        sections.append({"title": t["title"] + " (درآمد)", "group": group, "blocks": ob})
    for n2 in t["kids"]:
        emit(n2, n2["title"], group)

data = json.loads(OUT.read_text(encoding="utf8"))
data["sections"] = [s for s in data["sections"] if s.get("part") != "C"]
for i, s in enumerate(sections, 1):
    s.update({"id": "n%d" % i, "n": i, "part": "C"})
    s["title"] = re.sub(r"\s+", " ", s["title"]).strip()
    data["sections"].append({k: s[k] for k in ("id", "n", "part", "title", "group", "blocks")})
OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
tot = sum(words(s["blocks"]) for s in sections)
print(len(sections), "بخش،", tot, "واژه")
for s in sections:
    print(s["id"], words(s["blocks"]), s["title"][:60])
