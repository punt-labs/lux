/** Use the installed plugin manifest as the version source for both MCP handshakes. */
import { readFileSync } from 'node:fs'
import { z } from 'zod'

/** Abort initialization if the package cannot identify itself to the Hub. */
export const version = z
  .object({ version: z.string().min(1) })
  .parse(JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'))).version
