"""gen_character.py <out_dir> "<prompt>" [n] : sd-turbo sketches of a new paper-cut character (cutting-table helper).
One step per image, so a sheet of candidates takes seconds. Weights from $HF_HOME (stabilityai/sd-turbo, fp16)."""
import sys, os, torch, numpy as np, cv2
from diffusers import AutoPipelineForText2Image
out, prompt = sys.argv[1], sys.argv[2]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 12
os.makedirs(out, exist_ok=True)
pipe = AutoPipelineForText2Image.from_pretrained("stabilityai/sd-turbo", torch_dtype=torch.float16, variant="fp16").to("mps")
tiles = []
for s in range(n):
    g = torch.Generator("cpu").manual_seed(s)
    im = pipe(prompt, num_inference_steps=1, guidance_scale=0.0, generator=g, height=512, width=512).images[0]
    a = np.array(im)[:, :, ::-1]; cv2.imwrite(f"{out}/c{s:02d}.png", a)
    t = cv2.resize(a, (256, 256)); cv2.putText(t, str(s), (4, 20), 0, 0.7, (0, 0, 255), 2); tiles.append(t)
while len(tiles) % 6: tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(f"{out}/sheet.jpg", np.vstack([np.hstack(tiles[i:i + 6]) for i in range(0, len(tiles), 6)]))
