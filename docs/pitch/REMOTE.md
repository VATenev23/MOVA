# Changing slides from an Apple Watch (or a phone)

**How it works:**
- The slides can listen for four words: `next`, `prev`, `home` and `end`.
- A watch Shortcut sends a word to a private address on [ntfy.sh](https://ntfy.sh), a free, open-source push service. The slides receive it within about a second (0.7 s measured on 2 Dec 2026).
- No server change is needed. The watch side is either our small watch app (3a) or two Shortcuts (3b).
- The keyboard and clicks keep working the whole time.

## 1. Make a secret topic (once)

```bash
python3 -c "import secrets; print('mova-' + secrets.token_hex(12))"
```

- **Keep the result to yourselves.** Anyone who knows the topic can change your slides, but nothing more: the slides ignore every other word.
- **Don't commit it.** Write it in the Shortcut and in the slides' address below.

## 2. Open the slides with the remote on

Open `docs/pitch/index.html` in Chrome or Edge, then add `?remote=<topic>` before the `#` in the address bar:

```text
file:///…/docs/pitch/index.html?remote=mova-xxxxxxxxxxxxxxxxxxxxxxxx#1.1
```

**The dot right of the slide counter:**
- **Green:** it's connected.
- **Grey:** it's reconnecting by itself, for example when the Wi-Fi drops.

Without `?remote=…` nothing connects, and the slides work exactly as before. Bookmark the address on the presenting laptop.

## 3a. The MOVA watch app (recommended)

`apps/watch-remote/` is a small watch app with two big buttons. It sends the same words.
- **Build and install:** see its README.
- **Feedback:** the watch taps when the message went out, and buzzes and shows „Няма връзка“ when it didn't.

## 3b. Or: two Shortcuts on the iPhone, shown on the watch

In the **Shortcuts** app on the iPhone that's paired with the watch:

1. Tap **+**. Add the action **Get Contents of URL**, with the URL
   `https://ntfy.sh/<topic>/publish?message=next`
2. Rename the shortcut **Напред**. In its ⓘ details, turn on **Show on Apple Watch**.
3. Duplicate it, change `next` to `prev`, and rename it **Назад**.
4. **Optional:** on the watch, add the Shortcuts complication to the watch face, so both buttons are one tap away.

On the watch, open **Shortcuts** and tap **Напред** or **Назад**.

## Before the defence

- **The laptop must be online.** Use the venue's Wi-Fi or a phone hotspot. If it's offline, the dot stays grey; change slides with the keyboard or a click.
- **Test it once in the room.** Do it before the jury comes in, with the dot green.
- **Old presses are dropped after 15 s,** so a reconnect never makes the slides jump.
