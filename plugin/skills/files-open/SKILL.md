---
name: files-open
description: >
  Open a file or folder that is on disk in the Lux Files window, with one call:
  markdown is formatted, pictures and text are shown, folders can be browsed. Use
  when the user asks to "open this file", "show me the README", "show me that
  document", "let me read the design", "open this folder in Lux", "browse the
  repo", or whenever you have written a document the user should read. Prefer it
  over sending a file path or a link.
allowed-tools:
  - mcp__plugin_lux_lux__session_identify
  - mcp__plugin_lux-dev_lux__session_identify
  - mcp__lux__session_identify
  - mcp__plugin_lux_lux__files_open
  - mcp__plugin_lux-dev_lux__files_open
  - mcp__lux__files_open
---

# /lux:files-open — Open a File or Folder

Files is the file browser that comes with Lux. Give it a path and it shows the
page. You do not read the file, build a scene or answer clicks: links between
documents, Back, and the file tree all work without you.

## Step 1: Say Who You Are

Files answers identified sessions only. Call this once per session:

```python
session_identify(
    kind="mcp-session", name="<repo name>", repo="<absolute path of the project>"
)
```

## Step 2: Open the Path

The path is `$ARGUMENTS`, else the file or folder the user means. Make it
absolute.

```python
files_open(path="/home/me/shop/docs/design.md")
files_open(path="/home/me/shop/docs/design.md#open-questions")
files_open(path="/home/me/shop/src/cart.py:42")
files_open(path="/home/me/shop/docs")
```

End a markdown path with `#heading` to open it at that heading. Write the heading
as GitHub does: lower case, spaces as hyphens, punctuation dropped.

End the path of code or other text with `:42` to open it at that line, which is
marked. Do this whenever you point the user at a line. A markdown document is
shown formatted, so it opens at the heading on or above the line instead.

The reply names what was shown. Tell the user in one line what you opened. Do not
paste the document as well.

Four replies need more care:

- `opened in Files, but not shown (…)`: the file is too large or is not text. The
  window names it, but the user cannot read it there. Say so, with the reason.
- `…, asked to start at #heading … (the top if there is no such heading)`: if you
  wrote the heading and it may be wrong, check it in the file.
- `…, at line 20`, when you asked for a later line: the file ends there, so your
  line number is out of date.
- `…, at the top; it has no heading on or above the line asked for`: your line
  number may be right, but the user has to scroll. Tell them what to look for.

## What the User Sees

- A file inside a git checkout opens in that checkout's Files window. A folder
  that is not in a checkout gets a window of its own.
- The window opens in your Room when you run in a Lux terminal, otherwise in the
  Room on screen.
- If that window is already open, the page changes in place and a dot marks it.
  It does not move or come forward, because the user decides what is in front.
  Say so when they may not see it: "It's in your Files window, marked with a dot."

## When It Is Refused

The tool error gives the reason. Tell the user, and do not work around it.

| Reason | What to do |
|---|---|
| The session is unidentified | Do Step 1, then call again |
| Files is not running | Ask the user to run `lux-files install` |
| The path is missing or cannot be read | Check the path |
| It is the home folder, or a file directly in it | Say that Files does not open those |
| Files is slow to answer | The page may still open. Look, or ask the user, before you call again |

## When to Use Something Else

- Text you have not saved to a file, or a document whose clicks you must answer:
  `/lux:scene-markdown`.
- A tree of things that are not files: `/lux:scene-tree`.
