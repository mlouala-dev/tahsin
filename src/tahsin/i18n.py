"""English UI text doubles as the lookup key and fallback for translations."""

_FRENCH = {
    # Settings
    "Tahsin settings": "Paramètres de Tahsin",
    "Interface language": "Langue de l’interface",
    "Proofreading language": "Langue de correction",
    "e.g. Spanish or Brazilian Portuguese": "Ex. espagnol ou portugais du Brésil",
    "Enter a proofreading language on one line.": "Indiquez une langue de correction sur une seule ligne.",
    "Protect Arabic script": "Protéger les passages en écriture arabe",
    "Uncheck to send Arabic script to the provider for proofreading.":
        "Décochez cette case pour envoyer ces passages au fournisseur et les faire corriger.",
    "Provider": "Fournisseur",
    "OpenAI-compatible": "Compatible avec OpenAI",
    "Base URL": "URL de base",
    "Model": "Modèle",
    "API key environment variable  {key}": "Variable d’environnement de la clé API  {key}",
    "Include the previous sentence as context": "Inclure la phrase précédente comme contexte",
    "Cancel": "Annuler",
    "Select a supported provider.": "Sélectionnez un fournisseur pris en charge.",
    "Enter a model name in Provider Settings.": "Indiquez un nom de modèle dans les paramètres.",
    "Enter an HTTP or HTTPS base URL in Provider Settings.":
        "Indiquez une URL de base HTTP ou HTTPS dans les paramètres.",
    # Menus and editor
    "File": "Fichier",
    "New": "Nouveau",
    "Open…": "Ouvrir…",
    "Open": "Ouvrir",
    "Save": "Enregistrer",
    "Save As…": "Enregistrer sous…",
    "Edit": "Édition",
    "Undo": "Annuler",
    "Redo": "Rétablir",
    "Copy selection": "Copier la sélection",
    "Paste": "Coller",
    "Copy all text": "Copier tout le texte",
    "Settings…": "Paramètres…",
    "Copy text": "Copier le texte",
    "Paste or open text to check.": "Collez ou ouvrez le texte à vérifier.",
    "Text to review": "Texte à vérifier",
    "Text copied": "Texte copié",
    "Text saved": "Texte enregistré",
    "Untitled": "Sans titre",
    "Unsaved text": "Texte non enregistré",
    "Save changes to this text?": "Enregistrer les modifications apportées à ce texte ?",
    "Open text": "Ouvrir un texte",
    "Save text": "Enregistrer le texte",
    "Text files (*.txt)": "Fichiers texte (*.txt)",
    "All files (*)": "Tous les fichiers (*)",
    "Could not open text": "Impossible d’ouvrir le texte",
    "Choose a UTF-8 encoded text file.": "Choisissez un fichier texte encodé en UTF-8.",
    "Check that the file is readable.": "Vérifiez que le fichier est lisible.",
    "Could not save text": "Impossible d’enregistrer le texte",
    "Choose a writable location.": "Choisissez un emplacement accessible en écriture.",
    "Check the available disk space.": "Vérifiez l’espace disque disponible.",
    "Check that the file can be replaced.": "Vérifiez que le fichier peut être remplacé.",
    # Review panel
    "Check text": "Vérifier le texte",
    "Cancel check": "Annuler",
    "Show unchanged sentences": "Afficher les phrases inchangées",
    "Sentence check progress": "Progression de la vérification",
    "Suggestions appear after you check the text.": "Les suggestions apparaîtront après la vérification du texte.",
    "Settings updated. Check the text to generate suggestions.":
        "Paramètres mis à jour. Vérifiez le texte pour obtenir des suggestions.",
    "Text edited. Check it again to refresh suggestions.":
        "Texte modifié. Relancez la vérification pour actualiser les suggestions.",
    "This suggestion is out of date. Check the text again.":
        "Cette suggestion n’est plus valable. Relancez la vérification.",
    "Enter some text to check.": "Saisissez du texte à vérifier.",
    "To check Arabic script, uncheck “Protect Arabic script” in Settings.":
        "Pour vérifier ce texte, décochez « Protéger les passages en écriture arabe » dans les paramètres.",
    "No letters to check.": "Aucune lettre à vérifier.",
    "Check canceled.": "Vérification annulée.",
    "No changes suggested.": "Aucune modification proposée.",
    "Waiting": "En attente",
    "Checking…": "Vérification…",
    "Checking… {percent}%": "Vérification… {percent} %",
    "Review suggested changes": "À vérifier",
    "No changes suggested": "Aucune modification proposée",
    "No letters to check": "Aucune lettre à vérifier",
    "Protected Arabic script": "Passage en écriture arabe protégé",
    "Canceled": "Vérification annulée",
    "Changes accepted": "Modifications acceptées",
    "Retry": "Réessayer",
    "Accept sentence changes": "Accepter la phrase",
    "Insert “{after}”": "Insérer « {after} »",
    "Delete “{before}”": "Supprimer « {before} »",
    "Replace “{before}” with “{after}”": "Remplacer « {before} » par « {after} »",
    "Accept": "Accepter",
    "Accept change. {description}": "Accepter la modification. {description}",
    "%v / %m sentences processed": "Phrases traitées : %v / %m",
    " · {errors} failed": " · Échecs : {errors}",
    # Provider and review errors
    "Authentication failed. Check the provider's API key and permissions.":
        "Échec de l’authentification. Vérifiez la clé API et les autorisations du fournisseur.",
    "Endpoint or model unavailable. Check the base URL and model name.":
        "Service ou modèle indisponible. Vérifiez l’URL de base et le nom du modèle.",
    "Provider rate limit reached. Wait before retrying.":
        "Limite de requêtes atteinte. Patientez avant de réessayer.",
    "The provider redirected the request. Enter its final base URL.":
        "Le fournisseur a redirigé la requête. Indiquez l’URL de base finale.",
    "The provider is unavailable. Try again later.": "Le fournisseur est indisponible. Réessayez plus tard.",
    "The provider rejected the request. Check the provider settings.":
        "Le fournisseur a refusé la requête. Vérifiez ses paramètres.",
    "The configured API key contains unsupported characters.":
        "La clé API contient des caractères non pris en charge.",
    "The provider response was too large. Try a shorter passage.":
        "La réponse du fournisseur est trop longue. Essayez un passage plus court.",
    "The provider returned an invalid or incomplete correction. Try again.":
        "Le fournisseur a renvoyé une correction invalide ou incomplète. Réessayez.",
    "The provider timed out. Check that the server and model are available.":
        "Délai de réponse dépassé. Vérifiez que le serveur et le modèle sont disponibles.",
    "Could not reach the provider. Check the server and base URL, then retry.":
        "Impossible de joindre le fournisseur. Vérifiez le serveur et l’URL de base, puis réessayez.",
    "The provider returned an empty or incomplete correction. Try again.":
        "Le fournisseur a renvoyé une correction vide ou incomplète. Réessayez.",
    "The provider must return one non-empty corrected sentence.":
        "Le fournisseur doit renvoyer une seule phrase corrigée non vide.",
    "The provider changed or reordered protected Arabic text. Try again.":
        "Le fournisseur a modifié ou déplacé des passages protégés en écriture arabe. Réessayez.",
    "The provider added unexpected Arabic text or markers. Try again.":
        "Le fournisseur a ajouté du texte en écriture arabe ou des marqueurs inattendus. Réessayez.",
    "The sentence changed since it was sent for correction.":
        "La phrase a été modifiée depuis son envoi pour correction.",
}


def translate(language: str, message: str) -> str:
    if language != "fr":
        return message
    # Keep numeric status codes out of translation keys.
    source, separator, status = message.partition(" (HTTP ")
    return _FRENCH.get(source, source) + separator + status
