import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from PIL import Image, ImageDraw, ImageFont
from lunar_python import Solar
from opencc import OpenCC

W, H, STRIP_H = 480, 800, 40
WHITE, BLACK, RED = (255, 255, 255), (0, 0, 0), (220, 0, 0)
cc = OpenCC("s2hk")

def load_font(size):
    out = subprocess.check_output(
        ["fc-match", "Noto Sans CJK HK:bold", "-f", "%{file}\n%{index}"], text=True
    ).splitlines()
    return ImageFont.truetype(out[0], size, index=int(out[1]))

def fetch_hko():
    base = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?lang=tc&dataType="
    r = requests.get(base + "rhrread", timeout=15).json()
    w = requests.get(base + "warnsum", timeout=15).json()
    temps = r.get("temperature", {}).get("data", [])
    temp = next((t["value"] for t in temps if t.get("place") == "香港天文台"), temps[0]["value"] if temps else "--")
    hum = r.get("humidity", {}).get("data", [{}])[0].get("value", "--")
    icon = (r.get("icon") or [50])[0]
    warn = next((v["name"] for v in w.values() if isinstance(v, dict) and v.get("actionCode") != "CANCEL"), "")
    return temp, hum, icon, warn

def draw_weather_icon(d, x, y, code):
    # shortcut: 只分晴/雲/雨三種極簡圖示，要對應全部天文台圖示時改貼官方 PNG
    if code in (50, 51, 70, 71, 72, 73, 74, 75):  # 晴
        d.ellipse((x + 6, y + 6, x + 22, y + 22), outline=BLACK, width=2)
    else:  # 雲或雨
        d.ellipse((x + 2, y + 7, x + 14, y + 19), outline=BLACK, width=2)
        d.ellipse((x + 9, y + 2, x + 23, y + 16), outline=BLACK, width=2)
        d.ellipse((x + 18, y + 7, x + 28, y + 19), outline=BLACK, width=2)
        d.rectangle((x + 6, y + 10, x + 23, y + 18), fill=WHITE)
        d.line((x + 5, y + 18, x + 24, y + 18), fill=BLACK, width=2)
        if code in (53, 54, 62, 63, 64, 65):  # 雨
            for rx in (x + 9, x + 15, x + 21):
                d.line((rx, y + 21, rx - 2, y + 26), fill=BLACK, width=2)

def pack_epd_bin(img):
    # 對應 GxEPD2 setRotation(1) 的物理座標 (800x480)，每 40 列一段交錯存黑/紅層
    rot = img.transpose(Image.Transpose.ROTATE_270)
    px = rot.load()
    out = bytearray()
    for y0 in range(0, 480, STRIP_H):
        blk, red = bytearray(), bytearray()
        for y in range(y0, y0 + STRIP_H):
            for x in range(0, 800, 8):
                b, r = 0xFF, 0xFF
                for bit in range(8):
                    R, G, B = px[x + bit, y]
                    if R > 150 and G < 100:
                        r &= ~(0x80 >> bit)
                    elif R < 128 and G < 128 and B < 128:
                        b &= ~(0x80 >> bit)
                blk.append(b)
                red.append(r)
        out.extend(blk)
        out.extend(red)
    return bytes(out)

def main():
    now = datetime.now(ZoneInfo("Asia/Hong_Kong"))
    lunar = Solar.fromYmdHms(now.year, now.month, now.day, now.hour, now.minute, 0).getLunar()
    temp, hum, icon, warn = fetch_hko()

    # shortcut: 非節氣日顯示當前所屬節氣，維持紅圓視覺平衡；只要當日顯示時改用 lunar.getJieQi()
    jieqi = cc.convert(lunar.getJieQi() or lunar.getPrevJieQi(True).getName())
    lunar_str = cc.convert(f"農曆{lunar.getMonthInChinese()}月{lunar.getDayInChinese()}")
    week_str = f"星期{'一二三四五六日'[now.weekday()]}"
    jianchu = cc.convert(lunar.getZhiXing() + "日")
    ganzhi = cc.convert(f"{lunar.getYearInGanZhi()}年 {lunar.getMonthInGanZhi()}月 {lunar.getDayInGanZhi()}日 {lunar.getTimeInGanZhi()}時")
    yi = [cc.convert(s) for s in lunar.getDayYi()[:3]]
    ji = [cc.convert(s) for s in lunar.getDayJi()[:3]]

    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # 關閉抗鋸齒，三色墨水屏邊緣最銳利

    # 1. 頂部年月、時間、香港氣溫與警告
    d.rectangle((0, 0, 304, 84), fill=RED)
    d.text((152, 42), f"{now.year}年{now.month}月", fill=WHITE, font=load_font(48), anchor="mm")
    d.text((392, 24), now.strftime("%I:%M %p"), fill=RED, font=load_font(26), anchor="mm")
    d.text((312, 60), f"香港 {temp}°C", fill=BLACK, font=load_font(24), anchor="lm")
    draw_weather_icon(d, 444, 44, icon)

    if warn:
        d.rectangle((304, 88, 480, 126), fill=RED)
        wsize = 20 if len(warn) <= 6 else 16
        d.text((392, 107), warn[:10], fill=WHITE, font=load_font(wsize), anchor="mm")
    else:
        d.text((392, 107), f"相對濕度 {hum}%", fill=BLACK, font=load_font(20), anchor="mm")

    # 2. 中央大日期與節氣紅圓
    d.text((240, 232), f"{now.day:02d}", fill=BLACK, font=load_font(235), anchor="mm")
    d.ellipse((188, 224, 292, 328), fill=RED)
    d.text((240, 254), jieqi[0], fill=WHITE, font=load_font(38), anchor="mm")
    d.text((240, 298), jieqi[1], fill=WHITE, font=load_font(38), anchor="mm")

    # 3. 農曆、星期、建除與四柱干支
    d.text((16, 402), lunar_str, fill=RED, font=load_font(42), anchor="lm")
    d.text((464, 402), week_str, fill=RED, font=load_font(42), anchor="rm")
    d.text((16, 464), jianchu, fill=RED, font=load_font(26), anchor="lm")
    d.text((92, 464), ganzhi, fill=BLACK, font=load_font(24), anchor="lm")

    # 4. 宜忌雙欄
    d.rounded_rectangle((14, 518, 76, 580), radius=10, fill=RED)
    d.text((45, 549), "宜", fill=WHITE, font=load_font(44), anchor="mm")
    d.rounded_rectangle((244, 518, 306, 580), radius=10, fill=BLACK)
    d.text((275, 549), "忌", fill=WHITE, font=load_font(44), anchor="mm")

    for i in range(3):
        y = 550 + i * 90
        if i < len(yi):
            d.text((88, y), yi[i], fill=RED, font=load_font(62 if len(yi[i]) <= 2 else 36), anchor="lm")
        if i < len(ji):
            d.text((314, y), ji[i], fill=BLACK, font=load_font(62 if len(ji[i]) <= 2 else 36), anchor="lm")

    raw = pack_epd_bin(img)
    assert img.size == (W, H) and len(raw) == 96000, f"bad output: {img.size}, {len(raw)}"
    assert any(b != 0xFF for b in raw), "blank image"

    img.save("calendar.png")
    with open("calendar.bin", "wb") as f:
        f.write(raw)

if __name__ == "__main__":
    main()
