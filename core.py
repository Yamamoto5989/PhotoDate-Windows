"""画像に日時: 日時の描画と保存(GUI なし)"""
import datetime
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

# 画像形式のプラグインを明示的に読み込む(exe 化したときに入れ忘れないように)
from PIL import (BmpImagePlugin, JpegImagePlugin, MpoImagePlugin, PngImagePlugin,  # noqa: F401
                 TiffImagePlugin, WebPImagePlugin)

HEIF_ERROR = None
try:  # HEIC / HEIF を読めるようにする
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception as e:  # 入っていない・読み込めない場合は HEIC だけ使えない
    HEIF_ERROR = str(e) or e.__class__.__name__

APP_NAME = "画像に日時"
# 拡張子ではなく中身で形式を判断する: Pillow の形式名 -> (保存形式, 拡張子, 上書きできるか)
KINDS = {
    "JPEG": ("JPEG", ".jpg", True), "MPO": ("JPEG", ".jpg", True),
    "PNG": ("PNG", ".png", True), "WEBP": ("WEBP", ".webp", True),
    "BMP": ("BMP", ".bmp", True), "TIFF": ("TIFF", ".tif", True),
    "HEIF": ("JPEG", ".jpg", False), "AVIF": ("JPEG", ".jpg", False),  # 読めるが上書きは不可(JPEG にして保存)
}
POSITIONS = [("br", "右下"), ("bl", "左下"), ("tr", "右上"), ("tl", "左上")]

DEFAULTS = {
    "color": "#FF9500",
    "percent": False,
    "size": 120, "margin_x": 80, "margin_y": 80,
    "size_pct": 4.0, "margin_x_pct": 2.0, "margin_y_pct": 2.0,
    "position": "br",
}
LIMITS = {  # (最小, 最大)
    "size": (8, 2000), "margin_x": (0, 5000), "margin_y": (0, 5000),
    "size_pct": (0.5, 50.0), "margin_x_pct": (0.0, 45.0), "margin_y_pct": (0.0, 45.0),
}


def resource(path):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, path)


def settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "photodate", "settings.json")


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(settings_path(), encoding="utf-8") as f:
            saved = json.load(f)
        for k, v in saved.items():
            if k not in DEFAULTS:
                continue
            if k == "color":
                parse_color(v)
            elif k == "percent":
                v = bool(v)
            elif k == "position":
                if v not in dict(POSITIONS):
                    continue
            else:
                lo, hi = LIMITS[k]
                v = min(max(float(v), lo), hi)
                if not k.endswith("_pct"):
                    v = int(round(v))
            s[k] = v
    except Exception:
        pass
    return s


def save_settings(s):
    try:
        p = settings_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def parse_color(text):
    t = text.strip().lstrip("#")
    if len(t) != 6:
        raise ValueError(text)
    return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))


_fonts = {}


def get_font(size):
    size = max(1, int(round(size)))
    if size not in _fonts:
        _fonts[size] = ImageFont.truetype(resource("assets/NotoSans-Regular.ttf"), size)
    return _fonts[size]


def draw_stamp(img, text, s, scale=1.0):
    """img (RGB/RGBA, 表示向き) の指定の角に text を描く。
    px 指定は scale 倍する(縮小プレビュー用)。% 指定は img の大きさが基準。"""
    w, h = img.size
    if s["percent"]:
        size = min(w, h) * s["size_pct"] / 100
        mx, my = w * s["margin_x_pct"] / 100, h * s["margin_y_pct"] / 100
    else:
        size, mx, my = s["size"] * scale, s["margin_x"] * scale, s["margin_y"] * scale
    size = max(1.0, size)
    mx, my = min(mx, w * 0.45), min(my, h * 0.45)
    d = ImageDraw.Draw(img)
    font = get_font(size)
    l, t, r, b = d.textbbox((0, 0), text, font=font)
    fit = min((w - mx * 2) / max(1, r - l), (h - my * 2) / max(1, b - t))
    if fit < 1:  # はみ出す場合は収まる大きさまで縮める
        font = get_font(size * fit * 0.99)
        l, t, r, b = d.textbbox((0, 0), text, font=font)
    pos = s["position"]
    x = mx - l if pos in ("bl", "tl") else w - mx - r
    y = my - t if pos in ("tr", "tl") else h - my - b
    d.text((x, y), text, font=font, fill=parse_color(s["color"]) + (255,))


def _exif_date(exif):
    try:
        sub = exif.get_ifd(0x8769)
    except Exception:
        sub = {}
    for src, tag in ((sub, 36867), (sub, 36868), (exif, 306)):
        v = src.get(tag) if src else None
        if isinstance(v, bytes):
            v = v.decode("ascii", "ignore")
        if not v:
            continue
        try:
            d = datetime.datetime.strptime(str(v).strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S")
            return d.strftime("%Y/%m/%d %H:%M:%S")
        except ValueError:
            continue
    return None


class Loaded:
    pass


def load(path, max_side=None):
    """画像を開き、向きを直した RGB(A) 画像と入れる日時を返す。
    max_side を指定すると縮小して返し、scale に原寸との比率を入れる。"""
    try:
        img = Image.open(path)
    except Exception as e:  # 形式が違う・壊れている・読めない
        raise ValueError(diagnose(path, e))
    if img.format not in KINDS:
        raise ValueError("対応していない形式です(%s)" % img.format)
    out = Loaded()
    out.format = img.format
    # スマホの JPEG(MPO 形式)は 2 枚目以降が付属画像なので、動画扱いにしない
    out.animated = getattr(img, "n_frames", 1) > 1 and img.format != "MPO"
    orig_w, orig_h = img.size
    if max_side and img.format == "JPEG":
        img.draft("RGB", (max_side, max_side))
    try:
        img.load()
    except Exception as e:  # 途中で切れた画像など
        raise ValueError(diagnose(path, e))
    exif = img.getexif()
    out.exif = exif
    out.icc = img.info.get("icc_profile")
    date = _exif_date(exif)
    out.from_exif = date is not None
    if date is None:
        st = os.stat(path)
        date = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y/%m/%d %H:%M:%S")
    out.text = date
    if img.mode == "CMYK":
        out.icc = None
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if (img.mode in ("P", "LA", "PA") or "transparency" in img.info) else "RGB")
    method = _TRANSPOSE.get(exif.get(274, 1))
    if method is not None:
        img = img.transpose(method)
    disp_w = orig_h if _swaps(exif) else orig_w  # 原寸の表示向きでの幅
    if max_side and max(img.size) > max_side:
        r = max_side / max(img.size)
        img = img.resize((max(1, round(img.width * r)), max(1, round(img.height * r))), Image.Resampling.LANCZOS)
    out.img = img
    out.scale = img.width / disp_w  # 原寸に対する縮小率
    return out


_TRANSPOSE = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM,
              5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE, 8: Image.Transpose.ROTATE_90}


def _swaps(exif):
    return exif.get(274, 1) in (5, 6, 7, 8)


def make_preview(path, s, max_side=1600):
    ld = load(path, max_side)
    draw_stamp(ld.img, ld.text, s, ld.scale)
    return ld.img, ld.text, ld.from_exif


def diagnose(path, error=None):
    """画像として開けなかった理由を、中身を見て説明する"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(32)
    except OSError as e:
        return "ファイルを読めません: %s" % e
    info = "(%s バイト, 先頭 %s)" % (format(size, ","), head[:12].hex(" ").upper() or "なし")
    if size == 0:
        why = "ファイルが空です。OneDrive などで「オンライン専用」になっていないか、コピーに失敗していないか確認してください"
    elif head[4:8] == b"ftyp":
        brand = head[8:12].decode("ascii", "ignore")
        if brand in ("avif", "avis"):
            why = "AVIF 形式です(拡張子と中身が違います)"
        else:
            why = "HEIC/HEIF 形式です(拡張子と中身が違います)。"
            why += ("HEIC を読む部品が入っていません: %s" % HEIF_ERROR) if HEIF_ERROR else "この画像は読み込めませんでした"
    elif head[:2] == b"\xff\xd8":
        why = ("JPEG ですが読み込めません。" +
               ("このソフトに JPEG 読み込み部品が入っていません" if "JPEG" not in Image.OPEN
                else "ファイルが壊れているか、途中で切れている可能性があります"))
    elif head[:8] == b"\x89PNG\r\n\x1a\n":
        why = "PNG ですが読み込めません(壊れている可能性があります)"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        why = "WebP ですが読み込めません(壊れている可能性があります)"
    elif head[:4] in (b"II*\x00", b"MM\x00*"):
        why = "TIFF 形式です(RAW 画像の可能性があります。対応していません)"
    elif head[:4] == b"RIFF" or head[:3] == b"FUJ" or head[:4] == b"IIRO":
        why = "RAW などの特殊な形式です。対応していません"
    else:
        why = "画像ファイルとして認識できません"
    detail = ""
    if error is not None and not isinstance(error, Image.UnidentifiedImageError):
        detail = " [%s]" % (str(error) or error.__class__.__name__)
    return "画像を開けません: %s %s%s" % (why, info, detail)


def _unique(path):
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    i = 2
    while os.path.exists("%s_%d%s" % (stem, i, ext)):
        i += 1
    return "%s_%d%s" % (stem, i, ext)


def save_one(path, s, overwrite):
    """日時を入れて保存し、保存したパスを返す"""
    ld = load(path)
    fmt, out_ext, can_overwrite = KINDS[ld.format]
    if overwrite and not can_overwrite:
        raise ValueError("この形式は上書きできません(コピーして保存してください)")
    if ld.animated:
        raise ValueError("アニメーション・複数ページの画像には対応していません")
    draw_stamp(ld.img, ld.text, s, 1.0)
    img = ld.img
    exif = ld.exif
    if 274 in exif:
        exif[274] = 1  # 画素を表示向きに直したので向き情報は 1
    try:
        sub = exif.get_ifd(0x8769)
        if 0xA002 in sub:
            sub[0xA002], sub[0xA003] = img.width, img.height
    except Exception:
        pass
    kw = {}
    if fmt in ("JPEG", "PNG", "WEBP"):
        if len(exif):
            kw["exif"] = exif.tobytes()
        if ld.icc:
            kw["icc_profile"] = ld.icc
    if fmt == "JPEG":
        kw["quality"] = 95
        if ld.format in ("JPEG", "MPO"):
            kw["subsampling"] = "keep"
        img = img.convert("RGB")
    elif fmt == "WEBP":
        kw["quality"] = 95
    elif fmt == "BMP":
        img = img.convert("RGB")
    elif fmt == "TIFF":
        kw = {"compression": "tiff_lzw"}
    if overwrite:
        dest = path
    else:
        stem = os.path.splitext(path)[0]
        dest = _unique(stem + "_date" + out_ext)
    tmp = dest + ".tmp~"
    st = os.stat(path)
    try:
        try:
            img.save(tmp, format=fmt, **kw)
        except (OSError, ValueError, TypeError):
            kw.pop("subsampling", None)  # 稀な組み合わせは既定設定で再試行
            img.save(tmp, format=fmt, **kw)
        os.utime(tmp, (st.st_atime, st.st_mtime))
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dest
