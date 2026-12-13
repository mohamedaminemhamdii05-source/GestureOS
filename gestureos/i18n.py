"""User-facing texts in English and French."""

from __future__ import annotations

import ctypes
import locale
import sys

_TEXTS: dict[str, tuple[str, str]] = {
    # key: (English, French)
    "camera_opening": ("Opening the camera...", "Ouverture de la caméra..."),
    "camera_lost": (
        "Camera unavailable. Check that it is plugged in, that no other application uses it, and "
        "that Windows allows it (Settings > Privacy > Camera). Retrying...",
        "Caméra indisponible. Vérifiez qu'elle est branchée, qu'aucune autre application ne "
        "l'utilise et que Windows l'autorise (Paramètres > Confidentialité > Caméra). "
        "Nouvel essai..."),
    "welcome": ("Welcome to GestureOS", "Bienvenue dans GestureOS"),
    "setup_pin": (
        "Create the administrator PIN (6 to 32 characters). It protects the registration of faces.",
        "Créez le code PIN administrateur (6 à 32 caractères). Il protège l'enregistrement des "
        "visages."),
    "setup_pin2": ("Type the PIN again", "Saisissez le code PIN une deuxième fois"),
    "pin_short": ("The PIN needs at least 6 characters", "Le PIN doit avoir au moins 6 caractères"),
    "pin_differs": ("The two PINs differ, start again", "Les deux PIN diffèrent, recommencez"),
    "enter_pin": ("Administrator PIN", "Code PIN administrateur"),
    "pin_wrong": ("Wrong PIN", "PIN incorrect"),
    "pin_changed": ("PIN changed", "PIN modifié"),
    "locked_out": ("Too many failures. Wait {s} s", "Trop d'échecs. Attendez {s} s"),
    "enter_name": ("Name of the person to register", "Nom de la personne à enregistrer"),
    "privacy": (
        "Face data is encrypted and stays on this computer.",
        "Les données du visage sont chiffrées et restent sur cet ordinateur."),
    "name_taken": ("This name is already registered", "Ce nom est déjà enregistré"),
    "face_taken": ("This face is already registered as {name}",
                   "Ce visage est déjà enregistré sous le nom {name}"),
    "enrolling": ("Registering {name}", "Enregistrement de {name}"),
    "enrolled": ("{name} is registered", "{name} est enregistré(e)"),
    "look_camera": ("Look at the camera", "Regardez la caméra"),
    "look_straight": ("Look straight at the camera", "Regardez la caméra bien en face"),
    "one_person": ("Only one person may be visible", "Une seule personne doit être visible"),
    "too_far": ("Move closer", "Rapprochez-vous"),
    "too_dark": ("Too dark: add some light", "Trop sombre : ajoutez de la lumière"),
    "too_bright": ("Too bright: avoid direct light", "Trop lumineux : évitez la lumière directe"),
    "blurry": ("Blurry picture: hold still, clean the lens",
               "Image floue : ne bougez pas, nettoyez l'objectif"),
    "open_eyes": ("Open your eyes", "Ouvrez les yeux"),
    "hold_still": ("Perfect, hold still", "Parfait, ne bougez pas"),
    "locked": ("Locked", "Verrouillé"),
    "key_login": ("SPACE: log in", "ESPACE : connexion"),
    "key_admin": ("M: administration", "M : administration"),
    "key_quit": ("Q: quit", "Q : quitter"),
    "identifying": ("Checking your face...", "Vérification du visage..."),
    "blink": ("Blink once", "Clignez des yeux une fois"),
    "turn_left": ("Turn your head to the LEFT", "Tournez la tête à GAUCHE"),
    "turn_right": ("Turn your head to the RIGHT", "Tournez la tête à DROITE"),
    "face_front": ("Face the camera", "Revenez face à la caméra"),
    "confirming": ("Look at the camera again", "Regardez à nouveau la caméra"),
    "welcome_user": ("Hello {name}", "Bonjour {name}"),
    "unknown_face": ("Face not recognised", "Visage non reconnu"),
    "timeout": ("Login timed out", "Temps de connexion écoulé"),
    "lock_idle": ("Locked: no gesture for a while", "Verrouillé : aucun geste depuis un moment"),
    "lock_away": ("Locked: you left", "Verrouillé : vous êtes parti(e)"),
    "lock_other_person": ("Locked: another person is in front of the camera",
                          "Verrouillé : une autre personne est devant la caméra"),
    "lock_session_max": ("Locked: maximum session time", "Verrouillé : durée maximale de session"),
    "lock_screen_locked": ("Locked with the Windows session",
                           "Verrouillé avec la session Windows"),
    "user": ("User", "Utilisateur"),
    "gesture": ("Gesture", "Geste"),
    "volume": ("Volume", "Volume"),
    "brightness": ("Brightness", "Luminosité"),
    "muted": ("muted", "muet"),
    "unavailable": ("unavailable", "indisponible"),
    "gestures_on": ("GESTURES ON", "GESTES ACTIFS"),
    "gestures_off": ("GESTURES PAUSED", "GESTES EN PAUSE"),
    "how_enable": ("Hold the OK sign to start", "Gardez le signe OK pour activer"),
    "demo": ("DEMO - no real action", "DÉMO - aucune action réelle"),
    "hud_keys": ("H: help   M: administration   L: lock   Q: quit",
                 "H : aide   M : administration   L : verrouiller   Q : quitter"),
    "pose_none": ("-", "-"),
    "pose_unknown": ("?", "?"),
    "pose_index_up": ("Index finger", "Index levé"),
    "pose_two_fingers": ("Two fingers", "Deux doigts"),
    "pose_three_fingers": ("Three fingers", "Trois doigts"),
    "pose_open_palm": ("Open hand", "Main ouverte"),
    "pose_fist": ("Fist", "Poing"),
    "pose_call_me": ("Thumb + little finger", "Pouce + auriculaire"),
    "pose_ok_sign": ("OK sign", "Signe OK"),
    "pose_swipe_left": ("Swipe left", "Balayage à gauche"),
    "pose_swipe_right": ("Swipe right", "Balayage à droite"),
    "act_enable": ("Enable gestures", "Activer les gestes"),
    "act_pause": ("Pause gestures", "Mettre les gestes en pause"),
    "act_toggle": ("Enable / pause gestures", "Activer / mettre en pause"),
    "act_volume": ("Volume (move up/down)", "Volume (monter/descendre)"),
    "act_brightness_up": ("Brightness +", "Luminosité +"),
    "act_brightness_down": ("Brightness -", "Luminosité -"),
    "act_play_pause": ("Play / pause", "Lecture / pause"),
    "act_mute": ("Mute the speakers", "Couper le son"),
    "act_next_track": ("Next track", "Piste suivante"),
    "act_previous_track": ("Previous track", "Piste précédente"),
    "act_next_slide": ("Next slide", "Diapositive suivante"),
    "act_previous_slide": ("Previous slide", "Diapositive précédente"),
    "act_lock_screen": ("Lock the PC", "Verrouiller le PC"),
    "lock_countdown": ("Locking the PC in {s} s - lower your hand to cancel",
                       "Verrouillage du PC dans {s} s - baissez la main pour annuler"),
    "sound_off": ("Sound off", "Son coupé"),
    "sound_on": ("Sound on", "Son rétabli"),
    "failed": ("Failed: {what}", "Échec : {what}"),
    "menu": ("Administration", "Administration"),
    "menu_add": ("1  Register a person", "1  Enregistrer une personne"),
    "menu_delete": ("2  Delete a person", "2  Supprimer une personne"),
    "menu_pin": ("3  Change the PIN", "3  Changer le PIN"),
    "menu_language": ("4  Langue : français", "4  Language: English"),
    "menu_wipe": ("5  Delete ALL stored data", "5  Supprimer TOUTES les données"),
    "menu_back": ("ESC  Back", "ÉCHAP  Retour"),
    "delete_title": ("Type the number of the person to delete, then ENTER",
                     "Tapez le numéro de la personne à supprimer, puis ENTRÉE"),
    "deleted": ("{name} deleted", "{name} supprimé(e)"),
    "wipe_title": ("All faces, the PIN and the access log will be permanently deleted.",
                   "Tous les visages, le PIN et le journal d'accès seront définitivement "
                   "supprimés."),
    "wipe_confirm": ("Y: delete everything    ESC: cancel",
                     "O : tout supprimer    ÉCHAP : annuler"),
    "input_keys": ("ENTER: confirm    ESC: cancel", "ENTRÉE : valider    ÉCHAP : annuler"),
    "data_unreadable": (
        "The stored faces cannot be decrypted (other Windows account, or modified files). "
        "Run GestureOS with --delete-data to start again.",
        "Les visages enregistrés ne peuvent pas être déchiffrés (autre compte Windows ou fichiers "
        "modifiés). Lancez GestureOS avec --delete-data pour repartir de zéro."),
}


def system_language() -> str:
    """"fr" on a French system, "en" otherwise."""
    if sys.platform == "win32":
        primary_language = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return "fr" if primary_language == 0x0C else "en"
    return "fr" if (locale.getlocale()[0] or "").lower().startswith("fr") else "en"


class Translator:
    """``tr("key", name=...)`` returns the text in the current language."""

    def __init__(self, language: str = "auto") -> None:
        self.language = system_language() if language == "auto" else language

    def __call__(self, key: str, **values: object) -> str:
        text = _TEXTS[key][1 if self.language == "fr" else 0]
        return text.format(**values) if values else text

    def toggle(self) -> None:
        self.language = "en" if self.language == "fr" else "fr"


def all_keys() -> dict[str, tuple[str, str]]:
    return dict(_TEXTS)
