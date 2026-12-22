import {
  readFileSync,
  writeFileSync,
  copyFileSync,
  mkdirSync,
  readdirSync,
} from "node:fs";
import { dirname } from "node:path";
const copy = (src, dest = src) => {
  mkdirSync(dirname("dist/" + dest), { recursive: true });
  copyFileSync(src, "dist/" + dest);
};
copy("app/browser.js", "browser.js");
copy("app/operations.js", "operations.js");
copy("app/sound.js");
copy("projects/wakwak/sheet.json", "sheet.json");
copy("site/index.html", "film.html");
const html = readFileSync("app/index.html", "utf8").replace(
  "<script>",
  '<script src="operations.js"></script><script src="browser.js"></script><script>',
);
writeFileSync("dist/index.html", html);
const specs = {},
  papers = [];
for (const name of readdirSync("library/pup")) {
  if (name.startsWith(".")) continue;
  const path = "library/pup/" + name + "/";
  const spec = (specs[name] = JSON.parse(readFileSync(path + "puppet.json")));
  for (const part of spec.parts) copy(path + part.name + ".png");
  for (const [part, options] of Object.entries(spec.variants || {}))
    for (const key of Object.keys(options))
      copy(path + "variants/" + part + "/" + key + ".png");
}
const sets = readdirSync("library/sets", { withFileTypes: true })
  .filter((d) => d.isDirectory())
  .map((d) => d.name);
for (const set of sets)
  for (const file of readdirSync("library/sets/" + set)) {
    if (!file.endsWith(".png") || file === "light.png") continue;
    papers.push(set + "/" + file);
    copy("library/sets/" + set + "/" + file);
  }
writeFileSync("dist/library.json", JSON.stringify({ specs, papers, sets }));
