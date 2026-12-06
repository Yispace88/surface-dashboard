# -*- coding: utf-8 -*-
"""
BƯỚC 3 – Vẽ ảnh dashboard cho Surface Pro 7 (2736×1824, ảnh xám).

Chạy trên GitHub Actions:
    python render.py --out site/<đoạn-bí-mật>/dashboard.png
    (link Apps Script và token lấy từ biến môi trường APPS_SCRIPT_URL, APPS_SCRIPT_TOKEN
     -> đặt trong GitHub Secrets, KHÔNG dán vào code)

Chạy thử trên máy với dữ liệu mẫu:
    python render.py --data sample_data.json --now 2026-12-06T14:30:00+07:00 --out demo.png
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.request

from PIL import Image, ImageDraw, ImageFont

W, H = 2736, 1824          # Surface Pro 7: 2736×1824 (đặt ngang)
M = 90                     # lề
VN = dt.timezone(dt.timedelta(hours=7))  # Việt Nam không đổi giờ mùa hè

BLACK, DARK, MID, LIGHT, WHITE = 0, 70, 140, 215, 255
THU = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]

# ----------------------------------------------------------------- phông chữ
HERE = pathlib.Path(__file__).resolve().parent
FONT_CANDIDATES = {
    "regular": ["fonts/BeVietnamPro-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
                "C:/Windows/Fonts/segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    "semibold": ["fonts/BeVietnamPro-SemiBold.ttf", "/usr/share/fonts/truetype/noto/NotoSans-SemiBold.ttf",
                 "C:/Windows/Fonts/seguisb.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "bold": ["fonts/BeVietnamPro-Bold.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
             "C:/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}
_font_cache = {}


def F(kind, size):
    key = (kind, size)
    if key not in _font_cache:
        for p in FONT_CANDIDATES[kind]:
            path = HERE / p if not os.path.isabs(p) else pathlib.Path(p)
            if path.exists():
                _font_cache[key] = ImageFont.truetype(str(path), size)
                break
        else:
            sys.exit(f"Không tìm thấy phông chữ cho '{kind}'")
    return _font_cache[key]


# ----------------------------------------------------------------- tiện ích
def parse_time(s):
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def fit(draw, text, font, max_w):
    """Cắt bớt chữ và thêm … nếu dài quá."""
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def con_lai(delta):
    s = max(0, int(delta.total_seconds()))
    d, h, m = s // 86400, (s % 86400) // 3600, (s % 3600) // 60
    if d:
        return f"còn {d} ngày {h} giờ"
    if h:
        return f"còn {h} giờ {m} phút"
    return f"còn {m} phút"


def ngay(t):
    return f"{THU[t.weekday()]} {t:%d/%m}"


def bar(draw, x0, y0, x1, y1, pct, elapsed=None, outline=6):
    """Thanh ngang: phần tô đen = % đã dùng; vạch dọc = % thời gian đã trôi."""
    draw.rectangle([x0, y0, x1, y1], fill=WHITE, outline=BLACK, width=outline)
    if pct is not None:
        fx = x0 + (x1 - x0) * max(0.0, min(1.0, pct / 100))
        if fx > x0 + outline:
            draw.rectangle([x0, y0, fx, y1], fill=BLACK)
    if elapsed is not None:
        ex = x0 + (x1 - x0) * max(0.0, min(1.0, elapsed))
        filled = pct is not None and ex < x0 + (x1 - x0) * pct / 100
        draw.line([ex, y0 + outline, ex, y1 - outline], fill=WHITE if filled else BLACK, width=10)
        return ex
    return None


# ----------------------------------------------------------------- dữ liệu
def load_data(args):
    if args.data:
        return json.loads(pathlib.Path(args.data).read_text(encoding="utf-8"))
    url, token = os.environ.get("APPS_SCRIPT_URL"), os.environ.get("APPS_SCRIPT_TOKEN")
    if not url or not token:
        sys.exit("Thiếu APPS_SCRIPT_URL hoặc APPS_SCRIPT_TOKEN (đặt trong GitHub Secrets).")
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(f"{url}{sep}token={token}", headers={"User-Agent": "surface-dashboard"})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.loads(r.read().decode("utf-8"))
    if not data.get("ok"):
        sys.exit(f"Apps Script trả lỗi: {data.get('error')}")
    return data


def claude_numbers(claude):
    """Lấy % tuần / 5 giờ / Fable. Ưu tiên bản tóm tắt, thiếu thì đọc từ bản thô."""
    s = (claude or {}).get("summary") or {}
    raw = (claude or {}).get("raw") or {}

    def pick(key):
        v = s.get(key)
        if v:
            return v
        o = raw.get(key) or {}
        return {"percent": o.get("utilization"), "resets_at": o.get("resets_at")} if o else None

    fable = s.get("fable")
    if not fable:
        for it in raw.get("limits") or []:
            name = ((it.get("scope") or {}).get("model") or {}).get("display_name")
            if it.get("kind") == "weekly_scoped" and name == "Fable":
                fable = {"percent": it.get("percent"), "resets_at": it.get("resets_at")}
    return pick("seven_day"), pick("five_hour"), fable


# ----------------------------------------------------------------- vẽ
def render(data, now):
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    week, five, fable = claude_numbers(data.get("claude"))

    # ---------- dòng tiêu đề
    d.text((M, 115), ngay(now), font=F("bold", 76), fill=BLACK, anchor="ls")
    d.text((M + d.textlength(ngay(now), font=F("bold", 76)) + 40, 115), f"{now:%H:%M}",
           font=F("regular", 76), fill=MID, anchor="ls")
    fetched = parse_time((data.get("claude") or {}).get("fetched_at"))
    if fetched and now - fetched > dt.timedelta(minutes=40):
        msg = f"Số liệu Claude lúc {fetched.astimezone(VN):%H:%M %d/%m}"
        f = F("semibold", 46)
        tw = d.textlength(msg, font=f)
        d.rounded_rectangle([W - M - tw - 50, 52, W - M, 132], radius=16, fill=BLACK)
        d.text((W - M - 25, 108), msg, font=f, fill=WHITE, anchor="rs")
    else:
        d.text((W - M, 112), f"Cập nhật {now:%H:%M}", font=F("regular", 50), fill=MID, anchor="rs")
    d.line([M, 145, W - M, 145], fill=BLACK, width=4)

    # ---------- TUẦN NÀY (to nhất)
    d.text((M, 228), "TUẦN NÀY", font=F("bold", 66), fill=BLACK, anchor="ls")
    pct = week.get("percent") if week else None
    big = "—" if pct is None else f"{pct:.0f}"
    fb = F("bold", 400)
    d.text((M - 10, 585), big, font=fb, fill=BLACK, anchor="ls")
    d.text((M - 10 + d.textlength(big, font=fb) + 15, 585), "%", font=F("bold", 190), fill=BLACK, anchor="ls")

    elapsed = None
    reset = parse_time(week.get("resets_at")) if week else None
    if reset:
        start = reset - dt.timedelta(days=7)
        elapsed = (now - start) / dt.timedelta(days=7)
        r = reset.astimezone(VN)
        rx = W - M
        d.text((rx, 262), "Đặt lại", font=F("regular", 54), fill=MID, anchor="rs")
        d.text((rx, 352), f"{ngay(r)} · {r:%H:%M}", font=F("bold", 78), fill=BLACK, anchor="rs")
        d.text((rx, 435), con_lai(reset - now), font=F("regular", 62), fill=DARK, anchor="rs")
        if pct is not None:
            if pct > elapsed * 100 + 5:
                pace, fill = "Đang dùng NHANH hơn nhịp thời gian", BLACK
            else:
                pace, fill = "Trong nhịp — dùng thoải mái", DARK
            d.text((rx, 528), pace, font=F("semibold", 58), fill=fill, anchor="rs")

    bx0, bx1, by0, by1 = M, W - M, 615, 725
    ex = bar(d, bx0, by0, bx1, by1, pct, elapsed, outline=7)
    if ex is not None:
        # tam giác chỉ lên dưới thanh + chữ "đã trôi X% thời gian"
        d.polygon([(ex - 22, by1 + 42), (ex + 22, by1 + 42), (ex, by1 + 8)], fill=BLACK)
        lbl = f"đã trôi {elapsed * 100:.0f}% thời gian"
        f = F("semibold", 50)
        tw = d.textlength(lbl, font=f)
        lx = min(max(ex - tw / 2, bx0), bx1 - tw)
        d.text((lx, by1 + 100), lbl, font=f, fill=BLACK, anchor="ls")

    # ---------- PHIÊN 5 GIỜ (+ Fable nếu có) | CHI TIÊU
    y1, y1b = 860, 1140
    gap = 70
    cw = (W - 2 * M - gap) // 2
    draw_five(d, five, fable, now, M, y1, M + cw, y1b)
    draw_spending(d, data, now, M + cw + gap, y1, W - M, y1b)

    # ---------- LỊCH | VIỆC CẦN LÀM
    y2 = 1190
    d.line([M, y2 - 20, W - M, y2 - 20], fill=BLACK, width=4)
    draw_calendar(d, data, now, M, y2, M + cw, H - 50)
    if data.get("reels") or data.get("shopee"):
        # Ô AFF 7 NGÀY nằm dưới cột việc cần làm
        draw_tasks(d, data, now, M + cw + gap, y2, W - M, H - 40 - AFF_H - 20)
        draw_aff(d, data, now, M + cw + gap, H - 40 - AFF_H, W - M, H - 40)
    else:
        draw_tasks(d, data, now, M + cw + gap, y2, W - M, H - 50)
    d.line([M + cw + gap // 2, y2 + 10, M + cw + gap // 2, H - 60], fill=LIGHT, width=4)
    return img


def tien(v):
    """45000 -> 45k ; 6500000 -> 6,5tr ; 12000000 -> 12tr"""
    v = float(v or 0)
    if v >= 1e6:
        s = f"{v / 1e6 + 1e-9:.1f}".rstrip("0").rstrip(".")
        return s.replace(".", ",") + "tr"
    if v >= 1e3:
        s = f"{v / 1e3:.0f}" if v >= 1e4 else f"{v / 1e3:.1f}".rstrip("0").rstrip(".")
        return s.replace(".", ",") + "k"
    return f"{v:.0f}đ"


def draw_five(d, five, fable, now, x0, y1, x1, y1b):
    d.rounded_rectangle([x0, y1, x1, y1b], radius=28, outline=BLACK, width=5)
    d.text((x0 + 45, y1 + 70), "PHIÊN 5 GIỜ", font=F("bold", 54), fill=BLACK, anchor="ls")
    fp_ = (fable or {}).get("percent")
    if fp_ is not None:  # Fable gom vào ô này khi có số liệu
        tx = x0 + 45 + d.textlength("PHIÊN 5 GIỜ", font=F("bold", 54)) + 30
        d.text((tx, y1 + 70), f"· Fable tuần {fp_:.0f}%", font=F("semibold", 48), fill=DARK, anchor="ls")
    p = five.get("percent") if five else None
    if p is None:
        d.text((x0 + 45, y1 + 200), "—", font=F("bold", 130), fill=LIGHT, anchor="ls")
        return
    fp = F("bold", 150)
    d.text((x0 + 40, y1 + 200), f"{p:.0f}", font=fp, fill=BLACK, anchor="ls")
    d.text((x0 + 40 + d.textlength(f"{p:.0f}", font=fp) + 8, y1 + 200), "%", font=F("bold", 80), fill=BLACK, anchor="ls")
    rs = parse_time(five.get("resets_at"))
    el = None
    if rs:
        d.text((x1 - 45, y1 + 135), f"đặt lại {rs.astimezone(VN):%H:%M}", font=F("semibold", 54), fill=BLACK, anchor="rs")
        d.text((x1 - 45, y1 + 200), con_lai(rs - now), font=F("regular", 50), fill=DARK, anchor="rs")
        el = (now - (rs - dt.timedelta(hours=5))) / dt.timedelta(hours=5)
    bar(d, x0 + 45, y1 + 220, x1 - 45, y1 + 255, p, el, outline=4)


def draw_spending(d, data, now, x0, y1, x1, y1b):
    d.rounded_rectangle([x0, y1, x1, y1b], radius=28, outline=BLACK, width=5)
    sp = data.get("spending")
    d.text((x0 + 45, y1 + 70), f"CHI TIÊU THÁNG {now.month}", font=F("bold", 54), fill=BLACK, anchor="ls")
    if not sp:
        msg = "Lỗi đọc bảng chi tiêu" if data.get("spending_error") else "Chưa có bảng chi tiêu"
        d.text((x0 + 45, y1 + 180), msg, font=F("regular", 52), fill=MID, anchor="ls")
        return
    # Bên phải: hôm nay · tuần này
    d.text((x1 - 45, y1 + 138), f"Hôm nay {tien(sp.get('today'))} · Tuần {tien(sp.get('week'))}",
           font=F("semibold", 50), fill=BLACK, anchor="rs")
    # Số to: đã chi tháng này / ngân sách
    month, budget = sp.get("month") or 0, sp.get("budget")
    fb = F("bold", 130)
    big = tien(month)
    d.text((x0 + 40, y1 + 200), big, font=fb, fill=BLACK, anchor="ls")
    if budget:
        d.text((x0 + 40 + d.textlength(big, font=fb) + 15, y1 + 200), f"/ {tien(budget)}",
               font=F("regular", 64), fill=MID, anchor="ls")
    # Bên phải: thu – dư, nhóm chi nhiều nhất
    income = sp.get("month_income") or 0
    if income:
        d.text((x1 - 45, y1 + 70), f"Thu {tien(income)} · Dư {tien(max(0, income - month))}"
               + ("" if income >= month else " (âm!)"), font=F("regular", 44), fill=DARK, anchor="rs")
    top = sp.get("top_groups") or []
    if top:
        txt = " · ".join(f"{g['group']} {tien(g['amount'])}" for g in top[:2])
        bx = x0 + 40 + d.textlength(big, font=fb) + 15 + (d.textlength(f"/ {tien(budget)}", font=F("regular", 64)) if budget else 0) + 40
        d.text((x1 - 45, y1 + 198), fit(d, txt, F("regular", 44), x1 - 45 - bx), font=F("regular", 44), fill=DARK, anchor="rs")
    # Thanh ngân sách + vạch đã trôi bao nhiêu % tháng
    if budget:
        first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        nxt = (first + dt.timedelta(days=32)).replace(day=1)
        el = (now - first) / (nxt - first)
        bar(d, x0 + 45, y1 + 220, x1 - 45, y1 + 255, min(100, month / budget * 100), el, outline=4)


LINE = 84


def draw_calendar(d, data, now, x0, y0, x1, y1):
    cal = data.get("calendar") or {}
    d.text((x0, y0 + 62), "LỊCH HÔM NAY", font=F("bold", 60), fill=BLACK, anchor="ls")
    if data.get("calendar_error"):
        d.text((x0, y0 + 160), "Lỗi đọc lịch", font=F("regular", 56), fill=MID, anchor="ls")
        return
    y = y0 + 155
    ft, fn = F("semibold", 50), F("regular", 58)
    tcol = int(max(d.textlength("00:00–00:00", font=ft), d.textlength("Cả ngày", font=ft))) + 35

    def row(ev, y, dim=False):
        s, e = parse_time(ev.get("start")), parse_time(ev.get("end"))
        if ev.get("all_day"):
            tlabel = "Cả ngày"
            current = False
            past = False
        else:
            tlabel = f"{ev.get('start_local', '')}–{ev.get('end_local', '')}"
            current = s and e and s <= now < e and not dim
            past = e and e <= now and not dim
        color = MID if (past or dim) else BLACK
        if current:
            d.rounded_rectangle([x0 - 15, y - LINE + 18, x1, y + 22], radius=14, fill=BLACK)
            color = WHITE
        d.text((x0, y), tlabel, font=ft, fill=color, anchor="ls")
        d.text((x0 + tcol, y), fit(d, ev.get("title", ""), fn, x1 - x0 - tcol - 20), font=fn, fill=color, anchor="ls")

    today = cal.get("today") or []
    if not today:
        d.text((x0, y), "Không có lịch nào", font=fn, fill=MID, anchor="ls")
        y += LINE
    max_rows = (y1 - y) // LINE + 1
    if len(today) > max_rows:
        # Chật chỗ -> bỏ các lịch đã qua, chỉ ghi số lượng
        def ended(ev):
            e = parse_time(ev.get("end"))
            return not ev.get("all_day") and e and e <= now
        past = [ev for ev in today if ended(ev)]
        if past:
            today = [ev for ev in today if not ended(ev)]
            d.text((x0, y), f"✓ {len(past)} lịch đã qua", font=F("regular", 50), fill=MID, anchor="ls")
            y += LINE
            max_rows -= 1
    shown = today if len(today) <= max_rows else today[: max_rows - 1]
    for ev in shown:
        row(ev, y)
        y += LINE
    if len(shown) < len(today):
        d.text((x0, y), f"+ {len(today) - len(shown)} lịch nữa", font=fn, fill=MID, anchor="ls")
        return

    tomorrow = cal.get("tomorrow") or []
    if tomorrow and y + 40 + LINE <= y1 + 20:
        y += 30
        d.text((x0, y), "NGÀY MAI", font=F("bold", 46), fill=MID, anchor="ls")
        y += LINE - 6
        for ev in tomorrow:
            if y > y1 + 10:
                break
            row(ev, y, dim=True)
            y += LINE


def draw_tasks(d, data, now, x0, y0, x1, y1):
    tasks = data.get("tasks") or []
    d.text((x0, y0 + 62), "VIỆC CẦN LÀM", font=F("bold", 60), fill=BLACK, anchor="ls")
    if tasks:
        d.text((x1, y0 + 62), str(len(tasks)), font=F("bold", 60), fill=MID, anchor="rs")
    if data.get("tasks_error"):
        d.text((x0, y0 + 160), "Lỗi đọc Google Tasks", font=F("regular", 56), fill=MID, anchor="ls")
        return
    y = y0 + 155
    fn, fs = F("regular", 58), F("semibold", 44)
    today = now.date().isoformat()
    if not tasks:
        d.text((x0, y), "Không còn việc nào", font=fn, fill=MID, anchor="ls")
        return
    max_rows = (y1 - y) // LINE + 1
    shown = tasks if len(tasks) <= max_rows else tasks[: max_rows - 1]
    for t in shown:
        ind = 55 if t.get("is_subtask") else 0
        bx = x0 + ind
        d.rectangle([bx, y - 46, bx + 46, y], outline=BLACK, width=5)
        tag, inv = "", False
        due = t.get("due")
        if due:
            if due < today:
                tag, inv = "QUÁ HẠN", True
            elif due == today:
                tag, inv = "HÔM NAY", True
            else:
                tag = f"{due[8:10]}/{due[5:7]}"
        tag_w = d.textlength(tag, font=fs) + (40 if tag else 0)
        d.text((bx + 75, y), fit(d, t.get("title", ""), fn, x1 - bx - 75 - tag_w - 20), font=fn, fill=BLACK, anchor="ls")
        if tag:
            if inv:
                d.rounded_rectangle([x1 - tag_w, y - 52, x1, y + 6], radius=12, fill=BLACK)
                d.text((x1 - 20, y - 8), tag, font=fs, fill=WHITE, anchor="rs")
            else:
                d.text((x1, y - 4), tag, font=fs, fill=MID, anchor="rs")
        y += LINE
    if len(shown) < len(tasks):
        d.text((x0, y), f"+ {len(tasks) - len(shown)} việc nữa", font=fn, fill=MID, anchor="ls")


AFF_H = 250


def so(v):
    """1234 -> 1,2k (lượt xem)"""
    v = int(v or 0)
    if v >= 1e6:
        return f"{v / 1e6:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "tr"
    if v >= 1e3:
        return f"{v / 1e3:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "k"
    return str(v)


def draw_aff(d, data, now, x0, y0, x1, y1):
    """Ô AFF 7 NGÀY: hoa hồng + đơn Shopee, Reels Facebook, Reel/Sub_id ra đơn nhiều nhất."""
    d.rounded_rectangle([x0, y0, x1, y1], radius=28, outline=BLACK, width=5)
    d.text((x0 + 45, y0 + 68), "AFF 7 NGÀY", font=F("bold", 54), fill=BLACK, anchor="ls")
    sh, rl = data.get("shopee"), data.get("reels")

    # Góc phải tiêu đề: file Shopee cũ quá 8 ngày -> nhắc xuất file mới
    if sh:
        ft = parse_time(sh.get("file_time"))
        if ft and now - ft > dt.timedelta(days=8):
            msg = f"Xuất file Shopee mới (file {ft.astimezone(VN):%d/%m})"
            f = F("semibold", 40)
            tw = d.textlength(msg, font=f)
            d.rounded_rectangle([x1 - 45 - tw - 30, y0 + 22, x1 - 30, y0 + 84], radius=12, fill=BLACK)
            d.text((x1 - 45, y0 + 68), msg, font=f, fill=WHITE, anchor="rs")
        elif ft:
            d.text((x1 - 45, y0 + 66), f"Shopee {ft.astimezone(VN):%d/%m}", font=F("regular", 40), fill=MID, anchor="rs")
    elif data.get("shopee_error"):
        d.text((x1 - 45, y0 + 66), "Lỗi đọc file Shopee", font=F("regular", 40), fill=MID, anchor="rs")

    # Số to: hoa hồng 7 ngày + số đơn
    left_end = x0 + 40
    if sh:
        fb = F("bold", 110)
        big = tien(sh.get("comm_7d"))
        d.text((x0 + 40, y0 + 200), big, font=fb, fill=BLACK, anchor="ls")
        tx = x0 + 40 + d.textlength(big, font=fb) + 20
        sub = f"{sh.get('orders_7d', 0)} đơn"
        d.text((tx, y0 + 200), sub, font=F("semibold", 56), fill=DARK, anchor="ls")
        left_end = tx + d.textlength(sub, font=F("semibold", 56)) + 40

    else:
        d.text((x0 + 45, y0 + 180), "Chưa có file Shopee", font=F("regular", 50), fill=MID, anchor="ls")
        left_end = x0 + 45 + d.textlength("Chưa có file Shopee", font=F("regular", 50)) + 40

    # Bên phải: Reels + Reel ra đơn nhiều nhất (theo mã R01 ở Sub_id1 và caption)
    lines = []
    if rl:
        lines.append((f"Reels: {rl.get('count_7d', 0)} clip · {so(rl.get('plays_7d'))} xem", F("semibold", 46), BLACK))
    elif data.get("reels_error"):
        lines.append(("Lỗi đọc Reels", F("regular", 44), MID))
    best = None
    subs = (sh or {}).get("by_sub") or {}
    if subs:
        code, v = max(subs.items(), key=lambda kv: (kv[1].get("comm", 0), kv[1].get("orders", 0)))
        plays = next((r.get("plays") for r in (rl or {}).get("reels") or [] if r.get("code") == code), None)
        best = f"Tốt nhất {code}: {v.get('orders', 0)} đơn · {tien(v.get('comm'))}" + (f" · {so(plays)} xem" if plays is not None else "")
    elif sh and sh.get("by_channel"):
        best = " · ".join(f"{k} {n}" for k, n in sorted(sh["by_channel"].items(), key=lambda kv: -kv[1]))
        best = "Đơn từ: " + best
    elif rl and rl.get("top"):
        best = f"Xem nhiều: {so(rl['top'].get('plays'))} · {rl['top'].get('title', '')}"
    if best:
        lines.append((best, F("regular", 40), DARK))
    ys = [y0 + 140, y0 + 205] if len(lines) == 2 else [y0 + 170]
    for (txt, f, c), yy in zip(lines, ys):
        d.text((x1 - 45, yy), fit(d, txt, f, x1 - 45 - left_end), font=f, fill=c, anchor="rs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="đọc dữ liệu từ file JSON thay vì gọi Apps Script")
    ap.add_argument("--now", help="giả lập thời điểm, ví dụ 2026-12-06T14:30:00+07:00")
    ap.add_argument("--out", default="dashboard.png")
    args = ap.parse_args()

    now = parse_time(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    now = now.astimezone(VN)
    img = render(load_data(args), now)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    print(f"Đã vẽ {out} ({W}×{H}) lúc {now:%H:%M %d/%m}")


if __name__ == "__main__":
    main()
