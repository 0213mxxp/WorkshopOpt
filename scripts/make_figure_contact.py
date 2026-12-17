from pathlib import Path
import json
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1]
images = sorted((root/"outputs").glob("*/figures/*.png"))
width,height = 630,350
canvas = Image.new("RGB",(width*3,height*max(1,(len(images)+2)//3)),"#EAF0F5")
draw = ImageDraw.Draw(canvas)
for i,file in enumerate(images):
    image = Image.open(file).convert("RGB")
    image.thumbnail((width-20,height-40))
    x,y = (i%3)*width,(i//3)*height
    canvas.paste(image,(x+(width-image.width)//2,y+20))
    draw.text((x+15,y+height-18),file.stem,fill="#14283F")
canvas.save(root/"outputs/figure-contact-sheet.png")
reports = []
for file in sorted((root/"outputs").glob("*/figures/*.qa.json")):
    data = json.loads(file.read_text(encoding="utf-8"))
    reports.append(dict(figure=file.relative_to(root).as_posix(),verdict=data["verdict"],summary=data["summary"]))
assert all(r["summary"]["fail"]==0 and r["summary"]["warn"]==0 for r in reports)
(root/"outputs/figure-qa-summary.json").write_text(json.dumps(dict(reports=reports,single_panel_alignment="not applicable; each export has one data panel, optional colorbar",intentional_overlays="Machine labels are contained inside equipment/slot rectangles in the layout figures.",passed=True),ensure_ascii=False,indent=2),encoding="utf-8")
print(f"Saved contact sheet and {len(reports)} PASS figure audits.")
