# Files: browsing one repository in Lux

Status: approved and built on 2026-12-27. Issue PL-2378.

## Recommendation

Build **Files**, one small applet in its own package, `punt-lux-files`. It adds
a menu entry for each repository where Lux is enabled. The entry opens one
frame: the tree on the left, the document on the right, and a divider the person
can drag. No agent and no model take part. It needs five changes to the Display.

**One limit to know first.** On a repository of about 5,000 files, a menu click
or a file click can take more than the 100 ms target (DES-061). The Hub alone
took 54 to 187 ms to accept the frame. See "Times".

## What upstream file browsers do that this will not

The bar is to expose what they can do. The first version leaves these out:

- **File size column.**
- **Date column.**
- **File icons.**
- **Sorting.** Folders come first, then files, by name.

## The problem

A README in Lux looks good, but a click on a link to another file does nothing
until an agent picks the click up. A person cannot read their own repository in
Lux without asking someone else to turn the page.

## The bar

These upstream examples were run on a private X display.

| Example | What it offers | Use here |
|---|---|---|
| ImFileDialog (bundled with imgui-bundle) | Back, forward, up, a path bar, search, sortable Name, Date and Size columns, icon and preview views | **Sets the bar** |
| Dear ImGui tree in a table (rebuilt on this repository) | Connecting lines, striped rows, a size column | Sets the bar for tree rows |
| Dear ImGui Property editor | A filter over a tree, beside a detail pane | The same shape |
| Dear ImGui Assets Browser | A grid of 10,000 selectable tiles | Not used: it is for pictures of assets |
| `portable_file_dialogs` | The desktop's own dialog | Not judged: no window appeared on the private display |

ImFileDialog cannot be used itself. It runs in the Display and reads the
Display's disk, leaves the repository, and lists hidden folders.

## What the person sees

```text
+-- host :: Files :: lux ----------------------------------------------+
| [Filter files    ] ‖ [< Back] [Forward >]  docs/user-guide.md        |
|  > docs            ‖ Not opened: ../x is outside this repository.    |
|  > src             ‖ +-- Contents -+-- the document ---------------+ |
|    README.md       ‖                                                 |
+----------------------------------------------------------------------+
```

The tree takes 28% of the width to begin with. The person drags the divider
(`‖`) and Lux remembers it. The divider is a thin line that brightens under the
pointer, as frame borders do. Each side has the frame's normal padding and
scrolls by itself. The tree is never narrower than about 220 px. The amber line
is there only after a refusal. Back and Forward are disabled when there is nowhere to go.

### Opening

1. Choose **Services ▸ *host* ▸ Files ▸ lux**.
2. The frame opens with `README.md`. With no README, the right side says
   "Choose a file in the tree."
3. Choosing the entry again raises the frame. It does not reset it.

### Opening by path

`lux-files open <path>` and the MCP tool `files_open` ask Files to show a path
(DES-168). The Hub relays the request (DES-107) and returns what was shown or why
not.

| Path | What opens |
|---|---|
| In a git checkout | That checkout's frame, with the file or folder selected |
| Ignored, hidden or empty folder of a checkout | That folder, in a frame of its own |
| Any other folder, or a file in one | That folder, in a frame of its own |
| `guide.md#terminals` | The document at that heading |
| `app.py:12`, `app.py:12:5` or `app.py:12:` | The file with line 12 in view and marked; the last line when 12 is past the end. The column is not used |
| `guide.md:12` | The document at the heading on or above line 12, else its top |
| The home folder, or a file directly in it | Nothing: refused |

- The caller needs a Room. The Hub gives Files a one-use permit for that
  request. A new frame opens in the caller's Room.
- A frame already open changes its page and gets a dot. It is not moved, undocked,
  raised or focused.
- A name that is on disk as written wins: `take:3` opens the file `take:3`.
- The mark stays through Back and a change of theme. It goes when the file is
  opened again without a line, or its window closes.
- A folder outside git is listed by walking it: at most 5,000 files, no hidden
  names. The tree says when it stops.
- The folder joins the menu. **Remove from menu** in its frame takes it off;
  closing the frame does not.
- Once the Hub confirms the page, the open has succeeded. If the menu entry
  is delayed, Files keeps the page and its history and retries registration.
  It does not repeat the open.

### Reading

| Action | Result |
|---|---|
| Click a file in the tree | The file replaces the document. |
| Click a link to a file | That file opens. The tree opens its folders, selects it and scrolls to it. |
| Click a link to a folder | The folder opens in the tree. Its README shows, if it has one. |
| Click a `#heading` link in the same file | Scrolls there (the Display does this today). |
| Click a web link | Opens in the browser (today). |
| Click `guide.md#terminals` | Opens `guide.md` at that heading. |
| Back, Forward | The earlier or later file, at the place it was left. A file that no longer opens is passed over, and the amber line says why. |

A file visited twice has one remembered place, the latest. A link is resolved
from the folder of the document that holds it.

### Finding a file

- Typing in the filter box replaces the tree with a flat list of matches. Each
  row shows the file name, then its folder dimmed, so the name is not what gets
  cut. A file below the sixteenth folder shows its path from there as the name.
- Every word typed must appear in the path. Case is ignored. `split test` finds
  `tests/test_split_pane.py`.
- Clicking a row opens the file. Enter opens the first row.
- Escape empties the box. The tree returns and scrolls to the open file.
- With no match the list says "No matches."
- The filter runs in the Display, so typing never waits for the Hub.

### What is listed

Files lists what git would show:

```text
git -c core.fsmonitor=false ls-files -z --cached --others --exclude-standard
```

So `__pycache__`, `node_modules`, build output and everything else git ignores
do not appear. Names starting with `.` are dropped too. `core.fsmonitor` is off
because a repository's own git config could otherwise start a program.

Folders nest at most 16 deep, because the Hub refuses a deeper element. The
sixteenth lists everything below it flat, each file by its path from there.

A submodule or nested repository shows as a folder with nothing under it. A file
deleted but still tracked says "does not exist" when clicked. The list is read
again when the frame is opened from the menu and when a file is chosen.

When git gives no list, the tree says why and links from an open page still
work:

| Cause | Words in the tree |
|---|---|
| `.git` was removed after `lux enable` | `Cannot list files: not a git repository.` |
| The folder cannot be read | `Cannot list files: the folder cannot be read.` |
| git is missing | `Cannot list files: git is not installed.` |
| git refuses a folder another user owns | `Cannot list files: git does not trust this folder's owner.` |
| git needs more than 10 seconds | `Cannot list files: git took too long.` |
| Anything else | `Cannot list files: git failed. Run git status there to see why.` |

### How each file is shown

| File | Shown as |
|---|---|
| `.md`, `.markdown` | Rendered markdown, with contents and search |
| Other UTF-8 text up to 1 MB | A source block that fills the pane, language taken from the suffix |
| `.png .jpg .jpeg .gif .bmp`, up to 2 MB | The image viewer: zoom, pan and Fit |
| Markdown over 2 MB, other text over 1 MB | The path and `3.2 MB: too large to show.` |
| Binary | The path and `Binary file, 2.1 MB.` |

An image page is sent as data in the element, never as a path, so it is read
through the same rules as every other page.

A file is binary when its first 8 KB hold a zero byte or the file is not UTF-8.
The fence is one backtick longer than the longest run in the file.

### When something is refused

The history does not move. The person stays on the page, and one amber line
says why.

| Case | Words on screen |
|---|---|
| Leaves the repository | `Not opened: ../x is outside this repository.` In a folder outside git: `outside this folder.` |
| Symlink that points out | `Not opened: x points outside this repository.` |
| Hidden segment | `Not opened: .env is hidden.` A document in a hidden folder may link to files in that folder. |
| A folder the tree leaves out, with no README | `Not opened: that folder has no README.` |
| The opened folder was replaced by a link | `Not opened: this folder is now a link to another place.` |
| Missing, or a link to a line such as `x.md:12` | `Not opened: docs/x.md does not exist.` |
| Cannot be read | `Not opened: permission denied.` |
| Leads to a name that could not be shown safely | `Not opened: its name is not UTF-8 or holds control characters.` |
| Neither a regular file nor a folder | `Not opened: x is not a file.` |
| `mailto:` and other links that are not files or web pages | `Not opened: Files does not open that kind of link.` |
| git could not read a folder | `Some folders could not be listed.` |
| The Hub refuses the new page | `Not opened: the file could not be shown.` |

### Closing, restarts, outages

| Event | What happens |
|---|---|
| Close the frame (×) | It stays closed. A fresh click on the menu entry reopens the saved file. |
| Files restarts | Files adds the menu entries again and resumes any frames the Hub still holds. It keeps the saved file, folders and history. |
| Short outage between Files and the Hub | Files reconnects to the same frames. The client library can finish pending updates to those frames. |
| Outage longer than the owned-frame grace (5 minutes by default) | The Hub removes the frame. After Files reconnects, click the entry again to reopen it. |
| Hub restarts | Files reconnects and registers the menu entries again. Each missing frame stays closed until a fresh click or a new authorized open. |
| Display restarts | The Hub resends the frame. The layout (DES-145) and divider return. Scroll places are lost. |
| Hub is down | Clicks on the frame do nothing until it returns. |
| Lux disabled in the checkout, or the folder deleted | The entry and its frame go within a few seconds. Re-enabling restores the entry. Click it to reopen the frame. |

Reconnect delay doubles up to 5 seconds and never gives up (`LuxHubClient`).

## What was tried

A throwaway patch (`.tmp/split-pane.diff`) added a side-by-side split, a tree
filter, scrolling to the selected row, a filling picture and a filling source
block. It was then removed. Pictures were taken at window widths of 1200 and
600.

| Try | Result |
|---|---|
| Two tiled frames | **Rejected.** Tiles split in half and cannot be resized. |
| Side-by-side split in one frame, with padding and a thin divider | Good at both widths, in Dark and Light. |
| Markdown in document mode inside a pane | Works. The pane scrolls; the frame has no scrollbar (DES-126 decision 7). |
| Wheel over each side | Each scrolls alone. |
| Leave a scrolled page and return | It returns to the same place. |
| Drag the divider, then open another file | The divider stays. |
| Narrow window | The contents panel turns into a drop-down. The tree keeps its minimum. |
| Deep folders in a narrow window | Sideways scrolling keeps the selected name in view. |
| Filter rows, then Enter | Name first; Enter opened the first row. |
| Escape in the filter box | Needs ImGui's `escape_clears_all`; by default Escape only undoes the edit. |
| Picture in a pane | Fills the pane, and zoom uses all of it. |
| Source file in a pane | Fills the pane. About 20 lines in `MarkdownBody`. |

### Times

| What | Time |
|---|---|
| Filter one keystroke, 3,546 files | 0.8 to 1.1 ms |
| Filter one keystroke, 5,000 files | 1.1 to 1.4 ms |
| `git ls-files`, 5,000 files | 6 to 11 ms |
| Build tree nodes, 5,000 files | 2 to 4 ms |
| Hub accepts the whole frame, 5,000-file tree and README (350 KB, 10 runs) | 54 to 185 ms |
| The same with `DESIGN.md` (1.07 MB, 10 runs) | 38 to 187 ms |
| Hub accepts a patch of the document side only, README (5 runs) | 110 to 186 ms |
| The same with `DESIGN.md` (5 runs) | 121 to 198 ms |
| Menu click received, then frames accepted (small tree) | 11 to 34 ms, 34 to 78 ms |
| Tree click received, then accepted (small tree) | 18 ms, 41 ms |
| Link click received, then accepted | 12 ms, 25 ms |

**Files sends the whole frame each time; it does not patch.** Setting the
document's text, the path and the selection by patch was measured slower than a
full `show`. The Hub also refuses to replace child elements by patch, so a page
of another kind (markdown to picture) needs `show` anyway. A patched element
would also keep one scroll place for every file, which breaks Back.

The machine was busy and drew without a graphics card. Paint time was not
measured. The filter times cover matching, not drawing rows. The end-to-end time
from a click at 5,000 files was not measured. Larger repositories were not tried.

## How it is built

### One daemon, one connection

Files declares `kind="app"`, `name="lux-files"`, `friendly="Files"` and no
repository. So it sits under Services by host (DES-117, DES-133) and its frames
read `Files :: …` (DES-137). Each checkout is one registered menu callback and
one frame, shown with `lifetime="owned"` and `end_action="owner"` (DES-109), so
× reaches Files and is remembered.

It listens with `LuxClient.listener`, as
`punt_lux.pty.menu_listener.TerminalMenu` does. `AppletLeg` cannot do this job:
it discards every event and delivers menu clicks only.

Subscriptions: `node_selected`, `node_toggled`, `link_clicked`, and the two
buttons. Clicks are handled one at a time on a worker thread, so file reads
never block the lease keepalive and a slow read cannot overwrite a later one.

### After a reconnect

On each connection Files registers its menu entries again. The Hub tells the
authenticated Files listener which of its own scenes still exist. Files can
refresh, rename or close those frames. The client library can finish a pending
update to a surviving frame (DES-124 decision 6).

When the Hub restarts or the grace period expires (DES-109), the removed frame
has no live showing to update. Saved history supplies the page for the next
open. A fresh menu click supplies the Room and authorizes a new showing.
A new request to open a path can also create a frame with its own permit.
Reconnecting alone never recreates a removed frame (DES-124 decision 7).

For a path request, Files spends the permit before changing the menu. After
the Hub accepts the page, Files keeps its browser even if the callback request
fails or its reply is lost. The next menu check retries the same entry by ID.
That retry neither resends the page nor reuses the permit. If the frame was
closed in the meantime, registration leaves it closed.

### Which checkouts

`EnabledCheckouts` keeps one list, `~/.punt-labs/lux/checkouts.json`, owned by
the core:

- A main checkout is listed when either marker enables it: the committed one or
  the local one.
- A linked worktree is listed only when Lux was turned on there by hand, that is
  by its local marker. A committed marker alone does not list it.
- `lux enable` in a linked worktree that already has the committed marker writes
  the local one, so the worktree is listed.
- `lux enable` adds that folder. `lux disable` removes that folder and no other.
- The Claude Code SessionStart hook adds the folder it starts in, if it
  qualifies. This covers committed markers and checkouts enabled before the list
  existed.
- Files asks the Hub every 30 seconds, and on joining one, where its clients work,
  and adds each folder that qualifies. OpenCode sessions connected to Lux and
  tool panels report their folder. A Claude Code session does not; the hook covers it. **Pi and Devin
  have no session-start hook**; their checkouts are added by `lux enable`.

Files re-reads the list on change (a 2 second check) and drops any entry whose
marker no longer enables it, or whose folder is gone. A checkout that cannot be
read, such as one on a network drive that dropped, keeps its entry and frame
until Files can tell. A damaged list is set aside and starts empty; `lux enable`
or the next Claude Code session in a checkout lists it again.

The entries are one flat list, with no submenu. A listed worktree is named after
its repository: `lux · repo-files`. Two unrelated folders of one name are
`parent/name`.

Limit: a checkout enabled by a committed marker has no entry until Claude Code opens
it, an OpenCode session there connects to Lux, a tool's panel works in it, or
`lux enable` names it.

### Staying inside the root

One class, `RootedFiles`, does every read. Files and the Display both use it.

For a link, first cut the query and fragment, then decode `%20` and the like
**once**, then check. Nothing is decoded after the check.

1. Refuse an absolute path, a `file:` URL, a zero byte, and any `..` that climbs
   above the root.
2. Resolve symlinks. Refuse a result outside the root. For Files, refuse a
   hidden segment in the request or the result. A symlink that stays inside is
   allowed.
3. Open the result one component at a time from a descriptor of the root, with
   `O_NOFOLLOW`. A component swapped for a symlink after step 2 fails here.
   Open the last with `O_NONBLOCK` as well, so a FIFO cannot freeze the worker.
4. `fstat` the descriptor. Require a regular file under the size cap. Read from
   that descriptor only.

A link to a folder passes steps 1 to 3 the same way. Step 4 then accepts a
directory for a folder link only: no bytes are read from it. Files opens that
folder in the tree from the git listing, and reads its README by the file rule
above.

A refusal is one exception type that carries the words shown on screen.

### Display changes

1. **Side-by-side split.** A `group` with `split_ratio` supports both
   `layout="columns"` and `layout="rows"`. `SplitPaneElement` and its
   renderer honour the layout. Each side gets the frame's normal padding, the left side
   is at least about 220 px, and the divider is a thin line that brightens under
   the pointer. The dragged ratio is saved in `display.toml`, keyed by scene and
   element, under DES-141's rules. The patch did not include saving it.
2. **Tree filter and follow.** `tree` gains `filter: bool`, default off, which
   draws the box and the flat list: name first, folder dimmed, Enter for the
   first row, Escape to empty. A filtered tree keeps the box fixed while its rows
   scroll, both ways. Every tree scrolls to a newly selected row that is out of
   view, except a row the person clicked, which is under their pointer.
3. **A picture fills its pane.** `SceneArrival` (`scene_arrival.py`) gives the
   spare room only to a picture at the top level of a scene; a picture inside a
   pane gets "own", its own size. A picture that ends a side of a side-by-side
   split must take the room left.
4. **A source block fills its pane.** `markdown` gains `fill: bool`, default
   off. With it, a block that is one fenced listing takes the height left, and
   `MarkdownBody` draws it with the bundled code-snippet viewer. The patch
   hardcoded Python; the real change maps the fence's language.
5. **Images and embeds in markdown** (read by the Display under
   `sources.files_root`, DES-126) get two fields:
   - `sources.hidden`, default true. Files sends false, so a document cannot
     embed `.punt-labs/notes.md`. Other callers are unchanged: agents still
     embed pictures from `.tmp/`.
   - `sources.base`, a folder below the root that names resolve from, so a
     picture beside `docs/guide.md` loads.

A page may expand at most 256 embeds and 2,000,000 characters of them. Past
either, its embeds stay as written and `lux error ls` says so. Without a limit a
few small files that embed each other would freeze the window.

These need protocol version 0.14 or later (DES-161). The side-by-side split,
`sources.hidden`, `sources.base`, the tree's `filter` and markdown's `fill` are
all covered, because an older Display refuses options it does not know.

`rich_md` loads a picture by path, so a picture swapped between the check and
the load is not caught. The swapper must already be able to write in the
repository as the same user. Markdown pictures come from the Display's disk, so
they do not load on a Display on another machine.

### Classes and package

| Class | Package | Owns |
|---|---|---|
| `RootedFiles` | `punt_lux.kernel` | Containment, bounded reads, refusal words |
| `EnabledCheckouts` | `punt_lux.kernel` | The checkout list and the marker rule (moved from `service/repo_activation.py`) |
| `FilesDaemon` | `punt_lux_files` | The connection, menu entries, routing a click |
| `RepositoryBrowser` | `punt_lux_files` | One checkout: its frame, open folders, refusals |
| `History` | `punt_lux_files` | Back and Forward |
| `Page` | `punt_lux_files` | One path to elements: markdown, source, picture or notice |
| `FolderTree` | `punt_lux_files` | The git listing as tree nodes |
| `BrowserState` | `punt_lux_files` | Saved file, history, folders and open or closed, in `~/.punt-labs/lux/files.json` |

`packages/punt-lux-files` is one of the five
[workspace distributions](../workspace.md). It is released in step with
its two dependencies, `punt-lux-client` and `punt-service`, and never imports
the Hub or the Display (DES-122).

**Install and start.** The Lux installer installs `punt-lux-files` and runs
`lux-files upgrade`, which registers a user service (systemd or launchd through
`punt_service`, as `luxd-pty` does). The person runs nothing per repository.

| Command | What it does |
|---|---|
| `lux-files install` | Starts Files now and at login. |
| `lux-files uninstall` | Stops it, removes its menu entries and frames, and keeps it off through upgrades until `install`. |
| `lux-files restart` | Takes a newly installed build. It never starts a stopped Files. |
| `lux-files status` | Says whether Files is running, stopped or uninstalled, and how many repositories it knows. |

`install.sh` runs `lux-files upgrade --within 60`, which is `install` unless the
person uninstalled Files. Files failing to start never fails the Lux install. A
`uv` too old for `--with-executables-from` installs Lux alone and says how to
update; a `uv` that came from Homebrew, pip or a Linux distribution is updated
there instead. If uninstall cannot reach the Hub, a running Hub still removes the
frames about 5 minutes later.

## Rejected

| Approach | Why |
|---|---|
| An agent drives the tree and preview | Judged poor. Needs a running session. |
| Two tiled frames | Always half and half; the person cannot resize them. |
| A `columns` group | No divider, and the tree cannot scroll. |
| Filtering in the daemon | A round trip and a whole-frame resend for each key. |
| Listing folders as they open | The filter needs every path, and git returns them all at once. |
| ImFileDialog in the Display | Wrong machine's disk, leaves the root, shows hidden files. |
| One connection per repository | Daemons belong in Services. |
| Extending `AppletLeg` | It is built for a session's one menu entry. |

## Decisions used

- **Built on:** DES-058, DES-059, DES-061, DES-063, DES-067 and DES-089 (menu
  grouping and names), DES-103, DES-109, DES-111, DES-117, DES-133, DES-137,
  DES-107, DES-122, DES-124, DES-141, DES-145, DES-168.
- **Extended:** DES-126, by `sources.hidden` and `sources.base`.
- **Gone beyond:** DES-124 decision 7, as above.

## Migration

Nothing is replaced. The `lux:files-open` skill opens files and folders. The
`lux:scene-files` skill stays for an agent that wants a tree it answers itself.

1. `RootedFiles` and the two `sources` fields.
2. The side-by-side split.
3. The tree filter and follow.
4. The picture and the source block filling their pane.
5. `EnabledCheckouts`, written by `lux enable`, `lux disable` and the hook.
6. The `punt-lux-files` package and its installer step.

Steps 2, 3 and 5 are independent; step 4 follows step 2. Existing enabled checkouts appear after
their next session.

## Also left out

- Files on another machine.
- Opening a path clicked in a terminal (PL-2769).
- Reloading a page when its file changes on disk. Choosing it again re-reads it.
- Keyboard movement in the tree.
- Searching inside all files.

## Tests

| "Done when" | Proof |
|---|---|
| From the menu, open README, click "User Guide", with no agent | On a real Hub with Files running: fire the callback, then `link_clicked`; assert the document element is `docs/user-guide.md`. |
| Back returns to the place left | Back re-shows the same element id. Demo stack: scroll, follow, Back, compare pictures. |
| A path leaving the repository is refused with a reason | `RootedFiles`: `..`, absolute, symlink out, hidden, link to hidden, `%2e%2e`, a FIFO, and a component swapped between resolve and open. Browser: the amber line shows and history does not move. |
| Pictures in the pull request | Tree, README, followed link, refusal; both widths. |

Also:

- The divider survives a new file and a Display restart.
- The filter finds by several words, and says when nothing matches.
- An ignored file is not listed. A folder without git says so.
- A followed link leaves the selected row in view.
- Enter opens the first filter result, and Escape empties the box.
- A picture and a source file fill their pane.
- A linked worktree with only the committed marker has no entry.
- After the grace period or a Hub restart, the menu returns without the removed
  frame. A fresh click opens the saved page.
- × stays closed across a Files restart. A frame the Hub kept still responds
  to clicks.
- If registration fails after a confirmed open, the page still responds to
  clicks. Retrying the entry does not repeat the open or reset history.
- `lux disable` in a worktree leaves the main checkout's entry.
- A large file and a binary file show their words.
- A hidden embed is refused for Files and allowed for an agent.

## Open questions

None.
