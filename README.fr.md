<p align="center">
  <a href="https://xulang.org/fr/"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Le Langage de Programmation Xu</h1>

<p align="center">
  <b>La concurrence à la Go alliée aux performances Zero-GC de C/Rust</b><br>
  <sub>Un langage système sûr en mémoire à la compilation, conçu pour le haut débit, la faible latence et les applications modernes.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <b>Français</b> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org/fr/"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/fr/benchmarks/"><img src="https://img.shields.io/badge/Benchmarks-153%20Workloads-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/fr/playground/">🌐 <b>Bac à Sable en Ligne (Sans Installation)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/fr/benchmarks/">⚡ <b>Tableau de Benchmarks (153 Charges)</b></a> &nbsp;•&nbsp;
  <a href="#quick-start">🚀 <b>Démarrage Rapide en 30s</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notes de Version</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Télécharger les Installeurs</b></a>
</p>

---

> **Téléchargements officiels du SDK** : [GitHub Releases](https://github.com/xulang-org/xu/releases) — Consultez les [Notes de version (RELEASES.md)](RELEASES.md) pour le journal complet, les changements incompatibles et les guides de migration.

## ⚡ Xu en un Coup d'Œil (Des Faits, Pas des Discours)

Pas de code répétitif complexe. Pas de gymnastique d'annotations explicites de durées de vie. Découvrez la syntaxe claire et moderne de Xu en 15 lignes de code :

```xu
@main
#errors

// Contrôle de flux symbolique : `<<` retourne, `>>` lève une erreur ; sans imbrication Result/unwrap
fn fetch_metric(task string) int {
    if task.len == 0 { >> errors.new("empty task name") }
    << task.len * 42
}

fn worker(task string, ch chan int) {
    val := fetch_metric(task) >>> (err) { << } // Gestion locale sûre obligatoire sans `if err != nil`
    ch <- val                                 // Échange de messages par canaux typés
}

fn main() int {
    ch := chan int{cap: 2}
    xu worker("latency", ch) // Le mot-clé natif `xu` lance une coroutine légère
    xu worker("memory", ch)
    println(<-ch + <-ch)     // Agrégation fan-in sur les canaux
    << 0                     // Libération déterministe, zéro pause GC, compilation AOT native statique
}
```

> **Pourquoi les développeurs l'adoptent** :
> 1. **Contrôle de flux symbolique** : `<<` retourne, `>>` lève une erreur, `<<<` quitte. Adieu les mots-clés verbeux hérités.
> 2. **Gestion d'erreurs ergonomique** : Traitée au point d'appel avec `>>> (err) { ... }` (ou propagée avec `>>>`). Élimine les `if err != nil` envahissants et les plantages catastrophiques de `unwrap()` à l'exécution.
> 3. **Concurrence légère native** : Les coroutines `xu worker()` + canaux `chan` offrent une concurrence aussi fluide qu'en Go.
> 4. **Sûreté statique à la compilation** : Suivie par inférence de propriété et d'emprunt. **Aucun ramasse-miettes (Zero-GC)**, zéro pause et consommation mémoire déterministe ultra-sobre.

Un nom de référence modifiable `r: $&T` peut satisfaire une attente `&T` : écrivez `read(r)` ou `let view: &T = r`. La vue partagée fige le parent contre toute écriture ou déplacement conflictuel jusqu'à sa dernière utilisation, y compris pour les vues stockées et les valeurs de retour. Les arguments partagés et modifiables en conflit dans un même appel sont rejetés. La rétrogradation implicite exige actuellement un nom de référence local et un type pointé direct identique. Déclarez une liaison mutable une seule fois avec `$x := value` (ou `let $x: T = value`), puis utilisez simplement `x`. Les valeurs ordinaires requièrent `&x` pour un emprunt partagé ou `$&x` pour un emprunt modifiable, dont le type de référence est `$&T`. Réutilisez les noms de référence tels quels (`r`) ou écrivez `&*r` pour un réemprunt explicite. L'emprunt automatique à partir de valeurs ordinaires n'est pas implémenté.
Contrats matériels bas niveau et bare-metal : les noyaux d'OS et pilotes matériels manipulent des pointeurs bruts `*raw T`, dont le déréférencement exige des blocs explicites `unsafe { ... }` (par ex. `p := addr as *raw u32; unsafe { *p = val }`), totalement ignorés par l'inférence d'emprunt ; le MMIO emploie les barrières intégrées `volatile_read` / `volatile_write` ; la disposition mémoire des structures accepte l'alignement `@repr("C", align: N)` et la compacité sans bourrage `@repr("C", packed)` ; les sources bare-metal déclarent `$freestanding` pour couper tout lien avec les appels système hôtes et la libc.

Consultez le [Guide d'emprunt et du modèle mémoire](https://xulang.org/fr/docs/lang/memory/) pour les règles en vigueur.

---

## 🎯 Points de Douleur et « Pourquoi Xu ? »

En tant qu'ingénieurs concevant des systèmes et services haute performance, nous sommes sans cesse contraints à des compromis bancals :

### 1. Les dilemmes que nous résolvons

- **Point de douleur 1 : Pics de latence du ramasse-miettes et inflation mémoire**
  - *État actuel* : Go et Java sont productifs, mais les pauses STW du GC et la gigue de latence imprévisible sont rédhibitoires pour les passerelles basse latence, les moteurs de trading et l'embarqué.
  - *Réponse de Xu* : **Runtime Zero-GC**. Compilation AOT pure. La propriété suit la mémoire à la compilation et la libère de façon déterministe en fin de portée. Zéro pause, zéro pic GC.
- **Point de douleur 2 : La lutte contre « l'enfer des annotations explicites de lifetime »**
  - *État actuel* : C/C++ expose aux pointeurs pendants, corruptions mémoire et failles UAF. Rust est sûr, mais les paramètres explicites de durée de vie (`'a`, `'b`) et la gymnastique de types ralentissent fortement le développement.
  - *Réponse de Xu* : **Inférence implicite de propriété et vérification d'emprunt**. Aucune annotation explicite de durée de vie dans le code applicatif. La sémantique naturelle par valeur des slices réunit sûreté et vélocité.
- **Point de douleur 3 : Code répétitif envahissant et couches d'enveloppes d'erreurs**
  - *État actuel* : Les bases de code Go regorgent de `if err != nil`. Rust empile de multiples enveloppes `Result<T, E>` / `Option`.
  - *Réponse de Xu* : **L'opérateur symbolique `>>` combiné à la gestion obligatoire `>>> (err) { ... }`**, offrant une propagation d'erreurs légère, lisible et sûre.
- **Point de douleur 4 : Chaînes d'outils fragmentées et installation laborieuse**
  - *État actuel* : Assembler CMake, Make, gestionnaires de paquets et éditeurs de liens propres à chaque plateforme reste notoirement fragile.
  - *Réponse de Xu* : **Boucle fermée en un seul binaire**. Tout — compilateur, exécuteur de tests, formateur (`xu fmt`), générateur de documentation (`xu doc`) et assistants d'installation GUI auto-rendus — est intégré.

### 2. Comparaison technique sans compromis

| Critère clé | C / C++ | Go | Rust | **Xu** |
| :--- | :--- | :--- | :--- | :--- |
| **Gestion mémoire** | `malloc`/`free` manuel<br>*(Fuites et pointeurs pendants)* | GC à l'exécution<br>*(Pauses STW et inflation mémoire)* | Propriété à la compilation<br>*(Annotations explicites `'a`)* | **Propriété à la compilation<br>(Zero-GC / Libération déterministe)** |
| **Surcoût runtime** | Abstractions à coût nul | Lourd (moteur GC + ordonnanceur) | Abstractions à coût nul | **Coût nul (Sans moteur GC / Code machine natif pur)** |
| **Charge cognitive** | Vulnérable aux UB et courses | Simple, mais paniques `nil` persistantes | Courbe abrupte (combats avec le borrow checker) | **Minimale (Sans annotations lifetime / Flux symbolique clair)** |
| **Modèle de concurrence** | Threads OS / Bibliothèques externes | Coroutines CSP (`go`) + canaux (`chan`) | Threads / Runtimes Async (coloration de fonctions) | **Coroutines légères natives (`xu`) + `chan` typés** |
| **Gestion d'erreurs** | Codes d'erreur / Exceptions *(Implicite)* | `if err != nil` *(Code répétitif)* | `Result<T, E>` + opérateur `?` | **Flux symbolique : `>>` levée + `>>> (err)` obligatoire** |
| **Contrôle de flux** | `return` / `break` / `continue` | `return` / `break` / `continue` | `return` / Expressions finales | **Flux symbolique : `<<` retour / `>>` erreur / `<-` rupture** |
| **Cohésion des outils** | Fragmentée (CMake/Make/Conan) | Intégrée d'office | Intégrée (Cargo) | **Binaire unique (build/test/fmt/doc intégrés)** |
| **Installation multiplateforme** | Dépendances complexes de toolchain/linker | Installeur officiel / PATH manuel | Nécessite rustup et scripts réseau externes | **Assistants GUI autonomes / Installation en un clic** |
| **Bare-metal & noyaux** | Édition de liens manuelle et asm inline, non sûr | Non pris en charge (lié au GC/runtime) | Pris en charge (`no_std`), mais lifetimes lourds | **Support natif (`freestanding` / `#core`)<br>Destruction déterministe Zero-GC + Lifetimes inférés** |

---

<a id="quick-start"></a>
## 🚀 Démarrage Rapide Sans Friction

### Option 1 : Bac à sable navigateur instantané (Sans installation)

Accédez directement au **[Bac à Sable en Ligne xulang.org](https://xulang.org/fr/playground/)**. Le bac à sable WebAssembly côté client prend en charge un sous-ensemble de Xu incluant les types de base, le contrôle de flux, les structures, les diagnostics d'emprunt et l'ordonnancement coopératif de canaux. Consultez le guide des capacités du playground pour connaître son périmètre ; le vrai multithreading, les E/S réseau, la FFI C native et l'interface bureau nécessitent le SDK natif.

### Option 2 : Installation rapide en une ligne (Recommandé)

Xu fournit des installeurs autonomes intégrant le compilateur et les sources de la bibliothèque standard, qui configurent automatiquement les variables d'environnement persistantes :

- **macOS / Linux** (une commande dans le terminal) :
  ```bash
  # Détecte l'architecture, télécharge et configure automatiquement l'environnement
  curl -fsSL https://xulang.org/install.sh | bash
  ```
  *Ou téléchargez les binaires autonomes depuis [Releases](https://github.com/xulang-org/xu/releases) :*
  ```bash
  chmod +x xu-setup-linux-x64 && ./xu-setup-linux-x64 -y
  ```

- **Windows** (Assistant GUI ou PowerShell) :
  - **Assistant GUI** : Téléchargez `xu-setup-windows-x64.exe` depuis [Releases](https://github.com/xulang-org/xu/releases) et double-cliquez pour lancer l'assistant graphique sans dépendance.
  - **Installeur console ARM64** : Téléchargez `xu-setup-windows-arm64.exe` depuis [Releases](https://github.com/xulang-org/xu/releases) et exécutez `.\xu-setup-windows-arm64.exe --yes` dans PowerShell.
  - Les installeurs du SDK s'exécutent par défaut au niveau de l'utilisateur courant depuis un terminal ordinaire. L'installation pour tous les utilisateurs requiert les droits administrateur.
  - **Commande PowerShell en une ligne** :
    ```powershell
    irm https://xulang.org/install.ps1 | iex
    ```

> Ouvrez un nouveau terminal et saisissez `xu --version` pour l'exécuter depuis n'importe où.

### Option 3 : Hello World en 30 secondes

```bash
# 1. Créer le fichier source
cat << 'EOF' > main.xu
@main

fn main() int {
    println("Hello, World! Welcome to Xu.")
    << 0
}
EOF

# 2. Exécuter immédiatement
xu run main.xu

# 3. Compiler AOT vers un binaire natif optimisé
xu build main.xu -o myapp
./myapp
```

### Documentation

- [Guide de démarrage](https://xulang.org/fr/docs/start/)
- [Référence CLI](https://xulang.org/fr/docs/cli/), incluant l'optimisation, les tests et XACP
- [API de la bibliothèque standard et des paquets](https://xulang.org/api/)
- [Modules natifs et spans empruntés](https://xulang.org/fr/docs/native/)

La documentation et les sources de l'API sont maintenues dans [xulang-org/xulang-org](https://github.com/xulang-org/xulang-org).

---

## Applications mobiles (Phone)

Xu 0.12.4 génère des projets d'applications ARM64 pour appareils iOS, le Simulateur iOS et Android.

```sh
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android
```

Chaque sortie contient un script de compilation plateforme ainsi qu'un objet d'application Xu compilé. La couche de design `#ui/phone` propose des zones tactiles, une navigation inférieure, des gabarits adaptatifs, des cartes, des lignes groupées et des feuilles inférieures. Le profil UI rend les trames Draw dans un Canvas WebView système local et prend en charge la saisie de texte via l'IME du système.
Voir [Prérequis et limites Phone](src/ui/host/phone/README.md) et la [galerie de design mobile](https://github.com/xulang-org/examples/blob/main/phone_gallery/README.md).

---

## 🖥️ Développement de Noyaux d'OS et Bare-Metal

Xu prend nativement en charge les **noyaux de systèmes d'exploitation, firmwares embarqués et pilotes bare-metal**. Grâce à une architecture en couches strictement isolée, Xu préserve la **destruction déterministe Zero-GC** et **l'inférence implicite de propriété (sans annotations manuelles de lifetime)** dans le code courant, tout en confinant la manipulation matérielle aux 5 % inférieurs du code :

* **Mode Freestanding sans hôte** :
  * La directive source `$freestanding`, le manifeste projet `xu.xun` (`profile: freestanding`) ou les options CLI `--profile=freestanding` / `--no-std` coupent totalement toute dépendance aux syscalls de l'OS hôte, à l'ordonnanceur runtime et à la libc.
* **Contrats matériels strictement isolés** :
  * **Pointeurs bruts (`*raw T`)** : Le déréférencement exige des blocs explicites `unsafe { ... }` ; l'inférence de propriété et d'emprunt ignore entièrement les pointeurs bruts, préservant une fluidité totale pour le code applicatif standard ;
  * **Barrières Volatile MMIO** : Les primitives intégrées `volatile_read` et `volatile_write` empêchent l'élimination de code mort (DCE) et le hissage d'invariants de boucle (LICM) ;
  * **Contrôle précis de la disposition mémoire** : `@repr("C", align: 4096)` pour les tables de pages alignées sur 4 Ko (PML4 / Page Directory) et `@repr("C", packed)` pour les paquets réseau matériels et descripteurs sans bourrage.
* **Bibliothèque cœur purement statique (`#core`)** :
  * `#core/arch` : Instructions CPU privilégiées (`cli`, `sti`, `hlt`, `pause`, `wfi`), accès aux registres de contrôle (`read_cr2/cr3`, `write_cr3`, `invlpg`, `set_vbar`, `set_trap_vector`), descripteurs de portes d'interruption IDT (`load_idt`), remappage du PIC 8259A (`pic_remap`) et initialisation du minuteur PIT 8254 ;
  * `#core/sync` : Verrous tournants sûrs face aux interruptions `IrqSpinlock` et `Spinlock` associés aux gardes RAII `IrqGuard` et `SpinGuard` pour une **libération déterministe Zero-GC et restauration des interruptions en fin de portée** ;
  * `#core/task` : `TaskContext` multi-architecture de 192 octets aligné sur 16 octets, commutation de contexte atomique (`switch_context`), instantanés complets des registres (`TrapFrame`) et points d'entrée d'appels système (`syscall_entry`) ;
  * `#core/virtio` : Framework de pilotes VirtIO MMIO purement statique, anneaux de descripteurs VirtQueue, `VirtioBlkDriver` (périphérique bloc disque) et `VirtioNetDriver` (carte réseau virtuelle) ;
  * `#core/mem` & `#core/alloc` : Intrinsèques mémoire sans allocation (`memset`/`memcpy`/`memcmp`) et contrats d'allocateur enfichable (`GlobalAlloc`).
* **Génération instantanée de squelette noyau** :
  ```bash
  # Initialiser un nouveau projet noyau bare-metal (génère xu.xun, main.xu, linker.ld et Makefile multi-arch)
  xu init --baremetal my_os
  cd my_os

  # Compiler des images ELF de noyau bare-metal ultra-légères multi-architectures (~1,9 Ko à 2,4 Ko)
  make
  # Ou exécuter directement dans l'émulateur QEMU
  make qemu
  ```

---

## 🗺️ Feuille de Route du Projet

Le SDK publié constitue la référence de cette feuille de route. Voir [Statut et Limitations](https://xulang.org/fr/docs/status/) pour les limites d'exécution par cible.

- [x] **Auto-hébergement pur en Xu et AOT natif** : Amorçage depuis un SDK Xu publié, vérification d'un point fixe et émission directe de code machine natif et WebAssembly
- [x] **Propriété et inférence d'emprunt à la compilation** : Nettoyage déterministe des ressources ; la 0.9.4 complète la vérification pour les expressions imbriquées et les arêtes de retour de boucle
- [x] **Coroutines natives et canaux** : Ordonnancement via le mot-clé `xu` et communication typée `chan` ; validation 100/100 de la porte de concurrence `select` multitâche
- [x] **Suite cryptographique complète** : Conformité intégrale SM2/SM3/SM4/SM9 ; cadre de pile de couplage SM9 réduit de 71,5 % sans aucun avertissement de compilation
- [x] **Flux symbolique et gestion d'erreurs** : Retour `<<`, levée `>>` et gardes locales obligatoires `>>> (err) { ... }`
- [x] **Génération de code multiplateforme** : Windows / macOS / Linux, ARM64 / x64 / LoongArch64 / RISC-V, WASM et cibles bare-metal
- [x] **Support noyau d'OS et bare-metal** : Profil freestanding, sous-système statique pur `#core` (arch/mem/sync/task/alloc/virtio), spinlocks sûrs aux interruptions, commutation de contexte atomique, framework VirtIO et squelette en une commande (`xu init --baremetal`)
- [x] **Installation SDK et auto-mises à jour** : Assistant Windows, PKG macOS, installeur multiplateforme mono-fichier et `xu up/update`
- [x] **Dépendances de modules reproductibles** : `init/get/install`, MVS, verrous/vendor, proxies, compilations hors ligne/gelées et client de sommes de contrôle à clé de confiance
- [x] **LSP et intégration éditeur** : `xu-lsp` et extensions VS Code/Cursor ; diagnostics, complétion, définitions, survol, symboles, références, renommage et formatage
- [x] **Génériques et fondations d'optimisation SSA** : Monomorphisation sans la limite de quatre paramètres de type, promotion scalaire SSA, noyaux de boucle SSA ARM64 et rotation de boucles
- [x] **Diagnostics et vérification du compilateur** : Vérification MIR par passe, dumps MIR, compteurs de correspondances de motifs et contrôles de motifs nommés
- [x] **Paquets d'infrastructure** : Le module séparé packages fournit 29 extensions dont MySQL, Postgres, Redis, ClickHouse, Kafka et SQLite
- [x] **Benchmarks inter-langages traçables** : 153 charges et 14 benchmarks déterministes de stdlib sur six plateformes ARM64/x86-64, conservant versions de compilateurs mesurées, provenance et vérification de sortie
- [x] **Débogueur source interactif intégré** : `xu debug` pilote les points d'arrêt DWARF, piles d'appels et l'inspection typée des variables locales via LLDB/GDB avec mode lot non interactif
- [x] **Extension approfondie de l'optimiseur** : Promotion scalaire SSA approfondie avec preuves d'admission de structures, planification de tuiles inspirée de TVM, LUT-GEMM bas-bits et fusion pipelinée d'opérateurs
- [ ] **Validation runtime complète sur machines cibles** : Les portes d'installation SDK natif couvrent macOS ARM64/x64, Linux ARM64/x64 et Windows x64/ARM64. Extension continue des vérifications bibliothèque, réseau, concurrence et UI bureau sur chaque cible ; les SDK LoongArch64 et RISC-V sont compilés de façon croisée.
- [ ] **Infrastructure publique de paquets** : La vérification de sommes à clé de confiance, MVS et les clients proxy/vendor sont implémentés. Les services publics proxy/checksum et témoins indépendants nécessitent un déploiement et une validation de disponibilité distincts.

---

## 🌟 Rejoindre la Communauté et Soutenir Xu

Xu est un langage de programmation système open source tourné vers l'avenir. Si vous croyez aux **performances extrêmes Zero-GC combinées à une syntaxe moderne et ergonomique**, rejoignez-nous !

- ⭐ **Ajoutez une Star au dépôt** : Si Xu correspond à votre philosophie d'ingénierie, offrez-nous une **Star** sur [GitHub](https://github.com/xulang-org/xu) — c'est le moteur de notre développement !
- 💬 **Retours et discussions** : Des demandes de fonctionnalités ou des suggestions ? Ouvrez une discussion ou un ticket sur [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🤝 **Contribuer et Pull Requests** : Les contributions externes sont les bienvenues ! Forkez le dépôt, créez une branche depuis `dev` et soumettez une [Pull Request](https://github.com/xulang-org/xu/pulls) en suivant [CONTRIBUTING.md](CONTRIBUTING.md).
- 📊 **Analyses de benchmarks** : Explorez les benchmarks approfondis CPU et mémoire sur 153 charges à l'adresse [xulang.org/fr/benchmarks](https://xulang.org/fr/benchmarks/).
- 📚 **Documentation complète** : Lisez guides, spécifications syntaxiques et tutoriels sur [xulang.org](https://xulang.org/fr/).

---

## 📚 Références Académiques et Remerciements

Plusieurs parties de l'optimiseur du compilateur, du générateur de code, des noyaux tile et tenseurs, du runtime, de la bibliothèque standard et du moteur LLM en pur Xu sont des implémentations de référence indépendantes inspirées et adaptées des articles de recherche et conceptions techniques ci-dessous. Nous remercions sincèrement tous les auteurs et chercheurs pour la publication ouverte de leurs travaux et leur contribution à l'ingénierie des systèmes, des compilateurs et de l'apprentissage automatique.

### Optimisation de Compilateurs et Génération de Code

- **Auto-Vectorisation SLP** (`src/xu/mir/opt_slp.xu`) : Samuel Larsen & Saman Amarasinghe, [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320), PLDI 2000 — implémentation de référence de l'auto-vectorisation SLP intra-bloc 128 bits.
- **Placement de Blocs de Base Ext-TSP** (`src/xu/mir/opt_cfg.xu`) : Andy Newell & Sergey Pupyrev, [*Improved Basic Block Reordering*](https://arxiv.org/abs/1809.04676), IEEE Transactions on Computers 2020 ([DOI](https://doi.org/10.1109/TC.2020.2982888)) — implémentation de référence du placement de chaînes chaudes Extended-TSP.
- **Réorganisation PGO des Fonctions Binaires** (`src/xu/driver/driver.xu`, `src/xu/driver/pgo.xu`, `src/xu/mir/opt_cfg.xu`) : Maksim Panchenko, Rafael Auler, Bill Nell & Guilherme Ottoni, [*BOLT: A Practical Binary Optimizer for Data Centers and Beyond*](https://arxiv.org/abs/1807.06735), CGO 2019 ([DOI](https://doi.org/10.1109/CGO.2019.8661201)) — conception de référence pour le regroupement de fonctions guidé par profil et le déport des blocs froids.
- **Estimation Statique de Fréquence de Branchement** (`src/xu/mir/opt_cfg.xu`) : Youfeng Wu & James R. Larus, [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725), MICRO 1994 — implémentation de référence de l'estimation statique des poids d'arêtes du CFG.
- **Prédiction Statique de Branches et Pondération d'Appels** (`src/xu/codegen/regalloc.xu`) : Thomas Ball & James R. Larus, [*Branch Prediction For Free*](https://doi.org/10.1145/155090.155119), PLDI 1993 — heuristiques de référence pour la pondération des sites d'appel dans l'allocation de registres.
- **Jump Threading Corrélé** (`src/xu/mir/opt_jump_thread.xu`) : Rastislav Bodík, Rajiv Gupta & Mary Lou Soffa, [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929), PLDI 1997 — implémentation de référence du jump threading corrélé par dominance et intervalles.
- **Promotion en Registres d'Adresses Invariantes de Boucle** (`src/xu/mir/opt_licm.xu`) : John Lu & Keith D. Cooper, [*Register Promotion in C Programs*](https://doi.org/10.1145/258915.258943), PLDI 1997 — implémentation de référence de la promotion en registres d'adresses invariantes de boucle.
- **Calcul Itératif des Dominateurs** (`src/xu/mir/opt_gvn.xu`, `src/xu/mir/opt_jump_thread.xu`) : Keith D. Cooper, Timothy J. Harvey & Ken Kennedy, [*A Simple, Fast Dominance Algorithm*](https://scholarship.rice.edu/handle/1911/96345), Rice University TR-06-33870 (2001/2006) — implémentation de référence des arbres de dominance immédiate.
- **Numérotation Globale des Valeurs sur Arbre de Dominance (GVN)** (`src/xu/mir/opt_gvn.xu`) : Preston Briggs, Keith D. Cooper & L. Taylor Simpson, [*Value Numbering*](https://doi.org/10.1002/%28SICI%291097-024X%28199706%2927:6%3C701::AID-SPE104%3E3.0.CO;2-0), Software—Practice & Experience 1997 — implémentation de référence du GVN par portée sur arbre de dominance.
- **Allocation de Registres par Balayage Linéaire et Trous de Durée de Vie** (`src/xu/codegen/regalloc.xu`) : Massimiliano Poletto & Vivek Sarkar, [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250), ACM TOPLAS 1999 ; Christian Wimmer & Hanspeter Mössenböck, [*Optimized Interval Splitting in a Linear Scan Register Allocator*](https://doi.org/10.1145/1064979.1064998), VEE 2005 — implémentation de référence de l'allocation par balayage linéaire avec trous d'intervalles.
- **Division Entière par Constantes Invariantes** (`src/xu/mir/opt_divc.xu`) : Torbjörn Granlund & Peter L. Montgomery, [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/773473.178249), PLDI 1994 (avec Henry S. Warren Jr., *Hacker's Delight*, ch. 10) — implémentation de référence de la division/modulo entière signée par constante.

### Compilation Tile, Noyaux Tensoriels et Inférence / Post-Entraînement LLM

- **Compilation Tensorielle et Planification de Tiles** (`src/tile/mod.xu`, `src/tile/dlpack.xu`) : Tianqi Chen et al., [*TVM: An Automated End-to-End Optimizing Compiler for Deep Learning*](https://arxiv.org/abs/1802.04799), OSDI 2018 — inspiration de référence pour la planification de tiles et l'interopérabilité zéro-copie DLPack.
- **Profils de Tiles Sensibles à la Microarchitecture** (`src/tile/profile.xu`) : Junru Shao et al., [*Tensor Program Optimization with Probabilistic Programs*](https://arxiv.org/abs/2205.13603) (MetaSchedule), NeurIPS 2022 ; Perry Gibson & José Cano, [*Transfer-Tuning: Reusing Auto-Schedules for Efficient Tensor Program Code Generation*](https://arxiv.org/abs/2201.05587), PACT 2022 — conception de référence découplant les profils de cache des émetteurs de micro-noyaux.
- **GEMM par Table de Correspondance Basse Précision (LUT-GEMM)** (`src/tile/lut.xu`) : Jianyu Wei et al., [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://arxiv.org/abs/2407.00088), EuroSys 2025 — implémentation de référence de la multiplication matricielle par table de correspondance 4 bits / 2 bits.
- **Fusion d'Opérateurs en Pipeline et Softmax en Ligne** (`src/tile/pipe.xu`, `examples/llm_engine/main.xu`) : Yifan Zhao, Egan Johnson, Prasanth Chatarasi, Vikram Adve & Sasa Misailovic, [*Neptune: Advanced ML Operator Fusion for Locality and Parallelism on GPUs*](https://arxiv.org/abs/2510.08726), arXiv 2025 ; Maxim Milakov & Natalia Gimelshein, [*Online normalizer calculation for softmax*](https://arxiv.org/abs/1805.02867), arXiv 2018 — implémentation de référence de passes de réduction fusionnées et de normalisation Softmax en ligne.
- **Cache KV PagedAttention** (`examples/llm_engine/main.xu`, `src/xu/mir/lower_tensor_attn.xu`, `src/xu/mir/ai/attention.xu`) : Woosuk Kwon et al., [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://arxiv.org/abs/2309.06180), SOSP 2023 — implémentation de référence du cache KV paginé et des noyaux SIMD d'attention paginée.
- **Briques Transformer, SSM et Quantification** (`src/tensor/ops.xu`, `src/tensor/float.xu`, `examples/llm_engine/main.xu`) :
  - Jianlin Su et al., [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864) (RoPE), Neurocomputing 2024.
  - Bowen Peng et al., [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071), ICLR 2024.
  - Biao Zhang & Rico Sennrich, [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467) (RMSNorm), NeurIPS 2019.
  - Noam Shazeer, [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202) (SwiGLU / GeGLU), arXiv 2020.
  - Albert Gu & Tri Dao, [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752), COLM 2024.
  - DeepSeek-AI, [*DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model*](https://arxiv.org/abs/2405.04434) (Multi-head Latent Attention / MLA), arXiv 2024.
  - Yaniv Leviathan, Matan Kalman & Yossi Matias, [*Fast Inference from Transformers via Speculative Decoding*](https://arxiv.org/abs/2211.17192), ICML 2023.
  - Paulius Micikevicius et al., [*FP8 Formats for Deep Learning*](https://arxiv.org/abs/2209.05433) (E4M3 / E5M2), arXiv 2022.
- **Post-Entraînement et Optimisation** (`src/tensor/ops.xu`, `examples/llm_engine/main.xu`) :
  - Edward J. Hu et al., [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685), ICLR 2022.
  - Rafael Rafailov et al., [*Direct Preference Optimization: Your Language Model is Secretly a Reward Model*](https://arxiv.org/abs/2305.18290) (DPO), NeurIPS 2023.
  - Zhihong Shao et al., [*DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models*](https://arxiv.org/abs/2402.03300) (GRPO), arXiv 2024.
  - John Schulman et al., [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347) (écrêtage PPO), arXiv 2017.
  - Ilya Loshchilov & Frank Hutter, [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101) (AdamW), ICLR 2019.

### Bibliothèque Standard, Cryptographie et Algorithmes Fondamentaux

- **Tri** (`src/sort/mod.xu`) : David R. Musser, [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23) (Introsort), Software—Practice & Experience 1997 ; Jon L. Bentley & M. Douglas McIlroy, [*Engineering a Sort Function*](https://doi.org/10.1002/spe.4380231105) (sélection de pivot Tukey ninther), Software—Practice & Experience 1993.
- **Construction de Tableaux de Suffixes** (`src/index/suffixarray/mod.xu`) : Udi Manber & Gene Myers, [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058), SIAM Journal on Computing 1993.
- **Recherche de Chaînes** (`src/strings/mod.xu`) : R. Nigel Horspool, [*Practical Fast Searching in Strings*](https://doi.org/10.1002/spe.4380100608) (Boyer–Moore–Horspool), Software—Practice & Experience 1980.
- **Composition Alpha** (`src/image/draw/mod.xu`) : Thomas Porter & Tom Duff, [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606), ACM SIGGRAPH 1984.
- **Génération de Nombres Pseudo-Aléatoires** (`src/math/rand/mod.xu`) : Sebastiano Vigna, [*An Experimental Exploration of Marsaglia's Xorshift Generators, Scrambled*](https://arxiv.org/abs/1402.6246) (`xorshift64*`), ACM TOMS 2016 ([DOI](https://doi.org/10.1145/2845077)).
- **Galois/Counter Mode (GCM)** (`src/crypto/cipher/gcm.xu`) : David A. McGrew & John Viega, [*The Security and Performance of the Galois/Counter Mode (GCM) of Operation*](https://eprint.iacr.org/2004/193), INDOCRYPT 2004 ([DOI](https://doi.org/10.1007/978-3-540-30556-9_27)).

### Structures de Données Runtime, Concurrence et Résolution de Paquets (Notes Techniques)

- **Table de Hachage SwissTable** (`src/runtime/core/map.xu`) : Matt Kulukundis (Google Abseil), [*SwissTable — Designing a Fast, Efficient, Cache-friendly Hash Table*](https://abseil.io/about/design/swisstables), CppCon 2017 — implémentation de référence du sondage d'octets de contrôle SWAR à 8 emplacements.
- **Tampon Circulaire Borné sans Verrou pour Canaux** (`src/runtime/core/chan.xu`) : Dmitry Vyukov, [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue), 1024cores — implémentation de référence de tampons circulaires sans verrou pour canaux bornés.
- **Sélection Minimale de Versions (MVS)** (`src/xu/driver/dep_graph.xu`) : Russ Cox, [*Minimal Version Selection (MVS)*](https://research.swtch.com/vgo-mvs), 2018 — implémentation de référence de la résolution reproductible de dépendances de modules.

---

## Licence

Le langage de programmation Xu est open source sous [licence MIT](LICENSE).
