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
  // OpenCode 2.6 lists skills and slash commands separately. Attach the native
  // skill to the user's prompt so its body stays in one place.
  await ctx.command.transform(editor => {
    for (const { name, description } of skills) {
      editor.add({ name, description, async execute({ sessionID, prompt, delivery }) {
        const attachments = prompt.skills ?? []
        await ctx.session.prompt({ sessionID, delivery, ...prompt,
          text: prompt.text || `Use /${name}`,
          skills: attachments.some(s => s.id === name) ? attachments : [...attachments, { id: name }],
        })
      } })
    }
  })
}
