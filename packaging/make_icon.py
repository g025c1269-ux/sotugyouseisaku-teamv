"""タイトル画面の葉っぱモチーフをベースに複数解像度入り Windows アイコン (packaging/ecosystem.ico) を生成する。

使い方:
    python packaging/make_icon.py
    python packaging/make_icon.py --output packaging/ecosystem.ico
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw

ICON_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "ecosystem.ico"


def render_leaf_icon(canvas_size=1024):
    """スーパーサンプリング用の高解像度 RGBA 画像に葉っぱアイコンを描く。"""
    img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = canvas_size
    c = s // 2

    # 草原テーマの背景円 + 外枠リング
    margin = int(s * 0.04)
    ring_w = max(4, int(s * 0.055))
    draw.ellipse(
        (margin, margin, s - margin, s - margin),
        fill=(222, 238, 184, 255),
        outline=(76, 146, 52, 255),
        width=ring_w,
    )

    # 内側の淡いハイライトリング
    inner_margin = margin + ring_w + int(s * 0.025)
    draw.ellipse(
        (inner_margin, inner_margin, s - inner_margin, s - inner_margin),
        outline=(166, 198, 122, 180),
        width=max(2, int(s * 0.015)),
    )

    # 葉っぱ本体 (やや丸みのあるシルエット)
    leaf_w = int(s * 0.36)
    leaf_top = int(s * 0.16)
    leaf_bottom = int(s * 0.76)
    leaf_box = (c - leaf_w // 2, leaf_top, c + leaf_w // 2, leaf_bottom)
    draw.ellipse(leaf_box, fill=(76, 146, 52, 255))

    # 葉っぱ右半分の明るいトーン (立体感)
    highlight_mask = Image.new("L", (s, s), 0)
    mask_draw = ImageDraw.Draw(highlight_mask)
    mask_draw.ellipse(leaf_box, fill=255)
    mask_draw.rectangle((0, 0, c, s), fill=0)
    highlight_layer = Image.new("RGBA", (s, s), (112, 180, 74, 255))
    img.paste(highlight_layer, (0, 0), highlight_mask)
    draw = ImageDraw.Draw(img)

    # 中央の葉脈と茎
    stem_w = max(3, int(s * 0.036))
    draw.line((c, int(s * 0.32), c, int(s * 0.85)), fill=(28, 66, 34, 255), width=stem_w)
    # 細い側脈 2 対
    vein_w = max(2, int(s * 0.022))
    draw.line((c, int(s * 0.48), c - int(s * 0.10), int(s * 0.39)), fill=(28, 66, 34, 210), width=vein_w)
    draw.line((c, int(s * 0.48), c + int(s * 0.10), int(s * 0.39)), fill=(28, 66, 34, 210), width=vein_w)
    draw.line((c, int(s * 0.61), c - int(s * 0.11), int(s * 0.52)), fill=(28, 66, 34, 210), width=vein_w)
    draw.line((c, int(s * 0.61), c + int(s * 0.11), int(s * 0.52)), fill=(28, 66, 34, 210), width=vein_w)

    return img


def generate_icon(output_path=DEFAULT_OUTPUT):
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    master = render_leaf_icon(1024)
    master.save(output, format="ICO", sizes=ICON_SIZES)
    return output


def main():
    parser = argparse.ArgumentParser(description="Generate multi-resolution ecosystem.ico")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output .ico path")
    args = parser.parse_args()
    out = generate_icon(args.output)
    print(f"アイコンを生成しました: {out}")


if __name__ == "__main__":
    main()
