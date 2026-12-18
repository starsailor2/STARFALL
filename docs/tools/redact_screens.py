"""Copy the final screens of real tests/live_task.py runs into docs/assets/screens/base/, with private parts blurred.

    .venv\\Scripts\\python.exe docs\\tools\\redact_screens.py

Blurred: browser tab titles, the profile pictures, the YouTube subscriptions list and the home feed's topic chips.
The regions fit 1920x1080 screens of Chrome + YouTube; check the output by eye before publishing new screens.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/assets/screens/base'
TABS, BROWSER_FACE, YOUTUBE_FACE = (0, 0, 1595, 50), (1822, 56, 1878, 102), (1834, 112, 1890, 164)
SUBSCRIPTIONS = (14, 466, 228, 766)
SCREENS = {  # name: (run folder in state/, regions)
    'search': ('live-task-8_ka6q66', [TABS, BROWSER_FACE, YOUTUBE_FACE, SUBSCRIPTIONS, (255, 168, 600, 214), (1168, 168, 1890, 214)]),
    'results': ('live-task-nxp72dbr', [TABS, BROWSER_FACE, YOUTUBE_FACE, SUBSCRIPTIONS]),
    'video': ('live-task-pgsnee3b', [TABS, BROWSER_FACE, YOUTUBE_FACE]),
}


def blur(image, box):
    region = image.crop(box).filter(ImageFilter.GaussianBlur(16))
    region = Image.blend(region, Image.new('RGB', region.size, (24, 24, 28)), .35)
    image.paste(region, box[:2])


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (run, regions) in SCREENS.items():
        image = Image.open(ROOT / 'state' / run / 'final-screen.png').convert('RGB')
        for box in regions:blur(image, box)
        image.save(OUT / f'{name}.png', optimize=True)
        print('wrote', OUT / f'{name}.png')
