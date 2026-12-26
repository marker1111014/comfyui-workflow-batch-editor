import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication


def render_icon(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])

    size = 512
    img = QImage(size, size, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # 1. Squircle background
    margin = 24
    bg_rect = QRectF(margin, margin, size - margin * 2, size - margin * 2)
    bg_grad = QLinearGradient(0, 0, size, size)
    bg_grad.setColorAt(0.0, QColor("#1A1F35"))
    bg_grad.setColorAt(1.0, QColor("#0B0D14"))

    p.setBrush(QBrush(bg_grad))
    p.setPen(QPen(QColor("#383264"), 6))
    p.drawRoundedRect(bg_rect, 108, 108)

    # Subtle top-left violet glow
    glow = QRadialGradient(160, 140, 260)
    glow.setColorAt(0.0, QColor(124, 92, 255, 70))
    glow.setColorAt(1.0, QColor(124, 92, 255, 0))
    p.setBrush(QBrush(glow))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(bg_rect, 108, 108)

    # 2. Back card (stacked batch layer)
    back_rect = QRectF(146, 132, 228, 152)
    p.setBrush(QColor("#1D2338"))
    p.setPen(QPen(QColor("#3B456B"), 4))
    p.drawRoundedRect(back_rect, 24, 24)

    # 3. Front card (active workflow node)
    front_rect = QRectF(108, 196, 236, 168)
    front_grad = QLinearGradient(front_rect.topLeft(), front_rect.bottomRight())
    front_grad.setColorAt(0.0, QColor("#25224A"))
    front_grad.setColorAt(1.0, QColor("#151929"))
    p.setBrush(QBrush(front_grad))
    p.setPen(QPen(QColor("#7C5CFF"), 5))
    p.drawRoundedRect(front_rect, 26, 26)

    # Card header bar accent
    p.setBrush(QColor("#7C5CFF"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(132, 222, 92, 14), 7, 7)

    # Prompt lines inside front card
    p.setBrush(QColor("#525B7A"))
    p.drawRoundedRect(QRectF(132, 258, 180, 12), 6, 6)
    p.drawRoundedRect(QRectF(132, 286, 140, 12), 6, 6)
    p.setBrush(QColor("#34D399"))
    p.drawRoundedRect(QRectF(132, 316, 86, 14), 7, 7)

    # 4. Node connection bezier curve + ports
    link_grad = QLinearGradient(344, 280, 404, 190)
    link_grad.setColorAt(0.0, QColor("#7C5CFF"))
    link_grad.setColorAt(1.0, QColor("#38BDF8"))
    p.setPen(QPen(QBrush(link_grad), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath(QPointF(344, 280))
    path.cubicTo(QPointF(410, 280), QPointF(370, 188), QPointF(412, 188))
    p.drawPath(path)

    # Port dots
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#A78BFA"))
    p.drawEllipse(QPointF(344, 280), 11, 11)
    p.setBrush(QColor("#38BDF8"))
    p.drawEllipse(QPointF(412, 188), 11, 11)

    # 5. Four-point sparkle in bottom-right
    cx, cy, r_out, r_in = 376.0, 366.0, 42.0, 14.0
    star = QPainterPath(QPointF(cx, cy - r_out))
    star.quadTo(QPointF(cx + r_in, cy - r_in), QPointF(cx + r_out, cy))
    star.quadTo(QPointF(cx + r_in, cy + r_in), QPointF(cx, cy + r_out))
    star.quadTo(QPointF(cx - r_in, cy + r_in), QPointF(cx - r_out, cy))
    star.quadTo(QPointF(cx - r_in, cy - r_in), QPointF(cx, cy - r_out))
    star_grad = QLinearGradient(cx - r_out, cy - r_out, cx + r_out, cy + r_out)
    star_grad.setColorAt(0.0, QColor("#FDE047"))
    star_grad.setColorAt(1.0, QColor("#F59E0B"))
    p.setBrush(QBrush(star_grad))
    p.drawPath(star)

    p.end()

    raw_png = out_dir / "app_icon_512.png"
    img.save(str(raw_png), "PNG")

    pil_img = Image.open(raw_png).convert("RGBA")
    png_256 = pil_img.resize((256, 256), Image.Resampling.LANCZOS)
    png_path = out_dir / "app_icon.png"
    png_256.save(png_path, "PNG")

    ico_path = out_dir / "app_icon.ico"
    pil_img.save(
        ico_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    raw_png.unlink(missing_ok=True)
    print(f"Generated {png_path} and {ico_path}")


if __name__ == "__main__":
    render_icon(Path(__file__).resolve().parent.parent / "assets")
