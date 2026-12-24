// `node --test <pattern>` succeeds when the pattern matches nothing, so a renamed
// folder or suffix would look like a passing run. This finds the files itself and
// fails if there are none.
//   node test-support/runTests.js <folder> <suffix> [node --test options]
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync } from "node:fs";

const [folder, suffix, ...options] = process.argv.slice(2);
const files = existsSync(folder)
  ? readdirSync(folder, { recursive: true })
    .filter((name) => name.endsWith(suffix))
    .map((name) => `${folder}/${name.replaceAll("\\", "/")}`)
    .sort()
  : [];

if (!files.length) {
  console.error(`No test files ending in "${suffix}" under ${folder}/`);
  process.exit(1);
}
process.exit(spawnSync(process.execPath, ["--test", ...options, ...files], { stdio: "inherit" }).status ?? 1);
