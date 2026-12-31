# Privacy

Lux runs only on machines you own. There is no hosted service and no account.
Direct connections between your machines use mutual TLS with certificates you
issue. You can also connect through an SSH tunnel.
Lux keeps two kinds of records, both on the machine that made them.

## Usage Telemetry

Lux records these histograms and counters in
`~/.punt-labs/lux/telemetry.db`:

| Measurement | Recorded with it |
|---|---|
| How long a Hub operation took, in milliseconds (`lux.hub.operation_duration`) | The operation's name, one of `render`, `update`, `clear`, `clear_scene`, `render_table`, `frame_ls`, `remove_frame`, `end_frame`, `show_outcome`, `set_menu`, `register_callback`, `show_client_details`, and whether it ended `ok` or `error` |
| How long the window took to first draw new content, in milliseconds (`lux.display.first_paint_duration`) | Nothing else |
| How long a terminal took to attach, in milliseconds (`lux.terminal.attach_duration`) | Nothing else |
| How long a terminal took to reply, in milliseconds (`lux.terminal.reply_duration`) | Nothing else |
| How long terminal input was paused before it resumed, in milliseconds (`lux.terminal.paused_duration`) | Nothing else |
| How many times terminal input was paused (`lux.terminal.input_pause`) | Cause: `restarted`, `link_lost`, or `unseen_keys` |
| How many terminal inputs were dropped (`lux.terminal.input_dropped`) | Reason: `paused`, `screen_not_shown`, or `not_attached` |

Nothing an agent or program sends is recorded: no scene, element, text,
frame name, or session. Records are kept for 90 days. They are never sent over
the network: the only network exporter needs consent written in the
telemetry configuration, and Lux does not give it.

To stop recording, set `LUX_TELEMETRY=off` (or `PUNT_TELEMETRY=off`) in the
environment of the Lux services.

## Diagnostic Log

Lux writes diagnostics to `~/.punt-labs/lux/logs/lux.log`, a file only your
user can read. It rotates at 5 MB and keeps five old files. At the default
level it records what the services did: starts and stops, commands run,
connections and disconnections, errors, and the IDs of frames and scenes they
acted on. Set `LUX_LOG_LEVEL=DEBUG` for more detail.

Lux's logging rule is to leave out credentials and the content of what agents
show. As a second guard, every line is checked before it is written: passwords
in URLs, URL query strings, and bearer tokens are masked, and your home
directory is written as `~`.
