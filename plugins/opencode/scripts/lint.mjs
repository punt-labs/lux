// Use one lint invocation across the repository, including paths outside npm.
import { ESLint } from 'eslint'
import { fileURLToPath } from 'node:url'
import { sources, root } from './sources.ts'

const eslint = new ESLint({
  cwd: root,
  overrideConfigFile: fileURLToPath(new URL('../eslint.config.mjs', import.meta.url)),
})
const results = await eslint.lintFiles(sources)
const formatter = await eslint.loadFormatter(process.argv[2] ?? 'stylish')
console.log(await formatter.format(results))
if (results.length !== sources.length || results.some((r) => r.errorCount || r.warningCount)) {
  process.exitCode = 1
}
