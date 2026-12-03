# Changing slides from an Apple Watch (or a phone)

**How it works:**
- The slides can listen for four words: `next`, `prev`, `home` and `end`.
- The watch sends a word to a private address on [ntfy.sh](https://ntfy.sh), a free, open-source push service. The slides receive it within about a second (0.7 s measured on 2 Dec 2026).
- No server change is needed. The watch side is either our small watch app (3a) or two Shortcuts (3b).
- The keyboard and clicks keep working the whole time.

## 1. Make a secret topic (once)

```bash
python3 -c "import secrets; print('mova-' + secrets.token_hex(12))"
```

- **Keep the result to yourselves.** Anyone who knows the topic can change your slides, but nothing more: the slides ignore every other word.
- **Don't commit it.** Write it in the Shortcut and in the slides' address below.

## 2. Open the slides with the remote on

The remote needs the slides served over http, not opened as a file. From the repo root:

```bash
python3 -m http.server 5180 --directory docs/pitch
```

Then open this in Chrome, Edge or Brave, with only the topic after `remote=` (not `https://ntfy.sh/` and not `/publish…`):

```text
http://localhost:5180/?remote=mova-xxxxxxxxxxxxxxxxxxxxxxxx
```

**The dot right of the slide counter:**
- **Green:** it's connected.
- **Grey:** it's reconnecting by itself, for example when the Wi-Fi drops. In Brave, if it stays grey, click the lion icon and turn Shields off for this page.
- **No dot:** the address has no topic, or extra text after it.

Without `?remote=…` nothing connects, and the slides work exactly as before. Bookmark the address on the presenting laptop.

## 3a. The MOVA watch app (after the tournament)

`apps/watch-remote/` (PR #130) is a small watch app with two big buttons. It sends the same words. It was never installed on the watch, so for the defence we use the Shortcuts (3b).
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
