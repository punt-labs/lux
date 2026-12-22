import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { mkdtempSync, rmSync, writeFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'

const script = fileURLToPath(new URL('../../install.sh', import.meta.url))
const run = (args, env = {}) => spawnSync('/bin/sh', [script, '--dry-run', ...args], {
  env: { PATH: '/nonexistent', ...env }, encoding: 'utf8', timeout: 5000,
})

test('bootstrap can preview any host or a CLI-only install before installing prerequisites', () => {
  for (const selection of ['none', 'pi', 'opencode', 'claude,pi,opencode,devin']) {
    const r = run(['--plugins', selection, '--non-interactive'], { LUX_PLUGINS: 'claude' })
    assert.equal(r.status, 0, r.stdout + r.stderr)
    assert.ok(r.stdout.includes(`plugins: ${selection}`))
  }
  assert.match(run(['--no-plugin']).stdout, /plugins: none/)
  assert.match(run([], { LUX_PLUGINS: 'opencode' }).stdout, /plugins: opencode/)
})

test('invalid or conflicting selections fail before side effects', () => {
  for (const value of ['', 'pi,pi', 'none,opencode', 'claude,', 'unknown', 'pi,,devin']) {
    assert.equal(run(['--plugins', value]).status, 2)
  }
  assert.equal(run(['--no-plugin', '--plugins=pi']).status, 2)
  assert.equal(run([], {LUX_NO_PLUGIN:'yes'}).status, 2)
})

test('old wheel keeps automatic Claude setup but rejects explicit unsupported hosts', t => {
  const dir=mkdtempSync(join(tmpdir(),'lux-legacy-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  const stub=(name,body)=>writeFileSync(join(dir,name),'#!/bin/sh\n'+body+'\n',{mode:0o755})
  stub('uv','if [ "$1 $2" = "tool dir" ]; then echo "$HOME"; fi')
  stub('lux','echo "$@" >> "$HOME/calls"')
  for(const cmd of ['curl','opencode','claude','pi','grep']) stub(cmd,'exit 0')
  stub('pgrep','exit 1')
  stub('python3','echo 13')
  const invoke=(...args)=>spawnSync('/bin/sh',[script,...args],{encoding:'utf8',env:{HOME:dir,PATH:dir},timeout:5000})
  const auto=invoke()
  assert.equal(auto.status,0,auto.stdout+auto.stderr)
  assert.match(readFileSync(join(dir,'calls'),'utf8'),/^install$/m)
  assert.notEqual(invoke('--plugins','opencode').status,0)
})

test('bootstrap forwards selection to the wheel and leaves CLI-only hosts headless', t => {
  const dir = mkdtempSync(join(tmpdir(),'lux-bootstrap-'))
  t.after(() => rmSync(dir,{recursive:true,force:true}))
  const stub = (name,body) => writeFileSync(join(dir,name),'#!/bin/sh\n'+body+'\n',{mode:0o755})
  stub('uv','if [ "$1 $2" = "tool dir" ]; then echo "$HOME"; fi')
  stub('lux','echo "$@" >> "$HOME/calls"\necho --plugins')
  for (const cmd of ['curl','opencode','git']) stub(cmd,'exit 0')
  stub('pgrep','exit 1')
  stub('python3','echo 13')
  for (const host of ['none','opencode']) {
    writeFileSync(join(dir,'calls'),'')
    const r=spawnSync('/bin/sh',[script,'--plugins',host],{encoding:'utf8',env:{HOME:dir,PATH:dir},timeout:5000})
    assert.equal(r.status,0,r.stderr+r.stdout)
    const calls=readFileSync(join(dir,'calls'),'utf8')
    assert.match(calls,new RegExp(`install --plugins ${host}`))
    assert.match(calls,new RegExp(`doctor --host ${host}`))
    assert.equal(calls.includes('display install'),host !== 'none')
  }
})
