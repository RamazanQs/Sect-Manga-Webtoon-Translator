# Webtoon Ceviri

Une application Windows simple pour traduire des pages de webtoon et les lire de haut en bas.

[English](README.md) | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | [Español](README_ES.md) | Français | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## À propos

Ce projet a été réalisé avec l'aide d'une intelligence artificielle.

Il s'inspire de [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) et utilise du code de ce projet. BallonsTranslator est un projet open source distinct. Cette application n'est pas une version officielle de BallonsTranslator.

L'auteur n'est pas développeur. C'est une application simple pour résoudre un problème rencontré par l'auteur et par d'autres lecteurs : récupérer un chapitre, le traduire et lire le résultat sans que les pages se défassent.

La traduction automatique peut se tromper. Si vous partagez des pages traduites sans relecture humaine, indiquez qu'il s'agit d'une traduction automatique.

## Démonstration

Utilisation de l'application. Les pages sont ouvertes, la page sélectionnée est prévisualisée, et une page peut être modifiée :

![Ouvrir des pages, prévisualiser une traduction et modifier une page](docs/kullanim.gif)

Résultats de traduction. La page de gauche est l'original. Celle de droite est la traduction automatique :

![Pages originales à côté des pages traduites](docs/sonuc.gif)

Lecture du chapitre enregistré de haut en bas. La touche F bascule entre la traduction et l'original :

![Lire le chapitre et basculer avec F](docs/okuma.gif)

Ces images sont des exemples tirés d'un chapitre traduit automatiquement.

## Fonctions

- Ouvre un PDF, des images ou un dossier de pages.
- Affiche les pages pour les réordonner ou en supprimer.
- L'aperçu traduit seulement la page sélectionnée.
- Traduit toutes les pages et enregistre le résultat.
- Crée un lecteur vertical, `oku.html`. La touche `F` alterne entre l'original et la traduction.
- Peut aussi enregistrer les pages traduites en PDF.
- Inclut l'extension Webtoon PDF Downloader pour enregistrer les images du webtoon en PDF.

Le paquet complet contient déjà le moteur. Il n'est pas nécessaire d'installer BallonsTranslator à part.

## Prérequis

- Windows 10 ou Windows 11, 64 bits
- Le paquet complet, avec le dossier `motor` à côté de l'application
- Une carte NVIDIA est facultative. Sans CUDA, la traduction utilise le processeur et elle est plus lente.

Ce paquet Windows ne fonctionne pas sur macOS.

## Lancer l'application

1. Gardez ensemble `Launch Webtoon Translator.bat`, `app`, `fonts` et `motor`.
2. Double-cliquez sur `Launch Webtoon Translator.bat`.
3. Au premier démarrage, attendez le téléchargement du moteur et des modèles. Les démarrages suivants ne les retéléchargent pas. Aucun autre programme de traduction n'est requis.

Le petit paquet télécharge le moteur au premier démarrage, donc le fichier reste petit. GitHub ne peut pas stocker dans le dépôt normal des fichiers de plus de 100 Mo. Le code de ce dépôt comprend l'application, l'extension, les polices et le code modifié du moteur. Téléchargez le paquet Windows exécutable depuis la page [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases).

## Enregistrer le chapitre en PDF

Vous pouvez utiliser un PDF que vous avez déjà.

Si le chapitre est ouvert dans le navigateur, vous pouvez utiliser l'extension fournie ou n'importe quelle extension web vers PDF ou Save as PDF.

### Extension fournie : Webtoon PDF Downloader

1. Ouvrez `chrome://extensions` dans Chrome, ou `edge://extensions` dans Edge.
2. Activez le mode développeur.
3. Cliquez sur Charger l'extension non empaquetée.
4. Sélectionnez le dossier `Webtoon PDF Downloader`.
5. Ouvrez le chapitre du webtoon.
6. Cliquez sur l'extension.
7. Cliquez sur Trouver les images, puis sur Enregistrer les images sélectionnées en PDF.
8. Vous pouvez aussi cliquer sur Enregistrer cette page en PDF. Si des images de webtoon sont trouvées, chaque page du PDF garde la taille de l'image.

Le PDF est enregistré dans Téléchargements, avec le titre de la page.

### Toute autre extension PDF

Vous pouvez aussi utiliser n'importe quelle extension web vers PDF, Save as PDF ou impression PDF. Enregistrez le chapitre en PDF, puis ouvrez ce PDF dans Webtoon Ceviri. L'extension fournie est facultative.

## Traduire

1. Cliquez sur Choisir un PDF, ou choisissez des images ou un dossier.
2. Vérifiez l'ordre. Cliquez sur un numéro de page pour le changer. Utilisez la corbeille pour retirer une page.
3. Sélectionnez une page et cliquez sur Aperçu pour traduire seulement cette page.
4. Si l'aperçu convient, cliquez sur Traduire et enregistrer.
5. Attendez la fin. Le premier lancement peut être plus long.

Réglages :

- Langue de l'application et langue de traduction
- Police, avec un exemple en direct
- La clé API Yandex est facultative. Si elle est vide, l'application utilise Yandex sans clé.
- ChatGPT et Gemini demandent votre propre clé API
- Glossaire facultatif, une entrée par ligne : `source->traduction`

## Lire le résultat

1. Ouvrez le dossier de sortie.
2. Ouvrez `oku.html` pour lire le chapitre de haut en bas.
3. Appuyez sur `F`, ou utilisez le bouton, pour passer de la traduction à l'original.
4. Si un PDF a été demandé, le PDF traduit est dans le même dossier.

Si une page est incorrecte, ouvrez Modifier les pages, corrigez-la et enregistrez à nouveau cette page.

## Licence

BallonsTranslator est sous licence GNU GPL v3. Comme cette application inclut et modifie ce moteur, elle est publiée sous la même licence. Voir [LICENSE](LICENSE).

## Crédits

- [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) de dmMaze, le moteur de traduction de bandes dessinées sur lequel cette application repose.
- Les polices fournies servent au lettrage. Si vous les redistribuez, conservez la licence d'origine de chaque police.
