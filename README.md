
# u25-badger-apps

A small collection of MicroPython apps for the U25 Tufty 2350 hackable conference badge (RP2350-based). This repository contains two badge apps you can run on the device and the development notes required to build and extend them.

## What this repo contains

- `src/apps/countdown/` — a simple countdown timer app for the badge
- `src/apps/trivia/` — a trivia quiz app designed for the badge display and buttons

Each app follows the badgeware conventions (an `__init__.py` implementing `init()`, `update()` and optionally `on_exit()`), and should include an `icon.png` for the launcher.

## How to install to your badge

1. Update the firmware on your badge if required (ensure the badgeware runtime is available).
2. Copy each app directory into the device's `/system/apps/<app_name>/` (or into `badge/apps/<app_name>/` when working from this repository before flashing) so the launcher can find them.
3. If the menu app doesn't immediately show new apps, update or refresh the menu app. One way to extend the default menu behaviour is shown here:

	https://badger.github.io/hack/menu-pagination/

4. Restart the badge or the launcher; the new apps should appear in the menu.

Note: file paths on the device are typically absolute under `/system/` (for example: `/system/apps/countdown/__init__.py`). When testing on a desktop, keep relative paths consistent with how the badge file system will be laid out.

## App summaries

### Countdown
- Location: `src/apps/countdown/`
- Purpose: Display a configurable countdown timer optimized for the badge screen. The target time and messages are defined in the app's `__init__.py` using variables such as:

```python
TARGET_YEAR = 2025
TARGET_MONTH = 10
TARGET_DAY = 30
TARGET_HOUR = 16
TARGET_MINUTE = 10
TARGET_SECOND = 0
CUSTOM_MESSAGE = "Until I'm Home!"
CUSTOM_REACHED_MESSAGE = "You're Home!"
```
- How it works: The badge doesn't include a persistent real-time clock, so the app fetches the current time over the network. It uses a geolocation lookup (for example `ipwho.is`) to infer timezone, and a time API (for example `timeapi.io`) to get the current time before showing the countdown. Network access is required for accurate time.

### Trivia
- Location: `src/apps/trivia/`
- Purpose: Presents a short multiple-choice trivia quiz (10 questions). The app fetches questions from an online trivia API (for example Open Trivia DB / OpenTDB) and lets you select answers using the badge buttons.
- Controls: Use the A, B, and C buttons to choose an answer. The Down button is used for navigation/next question. The app shows the final score at the end and can persist basic progress using the badge `State` API.

## Contributing and ideas for improvement

Contributions are welcome. Possible improvements:

- Make the trivia app selectable by category (add an intro screen to select from several preset categories. the api has many categories to choose from.).
- Improve the UI for both apps (custom fonts, icons, animations). For example, a "Back to the future" themed UI for the countdown timer would be fun to build.
- Add offline fallbacks for time/trivia APIs (cache last-known time or use a simple local question pool).