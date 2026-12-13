# GestureOS

Contrôlez votre PC Windows par gestes de la main devant la webcam, après connexion par reconnaissance faciale.
*Control your Windows PC with hand gestures in front of the webcam, after a face login. [English below](#english).*

---

## Français

### Prérequis
* Windows 10 ou 11 (64 bits), une webcam, environ 1,5 Go d'espace disque.
* Python 3.11 ou 3.12 (64 bits) – inutile avec la version `.exe`.
* Sur un autre système, seul le mode démonstration (`--video`) a un intérêt : les commandes du PC affichent une erreur claire.

### Installation
1. Double-cliquez sur **`install.bat`**. Il installe tout dans un dossier privé `.venv` puis vérifie le matériel.
2. Double-cliquez sur **`run.bat`**.

Version autonome : ouvrez le dossier `GestureOS` fourni et lancez **`GestureOS.exe`**.

### Première utilisation
1. Créez le **code PIN administrateur** (6 à 32 caractères). Notez-le : il n'existe aucun moyen de le retrouver.
2. Saisissez le nom de la personne, puis regardez la caméra : 6 images de bonne qualité sont prises automatiquement.
3. Connectez-vous : regardez la caméra, **clignez des yeux** et **tournez la tête** du côté demandé.
4. Faites le **signe OK** pendant une seconde : les gestes sont actifs.

Quand GestureOS est verrouillé, appuyez sur **Espace** pour vous reconnecter.

### Gestes

| Geste | Action |
|---|---|
| 👌 Signe OK, maintenu 0,8 s | Activer / mettre en pause les gestes |
| ☝️ Index levé, la main monte ou descend | Volume, en continu |
| ✌️ Deux doigts, maintenus | Luminosité + (répété) |
| Trois doigts (index, majeur, annulaire), maintenus | Luminosité − (répété) |
| ✋ Main ouverte, immobile 0,5 s | Lecture / pause |
| ✊ Poing, 0,5 s | Couper / rétablir le son des haut-parleurs |
| 🤙 Pouce + auriculaire, 3 s | Verrouiller le PC (compte à rebours ; baissez la main pour annuler) |
| ✋ Main ouverte, mouvement rapide vers la droite / gauche | Piste suivante / précédente |

Les gestes se mettent en pause après 15 s sans main visible.
Touches : **Espace** connexion, **H** aide, **M** administration, **L** verrouiller GestureOS, **Q** ou **Échap** quitter.

### Administration (touche M, puis PIN)
Enregistrer ou supprimer une personne, changer le PIN, changer de langue, supprimer toutes les données.

### Configuration
Fichier `%APPDATA%\GestureOS\config.toml`, créé au premier lancement et entièrement commenté : caméra, durées,
sensibilité, main autorisée, délais de verrouillage et association geste → action. Exemple pour piloter des diapositives :

```toml
[mapping]
swipe_right = "next_slide"
swipe_left = "previous_slide"
```

### Sécurité et vie privée
* **Niveau de sécurité : confort.** Une webcam ordinaire ne remplace ni un mot de passe ni Windows Hello.
  Une vidéo de la personne peut tromper le système. GestureOS protège l'usage des gestes, pas votre session Windows.
* Les visages sont stockés sous forme de vecteurs chiffrés (AES-256-GCM, clé protégée par votre compte Windows). Aucune photo n'est enregistrée.
* Rien n'est envoyé sur Internet.
* Après 3 échecs, l'attente est de 30 s, puis double à chaque nouvel échec. La connexion est redemandée après 5 min sans geste,
  10 s d'absence, l'arrivée d'une autre personne ou le verrouillage de Windows.
* Toute personne ayant accès à votre session Windows peut supprimer les données de GestureOS et recommencer la configuration.
* Tout supprimer : menu d'administration, choix 5, ou `run.bat --delete-data`.
* La biométrie est une donnée sensible (RGPD) : obtenez l'accord des personnes que vous enregistrez.

### Dépannage
Commencez par `run.bat --check` (ou `GestureOS-cli.exe --check`).

| Problème | Solution |
|---|---|
| « Caméra indisponible » | Fermez Teams, Zoom, etc. Paramètres Windows > Confidentialité > Caméra : autorisez les applications de bureau. Autre caméra : `run.bat --camera 1` |
| Luminosité « indisponible » | L'écran externe ne gère pas DDC/CI, ou l'option est désactivée dans son menu. Le reste fonctionne |
| Visage non reconnu | Éclairez le visage de face, retirez les lunettes de soleil, enregistrez-vous dans les conditions habituelles |
| Clignement non détecté | Rapprochez-vous, évitez les reflets sur les lunettes, fermez complètement les yeux |
| Gestes instables | Main entière visible, à 40–150 cm, sans contre-jour |
| PIN oublié | `run.bat --delete-data`, puis nouvelle configuration |
| Autre | Journal : `%APPDATA%\GestureOS\logs\gestureos.log` |

---

## English

### Requirements
* Windows 10 or 11 (64-bit), a webcam, about 1.5 GB of disk space.
* Python 3.11 or 3.12 (64-bit) – not needed for the `.exe` version.
* On other systems only the demo mode (`--video`) is useful: PC commands report a clear error.

### Install
1. Double-click **`install.bat`**. It installs everything in a private `.venv` folder, then checks the hardware.
2. Double-click **`run.bat`**.

Standalone version: open the supplied `GestureOS` folder and start **`GestureOS.exe`**.

### First run
1. Create the **administrator PIN** (6 to 32 characters). Write it down: it cannot be recovered.
2. Type the person's name and look at the camera: 6 good pictures are taken automatically.
3. Log in: look at the camera, **blink** and **turn your head** to the requested side.
4. Hold the **OK sign** for one second: gestures are now active.

When GestureOS is locked, press **Space** to log in again.

### Gestures

| Gesture | Action |
|---|---|
| 👌 OK sign, held 0.8 s | Enable / pause gestures |
| ☝️ Index finger, hand moving up or down | Volume, continuously |
| ✌️ Two fingers, held | Brightness + (repeats) |
| Three fingers (index, middle, ring), held | Brightness − (repeats) |
| ✋ Open hand, still for 0.5 s | Play / pause |
| ✊ Fist, 0.5 s | Mute / unmute the speakers |
| 🤙 Thumb + little finger, 3 s | Lock the PC (countdown; lower your hand to cancel) |
| ✋ Open hand, quick move right / left | Next / previous track |

Gestures pause after 15 s without a visible hand.
Keys: **Space** log in, **H** help, **M** administration, **L** lock GestureOS, **Q** or **Esc** quit.

### Administration (M key, then PIN)
Register or delete a person, change the PIN, change the language, delete all data.

### Configuration
`%APPDATA%\GestureOS\config.toml`, created on first run and fully commented: camera, timings, sensitivity, allowed
hand, lock delays and the gesture → action mapping. The French section shows how to control slides.

### Security and privacy
* **Convenience-grade security.** An ordinary webcam does not replace a password or Windows Hello. A video of the
  person can fool the system. GestureOS protects the use of gestures, not your Windows session.
* Faces are stored as encrypted vectors (AES-256-GCM, key protected by your Windows account). No picture is saved.
* Nothing is sent over the Internet.
* After 3 failures there is a 30 s wait, doubled at each further failure. Login is required again after 5 min without a
  gesture, 10 s of absence, somebody else's arrival, or when Windows is locked.
* Anyone with access to your Windows session can delete GestureOS's data and set it up again.
* Delete everything: administration menu, choice 5, or `run.bat --delete-data`.
* Biometric data is sensitive (GDPR): get the consent of the people you register.

### Troubleshooting
Start with `run.bat --check` (or `GestureOS-cli.exe --check`).

| Problem | Solution |
|---|---|
| "Camera unavailable" | Close Teams, Zoom, etc. Windows Settings > Privacy > Camera: allow desktop apps. Other camera: `run.bat --camera 1` |
| Brightness "unavailable" | The external monitor has no DDC/CI, or it is disabled in its menu. Everything else works |
| Face not recognised | Light your face from the front, no sunglasses, register in your usual conditions |
| Blink not detected | Move closer, avoid reflections on glasses, close your eyes completely |
| Unstable gestures | Whole hand visible, 40–150 cm away, no backlight |
| PIN forgotten | `run.bat --delete-data`, then set up again |
| Other | Log file: `%APPDATA%\GestureOS\logs\gestureos.log` |

---

## Developers

```bat
install.bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest --cov
.venv\Scripts\ruff check . && .venv\Scripts\mypy
build_exe.bat
```

* `python -m gestureos --video clip.mp4` runs the gestures on a video. PC actions are always simulated in this mode, so
  a video can never unlock or control the computer. Add `--headless` for a text summary.
* `build_exe.bat` creates `dist\GestureOS`. Distribute the **whole folder**. It is not code-signed, so Windows SmartScreen
  may ask for confirmation on first start.
* Architecture: [docs/diagrams](docs/diagrams). Findings and results: [AUDIT.md](AUDIT.md), [REPORT.md](REPORT.md).
* **Do not upgrade MediaPipe** without checking it: later releases embed a usage-log uploader (AUDIT.md, H14).

### Third-party models
| File | Origin | Licence |
|---|---|---|
| `hand_landmarker.task`, `face_landmarker.task` | Google MediaPipe | Apache-2.0 |
| `face_detection_yunet_2023mar.onnx` | OpenCV Zoo (YuNet) | MIT |
| `face_recognition_sface_2021dec.onnx` | OpenCV Zoo (SFace) | Apache-2.0 |
