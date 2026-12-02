# MOVA remote for Apple Watch

**What it does:** one screen with two buttons, **Напред** and **Назад**.
- Each tap sends `next` or `prev` to `https://ntfy.sh/<topic>`.
- The slides, opened with `?remote=<topic>`, change within about a second (`docs/pitch/REMOTE.md`).
- The watch taps on success. It buzzes twice and shows „Няма връзка“ when the message didn't go out.

**What it isn't:**
- It's not part of the product.
- It's not in the CI, and nothing in the API, worker or site depends on it.

## Build and install (Mac with Xcode, ~10 min the first time)

1. **Install XcodeGen and the watchOS platform:**
   ```bash
   brew install xcodegen
   ```
   In Xcode → Settings → Components, install the watchOS platform only.

2. **Make your own settings file.** It's gitignored, because the topic is private:
   ```bash
   cp Remote.xcconfig.example Remote.xcconfig
   ```
   Set these three:
   - `MOVA_REMOTE_TOPIC`: the same topic as in the slides' address;
   - `MOVA_BUNDLE_ID`: any id of your own;
   - `MOVA_TEAM_ID`: Xcode → Settings → Apple Accounts → your team.

3. **Generate the project and open it:**
   ```bash
   xcodegen && open MovaRemote.xcodeproj
   ```

4. **Install on the watch:**
   1. Turn on Developer Mode on the iPhone and the watch (Settings → Privacy & Security). Keep the watch on its charger, unlocked, and near the Mac.
   2. In Xcode, pick the watch as the run destination and press ▶.
   3. The first time, the watch asks you to trust the developer: Settings → General → VPN & Device Management.

**With a free Apple ID the app works for 7 days.** Install it again before the defence if it's older than that.

## Check without a watch

```bash
xcodebuild -project MovaRemote.xcodeproj -scheme MovaRemote -sdk watchsimulator \
  -derivedDataPath build CODE_SIGNING_ALLOWED=NO build
```
