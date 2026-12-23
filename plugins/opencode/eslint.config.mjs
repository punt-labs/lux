// Resolve globs from the repository root so the packaged doctor and installer
// tests get the same checks as files inside the native package.
import js from '@eslint/js'
import ts from 'typescript-eslint'
import jsdoc from 'eslint-plugin-jsdoc'
import { defineConfig } from 'eslint/config'

export default defineConfig([
  {
    files: ['**/*.{ts,mts,cts,tsx,js,mjs,cjs,jsx}'],
    languageOptions: {
      parser: ts.parser,
      parserOptions: { project: './tsconfig.json', tsconfigRootDir: import.meta.dirname },
    },
    plugins: { '@typescript-eslint': ts.plugin },
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    rules: {
      ...js.configs.recommended.rules,
      // The compiler checks bindings in both TS and checked JS.
      'no-undef': 'off',
      'no-unused-vars': 'off',
      'no-redeclare': 'off',
      'no-unused-expressions': 'error',
      'no-empty': 'error',
      curly: ['error', 'all'],
      'one-var': ['error', 'never'],
      'no-empty-function': ['error', { allow: ['methods', 'asyncMethods', 'arrowFunctions'] }],
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-floating-promises': [
        'error',
        {
          allowForKnownSafeCalls: [
            { from: 'package', package: 'node:test', name: ['test', 'default'] },
          ],
        },
      ],
      '@typescript-eslint/no-misused-promises': 'error',
      '@typescript-eslint/only-throw-error': 'error',
      '@typescript-eslint/no-unsafe-assignment': 'error',
      '@typescript-eslint/no-unsafe-call': 'error',
      '@typescript-eslint/no-unsafe-member-access': 'error',
      '@typescript-eslint/no-unsafe-return': 'error',
      '@typescript-eslint/no-unsafe-argument': 'error',
      '@typescript-eslint/await-thenable': 'error',
      '@typescript-eslint/no-unnecessary-type-assertion': 'error',
    },
  },
  {
    files: ['plugins/opencode/src/**/*.{ts,mjs}'],
    ignores: ['**/commands.generated.ts', '**/skills.generated.ts'],
    plugins: { jsdoc },
    rules: {
      'no-restricted-imports': ['error', { patterns: ['../*', '**/test/**', '**/scripts/**'] }],
      'no-restricted-syntax': [
        'error',
        {
          selector:
            'CallExpression[callee.property.name="catch"] > ArrowFunctionExpression[body.type="Identifier"][body.name="undefined"]',
          message:
            'Handle a rejected operation explicitly. Describe an intended fallback at the call site.',
        },
      ],
      'jsdoc/require-jsdoc': [
        'error',
        {
          publicOnly: true,
          require: { ClassDeclaration: true, FunctionDeclaration: true, MethodDefinition: true },
          contexts: [
            'TSInterfaceDeclaration',
            'TSTypeAliasDeclaration',
            'ExportNamedDeclaration > VariableDeclaration',
            'TSMethodSignature',
          ],
        },
      ],
    },
  },
])
