import { executable } from './executable.ts'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { relative, resolve } from 'node:path'

/** Use the checkout, independent of tsconfig, npm files and test discovery. */
export const root = fileURLToPath(new URL('../../../', import.meta.url))
export const sources = execFileSync(
  executable('git'),
  ['ls-files', '--cached', '--others', '--exclude-standard', '-z'],
  { cwd: root, encoding: 'utf8' },
)
  .split('\0')
  // Pi has its own SDK, tsconfig and lint project under make check-plugin-pi.
  .filter((path) => !path.startsWith('plugins/pi/'))
  .filter((path) => /\.[cm]?[jt]sx?$/.test(path))
  .sort()

/** Keep command-line tools independent of the caller's working directory. */
export const packageRoot = resolve(import.meta.dirname, '..')
export const packageFiles = sources.map((file) => relative(packageRoot, resolve(root, file)))
export const generated = new Set(['src/commands.generated.ts', 'src/skills.generated.ts'])
export const runtime = packageFiles.filter(
  (file) => file.startsWith('src/') && !generated.has(file) && !file.endsWith('.d.ts'),
)
