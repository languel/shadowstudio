"""cut_set.py <frame.png> <out_dir> [solid=0.75] : split an empty set plate into paper layers.

front.png  - solid black paper (near palms, ground, the vignette mask): goes in front of the puppets
back.png   - translucent layers (distant forest, reflections): behind the puppets, keeps its grey level
light.png  - the measured backlight envelope (for reference; the stage relights with its own tint)
"""
import sys, os, numpy as np, cv2
import paper
im = cv2.imread(sys.argv[1]); out = sys.argv[2]; solid = float(sys.argv[3]) if len(sys.argv) > 3 else 0.75
os.makedirs(out, exist_ok=True)
L = paper.backlight_of(im)
a = paper.alpha_of(im)
front = np.clip((a - solid) / 0.15, 0, 1)
back = a * (1 - front)
for n, v in (("front", front), ("back", back), ("light", L)):
    cv2.imwrite(f"{out}/{n}.png", (np.clip(v, 0, 1) * 255).astype(np.uint8))
print("front cover", float((front > 0.5).mean()), "back mean", float(back[front < 0.5].mean()))
