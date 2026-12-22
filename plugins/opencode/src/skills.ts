import { fileURLToPath } from 'node:url'
import { type Plugin, Skill } from '@opencode/plugin'
import { skills } from './skills.generated.ts'

export async function registerSkills(ctx: Plugin.Context): Promise<void> {
  const path = Skill.Info.fields.path.make(fileURLToPath(new URL('./skills.generated.ts', import.meta.url)))
  await ctx.skill.transform(editor => {
    const occupied = new Set<string>(editor.list().flatMap(s => [s.id, s.name]))
    for (const { name } of skills) {
      if (occupied.has(name)) throw Error(`Conflicting Lux skill: /${name}`)
      occupied.add(name)
    }
    for (const { name, description, content } of skills) {
      editor.add({ id: Skill.ID.make(name), name: Skill.Name.make(name), path, description, content })
    }
  })
}
