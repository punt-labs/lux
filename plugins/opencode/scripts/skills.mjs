/** Generate OpenCode skills from the canonical Markdown. Validate every
 * cross-reference before writing. In --check mode leave the checkout intact.
 */
import { readFileSync, readdirSync, writeFileSync } from 'node:fs'

const source = new URL('../../../plugin/skills/', import.meta.url)
const output = new URL('../src/skills.generated.ts', import.meta.url)
const names = readdirSync(source, { withFileTypes: true })
  .filter((d) => d.isDirectory())
  .map((d) => d.name)
  .sort()

/** @param {string} text */
function adapt(text) {
  return text
    .replace(/\/?\blux:[\w-]+/g, (match) => {
      const name = match.slice(match.indexOf(':') + 1)
      if (!names.includes(name)) {
        throw Error(`Unknown Lux skill: ${name}`)
      }
      return `/lux/${name}`
    })
    .replaceAll('`$ARGUMENTS`', 'the user’s input')
}

/** @param {string} name */
function skill(name) {
  if (!/^[\w-]+$/.test(name)) {
    throw Error(`Invalid skill directory: ${name}`)
  }
  const markdown = readFileSync(new URL(`${name}/SKILL.md`, source), 'utf8').replaceAll(
    '\r\n',
    '\n',
  )
  // Accept only the catalog's folded descriptions and optional Claude permission list.
  // Reject schema changes instead of silently discarding new metadata.
  const header =
    /^---\nname: ([\w-]+)\ndescription: >\n((?: {2}[^\n]+\n)+)(?:allowed-tools:\n(?: {2}- [^\n]+\n)+)?---\n/.exec(
      markdown,
    )
  if (!header?.[2] || header[1] !== name) {
    throw Error(`Unexpected front matter: ${name}/SKILL.md`)
  }
  const description = adapt(header[2].trim().replaceAll('\n  ', ' '))
  const content = adapt(markdown.slice(header[0].length).trim())
  return { name: `lux/${name}`, description, content }
}

const generated = `// Generated from plugin/skills by node scripts/skills.mjs. Edit the Markdown there.
export const skills = ${JSON.stringify(names.map(skill), null, 2)}
`
if (process.argv[2] === '--check') {
  if (readFileSync(output, 'utf8').replaceAll('\r\n', '\n') !== generated) {
    throw Error('Stale Lux skills. Run node scripts/skills.mjs in plugins/opencode.')
  }
} else {
  writeFileSync(output, generated)
}
