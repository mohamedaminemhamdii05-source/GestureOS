# GestureOS - Audit of the code as received

Scope: every source file, the diagrams, the slide deck and the shipped `data/` folder (git baseline commit `836beea`).
Method: full read, `ruff`, `mypy`, execution on Windows 11 / Python 3.11, reproduction tests
(`tests/test_legacy_repro.py`, commit "Phase 2") and measurements on the public LFW face benchmark.

Status legend: **confirmed** = reproduced by running code; **read** = established by reading only.
`#n` is the number in the original brief; `NEW` was not in the brief.

## Critical

| ID | # | Location | Problem and how to reproduce | Status | Planned fix |
|---|---|---|---|---|---|
| C1 | 1 | `face_auth.py:52-57,170-176` | "Face recognition" is a 32-bin grey histogram + aspect ratio. All values are non-negative so cosine similarity is high for *any* two images: random noise "matches" a gradient. Measured on LFW: **94.3 % of impostor pairs accepted** (n=944); at the *best possible* threshold it is only 58.7 % accurate (50 % = coin toss). Script: `scripts/legacy_far.py`, Phase 2 commit. | confirmed | Real embeddings (SFace via OpenCV), threshold calibrated on LFW |
| C2 | 3 | `main.py:39-48` | A refused stranger is offered registration. **Worse than the brief says (NEW):** the return value of `register_face()` is ignored, so answering `y`, typing any name and pressing ESC logs the stranger in with nothing registered. | confirmed | Remove the flow. Enrolment only at first run (after creating an admin PIN) or from a PIN-protected admin menu |
| C3 | 3 | `main.py:189-194` | `R` registers a new user from any running session, without any admin check. | confirmed (code path) | Same as C2 |
| C4 | 5 | `face_auth.py:64`, `database.py:50,58` | `pickle.loads` on DB content: a modified `gestureos.db` executes arbitrary code at start-up. | confirmed | Fixed-size float32 vectors, authenticated encryption, no pickle |
| C5 | 5 | `data/face_data.pkl`, `data/gestureos.db`, `data/access_log.txt` | The archive ships a real person's face template, a DB with 2 users and an access log. | confirmed | Purged **before the first commit** (not in git history); `.gitignore`; data created at run time in the per-user folder |
| C6 | 2 | `face_auth.py:139-220` | No liveness: one matching frame unlocks, so a photo is enough. | confirmed (code path) | Random blink / head-turn challenge with identity continuity |

## High

| ID | # | Location | Problem and how to reproduce | Status | Planned fix |
|---|---|---|---|---|---|
| H1 | 21 | `action_controller.py:11` | With the `pycaw` release installed by pip today, `GetSpeakers().Activate` does not exist: **volume and mute are completely dead** while the UI reports success. | confirmed | `EndpointVolume` with fallback to `Activate`; version pinned |
| H2 | 18 | `action_controller.py:14-32`, `main.py:13` | Emoji `print()` at import time: on a cp1252 console the program **crashes before doing anything** (`UnicodeEncodeError`, even inside the `except` handler). | confirmed | `logging`, no `print` of emoji |
| H3 | 9 | `main.py:106,150`, `gesture_engine.py:56-98` | Lock screen unreachable twice over: `five_fingers` is never returned, and `== 8` and `> 30` exclude each other. | confirmed | Dedicated held gesture with countdown and cancel |
| H4 | 10 | `main.py:106,115-124` | Volume changes once, at the hold frame, then never follows the finger. | confirmed | Continuous relative control, EMA, dead-zone, rate limit |
| H5 | 11 | `gesture_engine.py:38-54` | The same hand pose gives `index_up`, `unknown` or `thumb_up` depending on left/right hand and rotation. | confirmed | Palm-normalised, rotation-invariant geometry + handedness |
| H6 | 12 | `main.py:98-113` | Showing an open hand toggles playback; closing it mutes. No activation, no cooldown. | confirmed | Clutch gesture, debounce, per-action cooldown, release-before-repeat |
| H7 | 13 | `action_controller.py:46-56,57-66,69-77` | Success is displayed when no backend exists. Volume/brightness assumed 50. Mute state internal. Brightness 0 shown while 10 is applied. "Mic -> MUTED" although speakers are muted. | confirmed | Backends report real state and raise on failure |
| H8 | 4 | `main.py:37` | Authentication once, at start. No idle timeout, no re-auth after lock or when the user leaves. | read | Session object with timeouts |
| H9 | 6 | `face_auth.py:139` | No lockout, failed attempts not logged. | read | Persistent exponential backoff (survives restart), audit table |
| H10 | 7 | `face_auth.py:88-116,163` | One unchecked frame enrols `detections[0]`; login accepts any matching face in a group. | read | Multi-sample enrolment + quality gates; multi-face frames refused |
| H11 | 5 | `face_auth.py:124` | Templates stored in clear: raw vector readable in the DB file. | confirmed | AES-GCM, key protected by Windows DPAPI |
| H12 | 15 | `face_auth.py:22`, `database.py:15` | Two incompatible `users` tables in the same file. The shipped DB has the `database.py` one, without `UNIQUE`, so duplicate names are possible. | confirmed | One data layer with schema version and migrations |
| H13 | 20, 22 | whole project | No pinned dependencies. On this very PC (mediapipe 0.10.9 + current protobuf) `GestureEngine()` raises `AttributeError: ... 'label'`; on mediapipe >= 0.10.30 `mp.solutions` no longer exists. | confirmed | MediaPipe *Tasks* API, pinned versions |
| H14 | NEW | dependency | **MediaPipe 0.10.35 contains Google's usage-log uploader** (`PortableClearcutUploader`, imports `WININET.dll`). Simply upgrading would break the promise that nothing leaves the machine. 0.10.21 contains neither. | confirmed (binary inspection) | Pin 0.10.21; `--check` warns about another version |
| H15 | 17 | `main.py:26,41,191` | Blocking console `input()` while the window is frozen or closed. | read | Everything inside the window |
| H16 | 16 | `face_auth.py:71,142`, `main.py:71` | Three separate camera openings; `R` opens the camera while `main` still holds it. Camera loss: `main` quits, `register_face`/`authenticate` spin in `continue` without handling keys (frozen window). | read | One camera thread with reconnection |
| H17 | NEW | `action_controller.py` | Windows brightness/audio calls are slow: on this PC the first WMI brightness query took **17 s** and the first audio import 7 s. Called from the video loop they freeze the app. | confirmed | All system calls in a worker thread |

## Medium

| ID | # | Location | Problem | Planned fix |
|---|---|---|---|---|
| M1 | 8 | `face_auth.py:53,109,164` | `BGR2GRAY` applied to an RGB frame. | Code removed |
| M2 | 18 | `main.py:71-209` | No `try/finally`: camera, MediaPipe and DB leak on error; the handler ends on `input()`. | Context managers |
| M3 | 19 | `main.py:5`, `face_auth.py:9,20`, `database.py:9` | Paths depend on the current directory; folder created at import. | Per-user data folder |
| M4 | 14 | `gesture_engine.py:84-96,106`, `action_controller.py:94-102`, `models.py:8-17` | Dead or unmapped features: `thumb_up`, `ok_sign`, swipes, slides, pinch, `custom_gestures`, `sensitivity`. | Implement or delete |
| M5 | 6 | `data/access_log.txt` | Nothing writes it; `access_logs` is empty. | Single audit table |
| M6 | 22 | project | No README, tests, config, packaging or CI. | Added |
| M7 | NEW | `main.py:80-106` | Hold time counted in frames: real duration depends on the FPS. | Time-based state machine |
| M8 | NEW | `main.py:117` | `if index_y:` treats 0 (top edge) as "no value", so 100 % can be missed. | Removed |
| M9 | NEW | `main.py:184` | The window's X button does not close the app (window is recreated). | Detect closed window |
| M10 | NEW | `gesture_engine.py:95` | `ok_sign` threshold is 45 *pixels*: depends on distance and resolution. | Normalised by palm |
| M11 | NEW | slide deck, slide 16 | The deck shows a real person's full name. | Reported only (deck must not be modified) |
| M12 | 23 | whole loop | No FPS cap, full-resolution inference, overlay copies the complete frame. | Capped rate, measured |

## Low

| ID | # | Location | Problem | Planned fix |
|---|---|---|---|---|
| L1 | 15 | `database.py`, `models.py` | Never imported: dead code. | Removed |
| L2 | NEW | `face_auth.py:198,204` | OpenCV's Hershey fonts cannot draw `✓` or accents (shown as `?`). | Pillow text rendering |
| L3 | NEW | `docs/diagrams/generate_diagrams.py` | Needs `plantuml.jar` (not supplied), unchecked `subprocess`, unrelated to the product. | Removed |
| L4 | 20 | `data/face_landmarker.task` | Shipped and never loaded. | Used for liveness |
| L5 | - | all | `ruff`: unused imports, unsorted imports, f-strings without fields, blind `except`. | Clean |

## Corrections to the brief
* #2 and #3 are right; the registration bypass is worse than described (C2).
* #6 is right: the DB's `access_logs` is empty while the text file has entries from an older version.
* #21: it is not "may fail": it *does* fail with the current release.

## Decisions taken
* **Face model: SFace + YuNet (OpenCV Zoo, Apache-2.0 / MIT).** InsightFace/ArcFace packs are restricted to
  non-commercial research, which is unsuitable for a paying client. SFace runs inside OpenCV: no compiler and no extra runtime.
* **`dlib`/`face_recognition` rejected**: needs a compiler on Windows unless a third-party wheel is used.
* **`pyautogui` removed**: media keys need one Win32 call.

---

# Resolution (after the rebuild)

Every critical and high issue is fixed. The test names below are in `tests/`; most carry the issue number.

| Issue | Where it is fixed | Covered by |
|---|---|---|
| C1 recognition | `auth/face_recognizer.py` | `test_c1_stranger_is_rejected`, `test_c1_two_real_people_do_not_match`, `test_c1_c2_h9_...`, `scripts/measure_face_accuracy.py` |
| C2, C3 registration bypass | `app.py` (`_admin`, `_verify_pin`) | `test_c1_c2_h9_stranger_is_refused_locked_out_and_cannot_register`, `test_c3_admin_screens_refuse_without_pin`, `test_cancelled_registration_gives_no_access` |
| C4 pickle | `storage/crypto.py`, `storage/db.py` | `test_c4_malicious_pickle_is_never_executed` |
| C5 personal data | `.gitignore`, `paths.user_data_dir` | `test_c5_no_personal_data_in_the_repository` |
| C6 liveness | `auth/liveness.py`, `auth/session.py` | `test_c6_photo_is_never_accepted`, `test_c6_still_picture_of_the_user_is_refused`, `test_c6_tilting_a_flat_photo_is_not_a_head_turn`, `test_swapping_faces_restarts_the_challenges` |
| H1 pycaw | `actions/windows.py` | `test_h1_both_pycaw_apis_work`, verified on real hardware |
| H2 console crash | `logging_setup.py`, `__main__._say` | `test_h2_output_on_a_legacy_console` |
| H3 lock screen | `gestures/state_machine.py` | `test_lock_needs_three_seconds_and_can_be_cancelled`, `test_gesture_show_end_to_end` |
| H4 volume | `gestures/state_machine.py` | `test_volume_*` (5 tests) |
| H5 geometry | `gestures/classifier.py` | `test_every_pose_any_side_rotation_and_size`, `test_real_photos` (56 cases) |
| H6 accidental triggers | `gestures/state_machine.py` | `test_nothing_happens_before_activation`, `test_cooldown_between_actions`, ... |
| H7 false success | `actions/dispatcher.py` | `test_h7_unsupported_system_never_reports_success`, `test_failures_are_shown_not_hidden` |
| H8 session | `auth/session.py` | `test_h8_*`, `test_relock_with_windows_and_with_the_key` |
| H9 brute force | `auth/session.py` (`Lockout`) | `test_h9_lockout_doubles_persists_and_resets` |
| H10 enrolment quality | `auth/enrollment.py` | `test_enrollment_*`, `test_h10_two_people_are_refused` |
| H11 encryption | `storage/crypto.py` | `test_h11_templates_are_not_readable_on_disk`, `test_tampering_and_swapping_templates_is_detected` |
| H12 schema | `storage/migrations.py` | `test_migrations_upgrade_step_by_step`, `test_failed_migration_is_rolled_back` |
| H13 MediaPipe API | `gestures/hand_tracker.py`, `requirements.txt` | fresh-clone installation |
| H14 telemetry | `requirements.txt`, `diagnostics.py` | `test_h14_*` |
| H15 console input | `app.py`, `ui/` | `test_first_run_then_login_with_the_real_face`, `test_admin_menu` |
| H16 camera | `camera.py` | `test_h16_camera_reconnects_after_unplugging`, `test_camera_loss_is_explained_and_recovers` |
| H17 slow drivers | `actions/dispatcher.py` | `test_h17_slow_brightness_does_not_block_audio_or_caller` |

Medium and low issues are fixed too, except **M11** (a person's full name in the slide deck), which is only reported because
the deck must not be modified.

## Found while testing the rebuild
| Problem | Fix |
|---|---|
| The face detector lost the face during the requested head turn, so real users could not log in | Detection at 640 px with a 0.6 score; regression test on real footage |
| A strongly tilted photo (over 40 degrees) reached the first head-turn threshold | Threshold raised from 0.35 to 0.55; a blink is always required too |
| OK sign read as an open hand on one photo because of noisy depth values | Fingertip distance measured in the image plane |
| The previous pose could still act for 0.1 s while the hand changed shape | No action while the raw and stable poses differ |
