// The OpenCode TUI supplies the renderer. No second renderer ships in the wheel.
declare module '@opentui/solid' {
  interface TextNode { readonly y: number; readonly width: number; readonly isDestroyed: boolean }
  export function createElement(tag: 'text' | 'span'): TextNode
  export function insert(node: TextNode, accessor: () => string | TextNode[]): void
  export function setProp(node: TextNode, name: 'height' | 'width' | 'wrapMode', value: number | string): void
  export function setProp(node: TextNode, name: 'onMouseDown', value: (event: { button: number, y: number }) => void): void
  export function setProp(node: TextNode, name: 'style', value: { fg: unknown, bold: boolean }, previous: object): void
}
