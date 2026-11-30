# exodus-larp

Live text overrides inside the Exodus desktop wallet. Click the balance, type a
different one, and the app keeps showing it — through re-renders, price ticks and
route changes.

No fake window, no mock-up, no screenshot editor: this attaches to the actual
Exodus renderer over Chrome DevTools Protocol and rewrites the text nodes it
paints. It looks like Exodus because it *is* Exodus.

![picker](shots/3-editor.png)

## Requirements

- Windows
- Python 3.8+ (standard library only — no pip install)
- Exodus installed

## Quick start

```
python larp.py
```

That finds `Exodus.exe`, restarts it with a debug port, attaches, and turns on
the picker. Then, in the wallet:

1. Click any number — the total, a token balance, a fiat value, a label.
2. Type what you want it to say.
3. `Enter`.

The override is saved to `rules.json` and re-applied on every launch.

## Commands

| command | what it does |
| --- | --- |
| `python larp.py` | attach if a debug port is open, otherwise launch + attach |
| `python larp.py launch` | force-restart Exodus with the debug port and attach |
| `python larp.py attach` | attach to an already-debuggable Exodus (no restart) |
| `python larp.py list` | list debuggable pages on the port |
| `python larp.py dump` | print every visible text node containing digits, with screen coords |
| `python larp.py rules` | print saved overrides |
| `python larp.py clear` | wipe `rules.json` and remove live overrides |
| `python larp.py demo` | open a mock wallet in Edge to try the picker without touching Exodus |

Flags: `--port N` (default `9333`), `--exe PATH` (if Exodus lives somewhere odd),
`--no-picker` (apply saved rules and stay in the background, no UI).

## In-app controls

| input | action |
| --- | --- |
| `Enter` | apply |
| `Esc` | cancel |
| `Del` / `Backspace` on an empty field | remove that override |
| `Alt+Shift+L` | toggle pick mode |
| `Alt+Shift+H` | hide/show the corner HUD |
| `Alt+Shift+R` | restore every original value |

The HUD (`LARP n overrides · pick · hide`) is bottom-left and can be hidden
before you take a screenshot.

## How it works

```
larp.py ──CDP/websocket──> Exodus renderer (React)
   │                          │
   │ injects picker.js        ├─ picker: hover box, editor, hotkeys
   │ polls __larpRules        ├─ engine: rewrites text nodes
   │ writes rules.json        └─ MutationObserver + 900ms sweep re-applies
```

- **Attach**: Exodus is Electron, so `Exodus.exe --remote-debugging-port=9333`
  gives a full DevTools endpoint. Nothing is patched on disk; if Exodus is
  already running it gets closed and relaunched with the flag.
- **Targeting**: a rule stores a CSS path, the child text-node index, the
  original text and the replacement. Only that one text node's `nodeValue` is
  written, so the surrounding markup (`0` + `SOL`, currency symbols, layout)
  is untouched.
- **Persistence**: rules are re-applied whenever the DOM mutates (React price
  and balance pushes) plus a slow sweep for nodes that were unmounted and
  re-created. If a node is rebuilt somewhere else, the engine falls back to
  matching on the original text.
- **Storage**: `rules.json` next to the script, so your setup survives restarts.

## Notes

- The override is cosmetic and lives in the renderer. Wallet state, signed
  transactions and chain balances are untouched — a Send still spends what you
  actually have.
- Exodus rewrites some values at unpredictable moments; the observer catches
  almost everything, and the 900ms sweep catches the rest. If a spot goes back
  to the real value, re-pick it.
- An Exodus auto-update replaces the running binary; just run `python larp.py`
  again.
- `python larp.py dump` is the escape hatch if you want to override something
  the picker won't grab (canvas-drawn text is out of reach — DOM only).

## Testing

`python test_larp.py` drives the whole pipeline against headless Edge loading
the mock wallet in `demo/wallet.html`: hover → click → type → Enter, then it
asserts the rule was recorded, the DOM changed, a React-style re-render was
undone, element replacement was survived, rules survived a page reload, and
`clear` restored the originals.

`python shots.py` re-renders the four UI states in `shots/`.
