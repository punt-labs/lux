import { readFileSync, readdirSync, writeFileSync } from 'node:fs'

const source = new URL('../../../plugin/skills/', import.meta.url)
const output = new URL('../src/skills.generated.ts', import.meta.url)
const names = readdirSync(source, { withFileTypes: true }).filter(d => d.isDirectory()).map(d => d.name).sort()

function adapt(text) {
  return text.replace(/\/?\blux:([\w-]+)/g, (_, name) => {
    if (!names.includes(name)) throw Error(`Unknown Lux skill: ${name}`)
    return `/lux/${name}`
  }).replaceAll('`$ARGUMENTS`', 'the user’s input')
}

function skill(name) {
  const markdown = readFileSync(new URL(`${name}/SKILL.md`, source), 'utf8').replaceAll('\r\n', '\n')
  // Accept only the catalog's folded descriptions and optional Claude permission list.
  // Reject schema changes instead of silently discarding new metadata.
  const header = /^---\nname: ([\w-]+)\ndescription: >\n((?:  [^\n]+\n)+)(?:allowed-tools:\n(?:  - [^\n]+\n)+)?---\n/.exec(markdown)
  if (!header || header[1] !== name) throw Error(`Unexpected front matter: ${name}/SKILL.md`)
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
