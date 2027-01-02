import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import test from 'node:test'
import type { Plugin, Skill } from '@opencode/plugin'
import { registerSkills } from '../src/skills.ts'
import { skills } from '../src/skills.generated.ts'

test('the packaged catalog matches all canonical skills and their references', () => {
  execFileSync(process.execPath, [
    fileURLToPath(new URL('../scripts/skills.mjs', import.meta.url)),
    '--check',
  ])
  assert.deepEqual(
    skills.map((s) => s.name),
    [
      'elements',
      'files-open',
      'scene-chart',
      'scene-dashboard',
      'scene-data-explorer',
      'scene-files',
      'scene-form',
      'scene-list',
      'scene-log',
      'scene-markdown',
      'scene-progress',
      'scene-table',
      'scene-three-in-a-row',
      'scene-tree',
    ].map((name) => `lux/${name}`),
  )
  for (const { name, description, content } of skills) {
    assert.ok(description.length && content.startsWith(`# /${name} `))
    assert.doesNotMatch(description + content, /lux:|lux-dev|mcp__|allowed-tools:|\$ARGUMENTS/)
    for (const [ref] of `${description} ${content}`.matchAll(/(?<![\w-]\/)lux\/[\w-]+/g)) {
      assert.ok(
        skills.some((s) => s.name === ref),
        `Unknown skill ${ref}`,
      )
    }
  }
  const reference = skills.find((s) => s.name === 'lux/elements')!.content
  for (const field of [
    'layout',
    'children',
    'columns',
    'patches',
    'filter',
    'owner_asked',
    'frame_end',
  ]) {
    assert.ok(reference.includes(field), `Missing ${field}`)
  }
})

test('an existing ID or slash name blocks registration before any additions', async () => {
  const added: Skill.Info[] = []
  let existing: Skill.Info[] = []
  const ctx = {
    command: { transform: () => {} },
    skill: {
      transform: (apply: (editor: unknown) => void) =>
        apply({
          list: () => existing,
          add: (s: Skill.Info) => added.push(s),
        }),
    },
  } as unknown as Plugin.Context
  await registerSkills(ctx)
  assert.equal(added.length, 14)
  const last = added.at(-1)!
  const first = added[0]!
  added.length = 0
  for (const collision of [
    { ...last, id: 'other' },
    { ...last, name: 'other' },
  ]) {
    existing = [collision as Skill.Info]
    await assert.rejects(registerSkills(ctx), /lux\/scene-tree/)
    assert.deepEqual(added, [])
  }
  existing = [{ ...first, name: 'unrelated', id: 'unrelated' } as Skill.Info]
  await registerSkills(ctx)
  assert.deepEqual(
    added.map((s) => s.name),
    skills.map((s) => s.name),
  )
})

test('the form command uses the invoking owner’s live delivery preference', async () => {
  const prompts: string[] = []
  type Command = { name: string; execute(input: object): Promise<void> }
  const commands: Command[] = []
  const ctx = {
    skill: { transform() {} },
    command: {
      transform: (apply: (editor: unknown) => void) =>
        apply({
          add: (command: Command) => commands.push(command),
        }),
    },
    session: {
      prompt: async ({ text }: { text: string }) => {
        prompts.push(text)
      },
    },
  } as unknown as Plugin.Context
  await registerSkills(ctx, (id) => id === 'ses_A')
  const form = commands.find((c) => c.name === 'lux/scene-form')!
  for (const sessionID of ['ses_A', 'ses_B']) {
    await form.execute({ sessionID, prompt: { text: 'Form' } })
  }
  assert.match(prompts[0]!, /end this turn/)
  assert.match(prompts[1]!, /bounded private receive/)
})
