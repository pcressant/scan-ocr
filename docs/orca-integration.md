# Orca `main` integration notes

The integration was designed against Orca `main` commit
`de99ae922893a10caadfac1db0bf4b67af3bb16d` from 2026-09-12. At implementation
time, the relevant files in the locally installed Orca 51.0 build were
byte-for-byte identical to that commit.

Current upstream references:

- [user extension API](https://github.com/GNOME/orca/blob/de99ae922893a10caadfac1db0bf4b67af3bb16d/docs/user-extensions.md)
- [`Extension` and extension settings](https://github.com/GNOME/orca/blob/de99ae922893a10caadfac1db0bf4b67af3bb16d/src/orca/extension.py)
- [extension discovery and lifecycle](https://github.com/GNOME/orca/blob/de99ae922893a10caadfac1db0bf4b67af3bb16d/src/orca/extension_loader.py)
- [remote controller](https://github.com/GNOME/orca/blob/de99ae922893a10caadfac1db0bf4b67af3bb16d/docs/remote-controller.md)
- [native Say All implementation](https://github.com/GNOME/orca/blob/de99ae922893a10caadfac1db0bf4b67af3bb16d/src/orca/say_all_presenter.py)
- [focus manager](https://github.com/GNOME/orca/blob/de99ae922893a10caadfac1db0bf4b67af3bb16d/src/orca/focus_manager.py)

## Boundary

ScanOCR owns the session-bus name `io.github.pcressant.ScanOCR` and exports the signal:

```text
path:      /io/github/pcressant/ScanOCR/PageEvents
interface: io.github.pcressant.ScanOCR.PageEvents
signal:    PageReady(s page_id, i offset)
```

The editor shows every page as one continuous text. With several pages, each
page starts with a non-editable heading line such as `Page 2`; a single page has
no heading. `offset` is the character offset where the new page starts: its
heading line, or zero for a first page.

After the asynchronous real scan/OCR pipeline appends the new page, ScanOCR calls
`grab_focus()`. On the following GTK idle it forces the buffer caret to the new
page start, then starts short asynchronous GLib retries to confirm that the
editor still has GTK focus and that caret offset before emitting the signal. These retries are bounded to one second. It does not
inspect or wait for AT-SPI; that remains the extension's responsibility.

The extension subscribes in `on_ready()` or `on_enabled()` and unsubscribes in
`on_disabled()` and `on_shutdown()`. On `PageReady`, it checks Orca's read-only
active window and current object, then verifies with standard AT-SPI that:

- the application and active window are ScanOCR;
- the current object descends from the active window;
- the current object has the text role and `FOCUSED` state;
- its AT-SPI caret offset equals the signal's `offset`.

If propagation is incomplete, the extension retries every 50 ms, at most 20
times, using GLib timeouts. It never blocks Orca's main loop. The generic
controller command cannot carry an explicit start offset. Orca's
`SayAllPresenter._say_all_iter()` otherwise consults the script's cached caret
context before the AT-SPI caret, allowing a previous caret position to win even
though the editor reports the new page start. Once verified, the extension calls
the current native presenter with the verified object and an explicit offset:

```python
say_all_presenter.get_presenter().say_all(
    script=script,
    event=None,
    notify_user=False,
    obj=obj,
    offset=offset,
)
```

This invokes Orca's native command without synthesizing a key or creating a
second speech stream. If verification never succeeds, the extension does not
start Say All.

The extension does not manipulate Orca's focus or AT-SPI caret. GTK remains the
authority for establishing application focus and caret position; the explicit
offset only selects where this invocation of native Say All begins. Say All then
reads from the new page heading to the end of the document, which is the new
page. An extension older than version 0.3 still expects offset zero and does not
read pages after the first; reinstall and re-approve it.

Orca also exposes an `ExtensionSettings` instance as `self.settings`, backed by
its profile-aware GSettings registry. The phase-one integration has no user
setting, so it deliberately stores nothing; future extension preferences must
use that API rather than inventing an application-side settings file.
