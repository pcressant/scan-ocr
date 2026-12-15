# Guide d'utilisation de ScanOCR

ScanOCR numérise des pages papier avec un scanner à plat, reconnaît leur texte et
vous permet de lire, corriger, exporter et imprimer le résultat. Il est conçu pour
être entièrement utilisable au clavier et avec le lecteur d'écran Orca, et il
fonctionne aussi sans Orca.

Ce guide décrit le fonctionnement actuel de l'application. Une version anglaise est
disponible dans [user-guide.en.md](user-guide.en.md).

## Sommaire

1. Lancer ScanOCR
2. La fenêtre
3. Se déplacer au clavier
4. Numériser une page ou importer un PDF
5. Lire et corriger le texte
6. Gérer les pages
7. L'image de la page et son menu contextuel
8. Exporter, enregistrer et imprimer
9. Paramètres
10. Fermer ScanOCR
11. Raccourcis clavier
12. En cas de problème

## 1. Lancer ScanOCR

ScanOCR a besoin de ces composants sur l'ordinateur :

- SANE, qui fournit la commande `scanimage` ;
- Tesseract avec les données de la langue anglaise, plus celles de chaque autre
  langue à reconnaître ;
- `unpaper`, qui nettoie les images numérisées avant la reconnaissance.

S'il en manque un, ScanOCR n'ouvre pas sa fenêtre normale. Il affiche un message qui
liste tous les composants manquants en une seule fois, avec un bouton Quitter.
L'impression est facultative : ScanOCR fonctionne sans imprimante.

Depuis le dossier du projet, lancez ScanOCR avec :

```sh
nix run .
```

### Extension Orca facultative

Avec l'extension ScanOCR pour Orca, Orca commence automatiquement la lecture de
chaque page nouvellement numérisée. La façon de l'installer et de l'approuver
dépend de la façon dont ScanOCR a été installé :

- **Avec le paquet Arch Linux ou Nix**, l'extension est déjà sur le système.
  Lancez :

  ```sh
  scanocr-install-orca-extension
  orca --replace
  ```

- **Sinon**, téléchargez `scanocr-orca-extension-X.Y.Z.tar.gz`, où `X.Y.Z` est
  votre version de ScanOCR, depuis la
  [page des versions](https://github.com/pcressant/scan-ocr/releases), puis
  lancez :

  ```sh
  tar xf scanocr-orca-extension-X.Y.Z.tar.gz
  cd scanocr-orca-extension-X.Y.Z
  ./scripts/install-orca-extension.sh
  orca --replace
  ```

- **Depuis une copie du code source**, lancez `./scripts/install-orca-extension.sh`
  puis `orca --replace` depuis son répertoire principal.

Réinstallez et approuvez de nouveau l'extension après chaque mise à jour de ScanOCR
qui la modifie. Sans l'extension, tout le reste fonctionne ; vous lancez simplement
la lecture vous-même.

## 2. La fenêtre

La fenêtre contient, dans l'ordre :

- une barre d'en-tête avec le bouton **Numériser** au début et le bouton **Menu
  principal** à la fin ;
- la liste **Pages**, avec une entrée par page numérisée ;
- la zone **Texte OCR**, un texte modifiable qui contient toutes les pages à la
  suite ;
- l'aperçu de l'image de la page sélectionnée, à droite du texte. Il est destiné aux
  personnes voyantes et n'est jamais une étape du parcours clavier.

Tant qu'aucune page n'a été numérisée, la liste indique « Aucune page numérisée » et
la zone de texte est indisponible.

## 3. Se déplacer au clavier

- **Tab** et **Maj+Tab** passent du bouton Numériser au bouton Menu principal, à la
  liste des pages et au texte.
- **F6** bascule directement entre la liste des pages et le texte. En revenant au
  texte, le curseur retrouve votre position dans la page sélectionnée.
- Dans la liste des pages, **Haut** et **Bas** choisissent une page, et **Entrée**
  va à son texte.
- **F10** ouvre le Menu principal depuis n'importe où dans la fenêtre. Vous pouvez
  aussi atteindre le bouton Menu principal avec Tab et appuyer sur **Entrée** ou
  **Espace**.
- **Ctrl+?** affiche la liste des raccourcis clavier.
- **F1**, ou **Manuel de l'utilisateur** dans le Menu principal, ouvre ce guide
  dans votre navigateur web, en français quand l'interface est en français et en
  anglais sinon.

### Ce qu'est la « page sélectionnée »

Dès que le document contient des pages, une page est toujours sélectionnée. C'est la
page sur laquelle vous avez travaillé en dernier :

- choisir une page dans la liste la sélectionne ;
- déplacer le curseur du texte dans une autre page sélectionne cette page ;
- une nouvelle numérisation sélectionne la nouvelle page.

Déplacer le focus ailleurs ne change pas la sélection. Des actions comme Supprimer
la page sélectionnée, Enregistrer la page en PNG et Imprimer la page utilisent la
page sélectionnée.

## 4. Numériser une page ou importer un PDF

1. Posez la feuille sur la vitre du scanner.
2. Appuyez sur **Alt+S**, ou activez le bouton **Numériser**.
3. ScanOCR annonce « Numérisation… Appuyez sur Échap pour annuler. » Pendant la
   numérisation, le bouton Numériser devient **Annuler la numérisation**.
4. Une fois la reconnaissance terminée, la nouvelle page s'ajoute à la fin du
   document, le curseur est placé à son début et, avec l'extension Orca, Orca lit la
   nouvelle page.

La numérisation et la reconnaissance peuvent prendre jusqu'à une minute environ selon
la résolution.

### Annuler une numérisation

Appuyez sur **Échap**, ou activez **Annuler la numérisation**. Le scanner s'arrête,
aucune page n'est ajoutée et ScanOCR annonce « Numérisation annulée ». Si une boîte
de dialogue ou un menu est ouvert, Échap le ferme d'abord.

### Choix du scanner

ScanOCR utilise le scanner préféré choisi dans les Paramètres quand il est branché.
Sinon, s'il n'y a qu'un seul scanner branché, ScanOCR l'utilise. Si plusieurs
scanners sont branchés et qu'aucun n'est le scanner préféré, ScanOCR demande lequel
utiliser pour cette session ; votre préférence n'est pas modifiée.

### Orientation

Si une feuille est posée de travers ou à l'envers, ScanOCR le détecte normalement et
reconnaît le texte dans le bon sens. Vous pouvez désactiver cette détection dans les
Paramètres avec **Orientation automatique**. L'orientation de chaque page est
annoncée comme description de son entrée dans la liste, par exemple
« Orientation : 180 degrés ».

### Importer un PDF

ScanOCR peut reconnaître le texte d'un PDF composé d'images de pages, par exemple
un document numérisé ailleurs.

1. Appuyez sur **Ctrl+O**, ou choisissez **Importer un PDF…** dans le Menu
   principal.
2. Choisissez le fichier PDF dans la boîte d'ouverture standard.
3. ScanOCR annonce « Import de … Appuyez sur Échap pour annuler. », puis
   « Page 1 sur 5 reconnue », « Page 2 sur 5 reconnue », etc. Le bouton Numériser
   devient **Annuler l'import**.
4. Quand toutes les pages sont reconnues, elles sont ajoutées d'un coup à la fin du
   document, le curseur est placé au début de la première page importée et, avec
   l'extension Orca, Orca lit à partir de là.

Chaque page du PDF est convertie en image en niveaux de gris à 300 points par pouce,
puis passe par la même détection d'orientation, le même prétraitement et la même
reconnaissance qu'une page numérisée. La langue de l'OCR et les autres réglages
d'OCR s'appliquent ; la résolution et le mode du scanner non. Le fichier PDF
lui-même n'est jamais modifié.

### Contrôler l'orientation d'un PDF importé

Avec **Orientation automatique** activée, chaque page du PDF posée de travers ou à
l'envers est détectée et redressée, exactement comme une page numérisée. Pour vous
permettre de contrôler le PDF, la ligne de titre de la première page importée se
termine par un compte rendu d'import, qu'Orca lit en premier, par exemple :

- « Page 3. Import de lettre.pdf : pages du PDF redressées : 2 (180 degrés), 5 (90
  degrés) ». Les numéros sont ceux des pages dans le PDF, suivis de la correction
  appliquée ;
- « Import de lettre.pdf : aucune page à redresser » ;
- « Import de lettre.pdf : orientation automatique désactivée ».

Ce compte rendu fait partie du titre protégé : il n'est pas exporté avec le texte.
Il disparaît à la numérisation ou à l'import suivant. Pour garder une copie corrigée
du PDF, utilisez **Exporter les images en PDF…** ; pour changer vous-même
l'orientation d'une page, utilisez son menu Rotation ou Alt+Gauche et Alt+Droite.

Appuyez sur **Échap** ou activez **Annuler l'import** pour arrêter : aucune page de
ce PDF n'est ajoutée. Si une page ne peut pas être lue, ScanOCR signale l'erreur et
n'ajoute aucune page de ce PDF.

Vous pouvez aussi importer depuis un terminal :

```sh
nix run . -- document.pdf
```

Plusieurs fichiers PDF peuvent être donnés en une fois ; ils sont importés l'un
après l'autre. Si ScanOCR est déjà ouvert, le PDF est importé dans la fenêtre
ouverte. Un PDF choisi pendant une numérisation ou un autre import est importé
ensuite.

L'import PDF nécessite les commandes `pdfinfo` et `pdftoppm` de Poppler. Sans elles,
Importer un PDF est indisponible et tout le reste fonctionne.

## 5. Lire et corriger le texte

### Un document continu

Toutes les pages se suivent dans la même zone de texte.

- Avec une seule page, le texte ne contient que cette page, sans titre.
- Avec plusieurs pages, chaque page commence par une ligne de titre comme
  **Page 1**, **Page 2**. Orca lit ces lignes pendant la lecture continue et quand
  vous vous déplacez ligne par ligne. Les titres suivent aussi l'ordre de la liste.

### Passer d'une page à l'autre dans le texte

- **Ctrl+Page suivante** place le curseur sur le titre de la page suivante.
- **Ctrl+Page précédente** place le curseur sur le titre de la page précédente.
- Un bip signale qu'il n'y a pas de page suivante ou précédente.

### Corriger le texte

Le texte est librement modifiable, et vos corrections sont conservées pour chaque
page. Les titres de page sont protégés : taper dans un titre, appuyer sur Retour
arrière au tout début d'une page ou effacer une sélection qui déborde sur un titre
est refusé avec un bip. Pour effacer du texte sur deux pages, effacez-le séparément
dans chaque page.

Vos corrections sont utilisées lors de l'export du texte.

## 6. Gérer les pages

Ces actions se trouvent dans le Menu principal. La plupart ont aussi un raccourci.

- **Remonter la page** (**Alt+Haut**) et **Descendre la page** (**Alt+Bas**) changent
  la position de la page sélectionnée. Les noms et les titres des pages sont
  renumérotés.
- **Pivoter vers la gauche** (**Alt+Gauche**) et **Pivoter vers la droite**
  (**Alt+Droite**) tournent l'image de la page sélectionnée de 90 degrés. La rotation
  s'applique à l'image, à son aperçu, à son export et à son impression. Elle ne
  relance pas la reconnaissance du texte.
- **Supprimer la page sélectionnée** supprime la page sélectionnée. Dans la liste des
  pages, la touche **Suppr** fait la même chose. La page suivante devient
  sélectionnée, ou la nouvelle dernière page si vous avez supprimé la dernière.
- **Supprimer la dernière page** supprime la page en bas de la liste, quelle que soit
  la page sélectionnée. C'est pratique pour abandonner un dernier scan raté.
- **Effacer le document…** supprime toutes les pages après confirmation.

La suppression d'une page est immédiate et ne peut pas être annulée. Si vous
travailliez dans le texte, le focus reste dans le texte ; si vous étiez dans la
liste, il reste dans la liste.

## 7. L'image de la page et son menu contextuel

L'aperçu à côté du texte montre l'image de la page sélectionnée avec son orientation
actuelle. Le menu de l'image contient :

- **Rotation**, un sous-menu avec 0°, 90°, 180° et 270°. L'orientation actuelle est
  cochée ;
- **Ouvrir**, qui ouvre une copie à l'endroit de l'image dans l'application d'images
  par défaut. Les modifications faites dans cette application ne reviennent pas dans
  ScanOCR ;
- **Imprimer…**, qui imprime la page sélectionnée ;
- **Enregistrer…**, qui enregistre la page sélectionnée en image PNG.

Pour ouvrir ce menu :

- au clavier, placez-vous sur une page de la liste et appuyez sur la touche
  **Menu** ou sur **Maj+F10** ;
- à la souris, faites un clic droit sur l'image.

À la fermeture du menu, le focus revient sur la page dans la liste.

## 8. Exporter, enregistrer et imprimer

Toutes ces actions ouvrent la boîte d'enregistrement ou d'impression standard de
GNOME. Annuler une boîte ne change rien et rend le focus à l'endroit où vous étiez.
Un court message confirme chaque export réussi.

- **Exporter le texte…** (**Ctrl+S**) enregistre le texte corrigé de toutes les pages
  dans un seul fichier texte UTF-8. Les titres de page ne sont pas inclus ; les pages
  sont séparées par un caractère de saut de page.
- **Enregistrer la page en PNG…** (**Ctrl+Maj+S**) enregistre l'image de la page
  sélectionnée, à l'endroit.
- **Exporter les images en PDF…** (**Ctrl+Maj+E**) enregistre les images de toutes les
  pages dans un seul fichier PDF, une image par page du PDF, à leur taille réelle.
  Une carte d'identité garde la taille d'une carte d'identité.
- **Imprimer la page…** (**Ctrl+P**) imprime l'image de la page sélectionnée.
- **Imprimer le document…** (**Ctrl+Maj+P**) imprime les images de toutes les pages.

Les images imprimées gardent leur taille réelle et leur orientation. Une image n'est
réduite que si elle est plus grande que la feuille.

Les images sont toujours produites à partir de la numérisation d'origine, avec la
rotation de la page et le blanchiment du fond que vous avez choisi. L'original,
lui, n'est jamais modifié.

### Blanchiment du fond

Une page numérisée en **Niveaux de gris** ou en **Couleur** conserve le léger gris
du papier. Pour une photocopie, cela gaspille du toner et rend la page terne. Le
**Blanchiment du fond**, dans les Paramètres, sous **Images**, ramène ce gris au
blanc :

- **Désactivé**, le réglage par défaut, garde la numérisation telle qu'elle sort
  du scanner.
- **Léger** blanchit un papier à peine grisé.
- **Fort** blanchit un papier plus sombre. Un texte très pâle peut s'effacer :
  essayez d'abord **Léger**, et ne passez à **Fort** que si le fond reste gris.

Le réglage s'applique à l'aperçu, à une page enregistrée en PNG, à un PDF exporté
et à l'impression. Il ne modifie jamais le fichier numérisé, vous pouvez donc
revenir en arrière à tout moment, et il n'a aucun effet sur le texte reconnu :
l'OCR travaille sur ses propres copies.

### Imprimante par défaut

Si vous choisissez une imprimante par défaut dans les Paramètres, elle est déjà
sélectionnée à l'ouverture de la boîte d'impression. Si cette imprimante n'est plus
disponible, ScanOCR vous le dit d'abord : **Continuer** ouvre la boîte d'impression
pour choisir une autre imprimante, et **Annuler** vous ramène à votre travail. Votre
préférence est conservée.

## 9. Paramètres

Ouvrez **Paramètres** depuis le Menu principal. Les changements sont enregistrés
immédiatement.

### Scanner

- **Scanner** : le scanner préféré, ou « Aucun scanner préféré ». Un scanner qui n'est
  pas branché est affiché comme « Scanner indisponible ». Si les options du scanner
  ne peuvent pas être lues, la raison est indiquée sous le nom du scanner.
- **Résolution** : la résolution de numérisation proposée par le scanner, en points
  par pouce. Une résolution plus élevée est plus précise mais plus lente.
- **Mode** : Couleur, Niveaux de gris ou Noir et blanc, selon ce que propose le
  scanner.

### OCR

- **Langue de l'OCR** : la langue utilisée pour reconnaître le texte. L'anglais est
  toujours disponible ; les autres langues dépendent des données Tesseract
  installées.
- **Prétraitement** : nettoie l'image avant la reconnaissance. Laissez-le activé,
  sauf s'il dégrade un document particulier.
- **Orientation automatique** : détecte les feuilles posées de travers ou à l'envers.

### Images

- **Blanchiment du fond** : Désactivé, Léger ou Fort. Ramène le gris du papier au
  blanc dans l'aperçu, dans un PNG enregistré, dans un PDF exporté et à
  l'impression. Le fichier numérisé n'est jamais modifié et le texte reconnu n'est
  pas affecté.

### Impression

- **Imprimante par défaut** : « Valeur par défaut du système » ou l'une de vos
  imprimantes. La liste se remplit à mesure que les imprimantes sont trouvées. Une
  imprimante enregistrée qui n'est plus trouvée est affichée comme « Imprimante
  indisponible ».

### Interface

- **Langue de l'interface** : Valeur par défaut du système, Anglais ou une autre
  traduction installée. Elle s'applique après le redémarrage de ScanOCR et ne dépend
  pas de la langue de l'OCR.

## 10. Fermer ScanOCR

ScanOCR n'enregistre pas le document automatiquement. Avant de fermer, exportez le
texte ou les images que vous voulez garder.

**Ctrl+Q**, **Quitter** dans le Menu principal ou la fermeture de la fenêtre ferment
ScanOCR immédiatement, sans demander de confirmation.

À la fermeture, les images numérisées et les copies temporaires sont supprimées.

ScanOCR retient la taille de sa fenêtre et le fait qu'elle soit agrandie. Si vous
fermez ScanOCR avec la fenêtre agrandie, elle sera agrandie au lancement suivant ;
sinon elle retrouve la taille qu'elle avait.

## 11. Raccourcis clavier

### Général

- **Alt+S** : numériser une page
- **Ctrl+O** : importer un PDF
- **Échap** : annuler une numérisation ou un import en cours
- **F10** : ouvrir le Menu principal
- **F1** : ouvrir le manuel de l'utilisateur
- **Ctrl+?** : afficher les raccourcis clavier
- **Ctrl+Q** : quitter

### Navigation

- **Tab** et **Maj+Tab** : passer d'une zone principale à l'autre
- **F6** : basculer entre la liste des pages et le texte
- **Entrée** dans la liste des pages : aller au texte de la page
- **Ctrl+Page suivante** : page suivante dans le texte
- **Ctrl+Page précédente** : page précédente dans le texte
- **Menu** ou **Maj+F10** sur une page de la liste : ouvrir le menu de l'image

### Pages

- **Alt+Haut** et **Alt+Bas** : déplacer la page sélectionnée
- **Alt+Gauche** et **Alt+Droite** : pivoter la page sélectionnée
- **Suppr** dans la liste des pages : supprimer la page sélectionnée

### Export et impression

- **Ctrl+S** : exporter le texte
- **Ctrl+Maj+S** : enregistrer la page sélectionnée en PNG
- **Ctrl+Maj+E** : exporter les images en PDF
- **Ctrl+P** : imprimer la page sélectionnée
- **Ctrl+Maj+P** : imprimer le document

## 12. En cas de problème

- **« ScanOCR ne peut pas démarrer »** : installez les composants indiqués, puis
  relancez ScanOCR.
- **« No scanner was found by SANE »** : vérifiez que le scanner est allumé et
  branché, puis relancez la numérisation. La commande `scanimage -L` dans un terminal
  liste les scanners vus par SANE.
- **La numérisation échoue** : le message indique l'étape en échec (acquisition,
  orientation de l'image, prétraitement ou OCR) et sa raison. Réessayez ; si le
  prétraitement échoue à chaque fois, désactivez-le.
- **Le texte est mauvais ou dans la mauvaise langue** : vérifiez la Langue de l'OCR,
  essayez une résolution plus élevée et assurez-vous que la feuille est bien à plat.
- **Orca ne lit pas automatiquement la nouvelle page** : vérifiez que l'extension
  ScanOCR est installée, approuvée et activée, réinstallez-la après une mise à jour et
  redémarrez Orca avec `orca --replace`. ScanOCR continue de fonctionner ; vous pouvez
  lancer la lecture vous-même.
- **Importer un PDF est indisponible ou l'import échoue** : installez Poppler
  (`pdfinfo` et `pdftoppm`). Un PDF protégé par mot de passe ou endommagé ne peut
  pas être importé.
- **L'imprimante par défaut est indisponible** : allumez l'imprimante, ou choisissez
  une autre imprimante dans la boîte d'impression ou dans les Paramètres.
