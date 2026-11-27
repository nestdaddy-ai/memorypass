"""Render docs/demo.gif: a typed terminal session built from real memorypass output (see the LINES below)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, PAD, LH = 980, 372, 26, 30
BG, FG, DIM, OK, PROMPT, HIL = (13, 17, 23), (230, 237, 243), (139, 148, 158), (63, 185, 80), (88, 166, 255), (255, 213, 79)
FONT = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 18)
BOLD = ImageFont.truetype("C:/Windows/Fonts/consolab.ttf", 18)

# (kind, text): "cmd" lines are typed, "out" lines appear at once, "note" is a dim comment.
LINES = [
    ("cmd", "pipx install memorypass"),
    ("out", "  installed package memorypass 0.1.1"),
    ("cmd", "memorypass import chatgpt-export.zip claude-export.zip"),
    ("out", "[OK] chatgpt-export.zip: chatgpt, 1 conversation, 3 messages"),
    ("out", "[OK] claude-export.zip: claude, 1 conversation, 2 messages"),
    ("cmd", "memorypass search vegetarian kyoto"),
    ("out", "#1 [chatgpt] Trip to Kyoto (2024-11-19): I am [vegetarian], plan a [Kyoto] food day"),
    ("cmd", "memorypass install claude-desktop"),
    ("out", "[OK] Added memorypass to claude_desktop_config.json. Restart claude-desktop to load it."),
    ("note", "# Claude, Cursor and Claude Code now know you from the first message."),
]


def draw(lines_done, typing=None):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse((PAD + i * 22, 14, PAD + i * 22 + 12, 26), fill=c)
    d.text((W // 2 - 60, 10), "memorypass", font=FONT, fill=DIM)
    y = 52
    shown = lines_done + ([typing] if typing else [])
    for kind, text in shown:
        if kind == "cmd":
            d.text((PAD, y), "$", font=BOLD, fill=PROMPT)
            d.text((PAD + 22, y), text, font=BOLD, fill=FG)
        elif kind == "note":
            d.text((PAD, y), text, font=FONT, fill=HIL)
        else:
            colour = OK if text.startswith("[OK]") else FG
            x = PAD
            for part in text.replace("[vegetarian]", "\x00vegetarian\x00").replace("[Kyoto]", "\x00Kyoto\x00").split("\x00"):
                hi = part in ("vegetarian", "Kyoto")
                d.text((x, y), part, font=BOLD if hi else FONT, fill=HIL if hi else colour)
                x += d.textlength(part, font=BOLD if hi else FONT)
        y += LH
    return img


frames, durations, done = [], [], []
frames.append(draw(done))
durations.append(600)
for kind, text in LINES:
    if kind == "cmd":
        for n in range(0, len(text) + 1, 2):
            frames.append(draw(done, ("cmd", text[:n] + "_")))
            durations.append(45)
        frames.append(draw(done, ("cmd", text)))
        durations.append(350)
    done.append((kind, text))
    frames.append(draw(done))
    durations.append(900 if kind != "cmd" else 250)
durations[-1] = 3500

out = Path(__file__).with_name("demo.gif")
frames[0].save(out, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
print(out, len(frames), "frames", out.stat().st_size // 1024, "KB")
