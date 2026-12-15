# GestureOS 1.0.0 - Delivery report

## 1. What was wrong
Full list with reproduction steps in [AUDIT.md](AUDIT.md): 6 critical, 17 high, 12 medium, 5 low. The most serious:
* The "face recognition" accepted **94.3 % of strangers** and could not be fixed by any threshold.
* A refused stranger could get in by answering "y", typing a name and **cancelling** the registration.
* A modified database file could execute code; a real person's face data was shipped in the archive.
* With today's `pycaw`, volume and mute did nothing while the screen announced success.
* The lock-screen gesture could never trigger.

## 2. What changed
Complete rewrite as the `gestureos` package. Decisions worth knowing:

| Topic | Decision and reason |
|---|---|
| Face model | SFace + YuNet, run by OpenCV. Licences (Apache-2.0 / MIT) allow commercial use, unlike the usual InsightFace packs. No compiler needed |
| MediaPipe | Pinned to 0.10.21: the later version examined (0.10.35) contains a Google usage-log uploader |
| Activation | Hold the **OK sign** to enable or pause the gestures, so that moving your hands triggers nothing |
| Lock gesture | **Thumb + little finger**, 3 s countdown. "Five fingers" cannot be told reliably from the open hand used for play/pause |
| Login | Blink + head turn in random order. Registration only with the administrator PIN |
| Locked state | Press SPACE to log in, so that merely sitting at the PC does not count as failed logins |
| `--video` | Always simulates PC actions: a video file can never control the computer |
| Documentation | `README.md` in French and English; the diagrams in `docs/diagrams` describe the new design (syntax checked with PlantUML 1.2025.4) |
| Removed | Pinch, thumb up, per-user gesture sets, `pyautogui`, `generate_diagrams.py` |

## 3. Results

Measured on this PC: Intel i5-7300HQ (2017, 4 cores), 8 GB RAM, Windows 11, Python 3.11.9.

| Check | Result |
|---|---|
| Tests | 275 passed, also in a fresh clone installed by `install.bat`, and on GitHub Actions (Windows, Python 3.11 and 3.12) |
| Coverage | 94 % (lines and branches) |
| `ruff`, `mypy`, `compileall` | clean |
| Fresh clone, `install.bat`, `--check` | all components OK |
| `GestureOS.exe` (354 MB folder) | built; `--check` and the video demo run; the window opens with the real camera |
| Gesture pipeline | 22 ms per frame, 45 FPS, 1.2 CPU cores (the application is capped at 30 FPS) |
| Whole application on a video, model loading included | 25 FPS |
| Login pipeline | 41 ms per frame, 25 FPS, 2.6 CPU cores |

The second environment in which tests ran is a clean one, but on the same PC.

**Face accuracy** - public LFW dataset, same procedure as the application (6 photos enrolled, mean template):
256 users, 1 489 genuine attempts, 5 493 strangers, 1.4 million stranger comparisons.

| Threshold | Genuine user refused (FRR) | Stranger accepted (FAR) |
|---|---|---|
| Original code | 2.2 % | **94.3 %** |
| 0.40 | 0.60 % | 0.0396 % |
| **0.45 (default)** | **0.81 %** | **0.0054 %** |
| 0.50 | 1.14 % | 0.0008 % |

These rates are per comparison with one registered user, on photographs. The risk for strangers grows with the number of
registered users. The original code was measured on LFW's standard pairs (959 genuine, 944 impostor), so its row is
comparable in magnitude, not to the decimal. Blink and head turn were tested on two people's footage only: no error rate can be given for them.

**Gestures on real photos**: fist, index, two fingers, open hand, OK sign, call-me and a thumb-up that must be ignored: 56 of 56
correct (each photo in 4 rotations and both hands). Three fingers was checked on one further photo, also correct in all 8 variants.

## 4. Not verified here

Verified on the real hardware of this PC: opening the camera, reading and setting volume and brightness (one step, then restored).

**Not** verified, because it needs a person in front of the camera or would have disturbed the running PC:
* a live login and live gestures by a real person (tested on recorded footage and photos);
* swipes and continuous volume with a real moving hand (tested with simulated movement);
* actually locking Windows, pressing the media keys, muting the speakers (tested with mocks);
* external monitors, Windows 10, the application itself on Python 3.12 (only the tests ran there), a PC without Python, other webcams;
* a phone or printed photo held in front of the camera (simulated digitally).

### Manual checklist (about 20 minutes, before handing over)
- [ ] `install.bat` then `run.bat` on the client's PC; `GestureOS.exe` on a PC without Python
- [ ] First run: PIN, name, registration; then log in 10 times and count the failures
- [ ] Same with glasses, in weak light, and with a window behind you
- [ ] Another person tries to log in: refused; after 3 failures a 30 s wait appears and survives a restart
- [ ] A photo on a phone, held still then tilted: refused
- [ ] A video of the user blinking and turning their head: **may succeed** (known limit)
- [ ] Two people in view during login: "Only one person may be visible"
- [ ] Every gesture with the right hand, then the left hand, at 50 cm and 1.5 m
- [ ] Nothing happens before the OK sign, nor when you talk with your hands
- [ ] Volume follows the hand smoothly; change it with the keyboard and see the display follow
- [ ] Fist mutes and unmutes; play/pause and swipes act on Spotify or YouTube
- [ ] Brightness on the laptop screen; on an external monitor it works or is shown as "unavailable"
- [ ] Lock gesture: cancel it once, then let it finish; after unlocking Windows, GestureOS asks for a login
- [ ] Leave the camera for 10 s: GestureOS locks. Let another person sit down: it locks
- [ ] Unplug the webcam while running, plug it back in: the picture returns
- [ ] Administration menu: add, delete, change PIN, change language, delete all data

## 5. Known limitations and security caveats
* **Convenience-grade security.** One ordinary camera cannot guarantee a live person: a video replay, a mask or a deepfake may
  pass. Do not sell it as a replacement for a password or Windows Hello. It protects the gestures, not Windows.
* Anyone using the same Windows account can delete GestureOS's data folder and set it up again with their own face.
* During an open session the hand is not tied to the face: a colleague beside the user can make gestures.
* Names and the access log are stored in clear; only faces and the PIN are protected. The log has no viewer.
* The program is not code-signed: Windows SmartScreen may warn at first start.
* The installation is large (about 830 MB) because MediaPipe depends on libraries GestureOS does not use.
* A face template is personal data under the GDPR: the client needs the consent of registered people.

## 6. The slide deck is outdated (not modified)
* **Slide 16 shows a real person's full name**: check that this person agrees, or replace the picture.
* Slides 4, 5, 7, 13-17, 19 advertise functions that do not exist, before or now: gesture training, pinch zoom, OK = Enter,
  "Call me" opening Teams/Zoom, analytics dashboard, CSV export, start with Windows. "Call me" now locks the PC.
* Slides 5 and 14: the fist mutes the **speakers**, not the microphone; swipes change **tracks** by default (slides are an option);
  locking is not "5-finger spread".
* Slide 4: "10 distinct gestures" is now 9 (7 poses, 2 swipes).
* Slides 4 and 12, anti-spoofing: now real, but with the limits of section 5. "Anti-spoof blocks photo bypass" holds for photos, not videos.
* Slide 18: Python 3.11/3.12 instead of 3.10, and SFace instead of `face_recognition`.
* Slides 8, 9, 17: class and sequence diagrams describe the old design.
* Slide 11 shows a commercial website that is not part of this product.

## 7. Next steps
1. Run the checklist of section 4 with two or three people.
2. Buy a code-signing certificate if the .exe is distributed widely.
3. For stronger security, use an infrared or depth camera, or Windows Hello itself.
4. Decide with the client which functions announced in the deck are really wanted.
