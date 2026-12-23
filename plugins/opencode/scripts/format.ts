/** Format the same inventory as the compiler, except byte-checked generator output. */
import { execFileSync } from 'node:child_process'
import { generated, packageFiles, packageRoot } from './sources.ts'

const action = process.argv[2]
if (action !== '--check' && action !== '--write') {
  throw Error('Expected --check or --write')
}
const files = packageFiles.filter((file) => !generated.has(file))
execFileSync(
  process.execPath,
  [
    'node_modules/prettier/bin/prettier.cjs',
    '--config',
    '.prettierrc.json',
    action,
    '--',
    ...files,
    'package.json',
    '../catalog.json',
    'coverage-baseline.json',
    'tsconfig*.json',
    '.prettierrc.json',
  ],
  { cwd: packageRoot, stdio: 'inherit' },
)
