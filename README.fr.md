<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Le Langage de Programmation Xu</h1>

<p align="center">
  <b>Performance Système sans GC, Propriété Inférée et Concurrence Native — Des Noyaux Bare-Metal à l’IA et aux Applications Natives</b><br>
  <sub>Un langage système AOT auto-hébergé avec ses propres backends multi-architectures — sans dépendance LLVM, sans ramasse-miettes, sans gymnastique d’annotations de durées de vie.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <b>Français</b> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Playground en Ligne (Sans Installation)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Tableau de Benchmarks 6 Plateformes</b></a> &nbsp;•&nbsp;
  <a href="#-démarrage-rapide">🚀 <b>Démarrage en 30s</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notes de Version</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Télécharger les Installeurs</b></a>
</p>

---

> **Téléchargements Officiels du SDK** : [GitHub Releases](https://github.com/xulang-org/xu/releases) — Consultez les [Notes de Version](RELEASES.md) pour le journal des modifications, la couverture des plateformes et les notes de migration.

## ⚡ Xu en un Coup d’Œil

### 1. Concurrence Structurée, Vues Zéro-Copie & Erreurs Symboliques

Sûreté d’emprunt à la compilation et parallélisme multicœur M:N — sans GC, sans pollution `if err != nil`, ni paramètres explicites de durée de vie :

```xu
@main
#errors

// Flux symbolique : `<<` retourne, `>>` lève une erreur ; pas de `if err != nil` ni de panique `unwrap()`
fn score_shard(tag string, view $&[$]int) int {
    if tag.len == 0 { >> errors.new("empty shard tag") }
    $sum := 0
    for i in 0:view.len {
        view[i] = view[i] * 2
        sum += view[i]
    }
    << sum
}

fn run_shard(tag string, view $&[$]int, out chan int) {
    total := score_shard(tag, view) >>> (err) {
        println("shard error: " + err.msg())
        out <- 0
        <<
    }
    out <- total
}

fn main() int {
    $batch := [10, 20, 30, 40]
    out := chan int{cap: 2}
    // Concurrence structurée + vues mutables disjointes sans copie (zéro GC)
    xu.scope {
        $sp := batch.split_mut(2)
        xu run_shard("west", $&sp.left, out)
        xu run_shard("east", $&sp.right, out)
    }
    total := <-out + <-out
    println("total=${total}") // total=200
    << 0
}
```

### 2. Obligations Linéaires de Ressources & Emprunts Disjoints de Champs

Imposez à la compilation que les baux, verrous et descripteurs FFI soient libérés sur chaque chemin de contrôle (`@obligation` / diagnostic `XU024`), tout en empruntant simultanément des sous-champs disjoints d’une structure :

```xu
@main

// Obligation linéaire à la compilation : omettre `.release()` échoue à la compilation (XU024)
@obligation
struct BusLock {
    channel int
}

fn (l BusLock) release() {
    ch := l.channel
    println("bus channel #${ch} released")
}

struct Counters {
    rx int
    tx int
}

fn main() int {
    // Emprunts mutables disjoints de champs sensibles au chemin (sans annotations de durée de vie)
    $c := Counters{rx: 12, tx: 4}
    rx := $&c.rx
    tx := $&c.tx
    *rx += 8
    *tx += 6
    r := c.rx
    t := c.tx
    println("rx=${r} tx=${t}") // rx=20 tx=10

    lock := BusLock{channel: 3}
    lock.release()
    << 0
}
```

> **Contrat Mémoire & Matériel** : Le code ordinaire utilise la propriété inférée (`&x` partagé, `$&x` exclusif) avec destruction déterministe de portée et zéro GC. Seule la couche basse (noyaux d’OS, pilotes MMIO, FFI C) utilise `*raw T` dans des blocs explicites `unsafe { ... }`, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)` et `$freestanding`. Voir le [Guide du Modèle Mémoire](https://xulang.org/docs/lang/memory/).

---

## 🎯 Pourquoi Xu ? Six Capacités Clés

1. **Propriété Zéro-GC sans Enfer des Annotations de Lifetimes**
   Inférence de propriété et d’emprunts à la compilation, emprunts disjoints de champs sensibles au chemin en base 512, énumérations à charge utile de référence `Opt#&T`, vues non propriétaires `split_mut` (`[$]T`), réutilisation de slices guidée par la libération façon Perceus (`opt_drop_reuse`) et contrats linéaires `@obligation` / `@acquire` / `@release` à la compilation.
2. **Concurrence Native Multicœur M:N & Portées Structurées**
   Ordonnanceur M:N intégré sur Linux, macOS et Windows (x64 & ARM64), micro-coroutines 16 Kio à pile bornée par graphe d’appels, canaux rendez-vous zéro-copie pile-à-pile, emprunt lexical `xu.scope` et descripteurs partagés atomiques `sync.Shared#T`.
3. **Flux de Contrôle et d’Erreur Visible et sans Boilerplate**
   `<<` retourne, `>>` lève une erreur, `>>>` propage, `>>> (err) { ... }` traite au point d’appel, `<-` interrompt (`break`), `->` continue, `<<<` quitte et `${name}` interpole les identifiants tout en laissant `$` nu littéral.
4. **Compilateur AOT Multi-Cibles Auto-Hébergé (Zéro Dépendance LLVM)**
   Compilateur auto-hébergé à point fixe émettant du code machine natif directement vers Mach-O (avec signature ad-hoc intégrée), ELF (PIE/RELRO/CET), PE32+ (`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI et ELF32 MCU bare-metal (`thumbv7em`, `riscv32imac`, `xtensa-esp32`). Les binaires natifs autonomes typiques font ~32–50 Kio, avec builds rapides `--fast`, génération parallèle `-j N`, PGO et `--tensor-fusion`.
5. **Un Langage pour Toute la Pile**
   De `$freestanding` + 25 modules `#core/*` OS/matériel (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) et FFI C (`xu cbind`), jusqu’à `#simd` / `#tile` / `#tensor` + GPU multi-backends (`Metal`, `CUDA`, `Vulkan`), la cryptographie post-quantique et nationale en pur Xu (`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), l’UI native bureau (`--desktop`) et mobile (`--phone`) et le protocole de contrôle agentique XACP.
6. **Chaîne d’Outils en Boucle Fermée en Un Seul Binaire**
   `build`, `run`, `check` (`--diag-format=json`), `test`, `debug` (DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install` (MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup` et `update` dans une chaîne d’outils unifiée.

---

## ⚖️ Comparaison des Langages Système

| Dimension | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Modèle Mémoire & Sûreté** | `malloc`/`free` manuel<br>*(Risque d’UB et UAF)* | Manuel + `Allocator` explicite<br>*(Modes de sûreté à l’exécution, pas de borrow checker)* | Propriété à la compilation<br>*(Annotations explicites `'a` de lifetimes)* | GC par traçage<br>*(Pauses STW et surcoût mémoire)* | **Propriété à la compilation + inférence d’emprunt**<br>*(Zéro GC, vérifications linéaires `@obligation`, sans syntaxe `'a`)* |
| **Runtime & Taille de Binaire** | Aucun runtime (~16–50 Kio) | Aucun runtime caché (~50–500 Kio) | Runtime minimal (~400+ Kio) | GC lourd + ordonnanceur (~2+ Mio) | **Zéro GC, binaire natif compact (~32–50 Kio typique)** |
| **Concurrence** | Threads OS / bibliothèques | Threads OS / E/S explicites | Threads OS / runtimes `async` *(fonctions colorées)* | Goroutines natives + canaux | **Coroutines M:N `xu` natives + `chan` + `xu.scope`** |
| **Flux d’Erreurs & Contrôle** | Codes d’erreur / exceptions | Unions d’erreurs (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **Symbolique `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compilateur & Cross-Build** | GCC / Clang + sysroots externes | Compilation croisée intégrée (LLVM + auto-hébergé) | LLVM + toolchains cibles (`rustup`) | Compilation croisée intégrée (sans CGo) | **AOT auto-hébergé, zéro LLVM, toutes cibles intégrées** |
| **Génériques & Comptime** | Templates / macros | `comptime` de première classe | Traits + macros procédurales | Génériques (sans spécialisation) | **Génériques `#T` monomorphisés + `if const` / `for const` / `@fields(T)`** |
| **Bare-Metal & Noyaux** | Natif (unsafe partout) | Natif (`freestanding` + `@asm`) | `no_std` (lifetimes/unsafe lourds) | Non conçu pour les noyaux | **`$freestanding` natif + 25 modules `#core/*` + `unsafe` isolé** |
| **Outils & Paquets** | Fragmenté (CMake/Make/Conan) | `zig build` + paquets zon | Unifié (`cargo`) | Unifié (`go`) | **Outillage mono-binaire + MVS `xu.xun` / `xu.lock`** |
| **Batteries Incluses** | libc/STL minimale | Stdlib ciblée | Std minimale + crates.io | Riche stdlib réseau | **Riche stdlib + crypto PQC/SM + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 Preuves sur le Terrain : Construit avec Xu

Systèmes réels et dépôts de l’écosystème développés en Xu aujourd’hui :

| Projet | Ce qu’il Prouve |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Micro-noyau hybride x86_64 freestanding en pur Xu avec 60 sous-systèmes XNU/Darwin + POSIX vérifiés sur matériel (SMP, VFS, TCP/IP, Mach IPC, chargeur `.xex`). |
| [**Packages Officiels (`packages`)**](https://github.com/xulang-org/packages) | **55 paquets officiels (`v1.63.1`)** : MySQL, PostgreSQL, SQLite `dlopen` en pur Xu, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts` et GPU multi-backends (`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | Moteur multimédia, de traitement audio/vidéo et de diffusion GPU-first en pur Xu. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Moteur de jeu 2D/3D en pur Xu (`#gpu` + `#window`, PBR + ombres CSM, collision & physique 3D, GLB/OBJ/STL, éditeur natif). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Réseau fédéré E2EE post-quantique pour humains et agents IA (signatures en anneau `ristretto255`, PQ-TreeKEM hybride `X25519 + ML-KEM-768`, TLS 1.3 + ACME v2 en pur Xu). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 charges multi-langages** (0 échec Xu) mesurées sur 6 plateformes CI OS × Arch face à C (Clang), Rust (`rustc`) et Go — par ex. moyenne géométrique `1.00x` C, `0.92x` Rust et `0.59x` Go sur `macos-arm64`. |
| [**Exemples**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**Site Web**](https://github.com/xulang-org/xulang-org) | Exemples exécutables (y compris inférence LLM GGUF locale), intégration éditeur `xu-lsp` et playground WebAssembly dans le navigateur sur [xulang.org](https://xulang.org). |

---

## 🚀 Démarrage Rapide

### 1. Playground Instantané dans le Navigateur (Zéro Installation)

Essayez Xu directement dans le **[Playground en Ligne xulang.org](https://xulang.org/playground/)**. Le bac à sable WebAssembly exécute un sous-ensemble de Xu (types, flux de contrôle, structures, diagnostics d’emprunts, canaux coopératifs et démos d’UI canvas) ; les threads multicœurs, le réseau natif, le FFI C, le GPU et les apps de bureau utilisent le SDK natif.

### 2. Installer le SDK Natif

- **macOS / Linux** :
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell ou Assistant Graphique)** :
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  Ou téléchargez `xu-setup-windows-x64.exe` (assistant GUI auto-dessiné) ou `xu-setup-windows-arm64.exe` (`--yes`) depuis [GitHub Releases](https://github.com/xulang-org/xu/releases).

### 3. Compiler, Exécuter, Tester & Cross-Compiler en 30 Secondes

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # Compiler & exécuter immédiatement
xu test .                                          # Exécuter les suites fn test_*
xu build . -o hello_xu                             # Exécutable AOT natif optimisé
xu build . --target linux-arm64 -o hello_arm64     # Compilation croisée sans configuration externe
xu build . --target wasm32-wasi -o hello.wasm      # Cible WebAssembly WASI
```

### 4. Cibles Bureau, Mobile & Bare-Metal

```bash
# Paquet natif de bureau (macOS .app, Windows .exe, Linux ELF ; combinable avec --xacp)
xu build app/ --desktop -o MyApp

# Projets mobiles (appareil/simulateur iOS & Android ARM64 ; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# Squelette de noyau OS bare-metal freestanding (image ELF ~2 Kio, prête pour QEMU)
xu init --baremetal my_os && cd my_os && make qemu
```

Voir la [Référence CLI](https://xulang.org/docs/cli/), le [Guide UI Bureau](https://xulang.org/docs/ui/), le [Guide Mobile](src/ui/host/phone/README.md) et le [Guide OS & Bare-Metal](https://xulang.org/docs/os/).

---

## 🗺️ Feuille de Route

Référence : versions publiées du SDK. Voir [Statut & Limitations](https://xulang.org/docs/status/) pour les limites exactes par plateforme.

- [x] **Compilateur AOT Natif Auto-Hébergé (Sans LLVM)** : Auto-hébergement à point fixe émettant ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI et MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`)
- [x] **Propriété de Précision, Emprunts & Obligations Linéaires** : Emprunts de champs sensibles au chemin en base 512, énumérations de référence `Opt#&T`, `split_mut` (`[$]T`), `opt_drop_reuse`, contrats `@obligation` / `@acquire` / `@release` et vérification d’allocateur `XU_DEBUG_FREE`
- [x] **Concurrence M:N Multicœur & Portées Structurées** : Ordonnanceur M:N par défaut sous Linux/macOS/Windows, micro-coroutines à pile bornée de 16 Kio, canaux rendez-vous zéro-copie, `xu.scope` et `sync.Shared#T`
- [x] **Pipeline Compilateur & Optimiseur** : Mode dev `--fast`, codegen parallèle `-j N`, PGO, regalloc glouton, vectorisation NEON/AVX2, `--tensor-fusion`, tables de saut et vérifications d’équivalence MIR hors ligne par Z3
- [x] **OS Freestanding & Substrat Matériel** : `$freestanding`, 25 modules `#core/*` (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, `asm!` en ligne et `xu init --baremetal`
- [x] **Cryptographie Moderne & Post-Quantique** : `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3 et `SM2/SM3/SM4/SM9/ZUC/GMTLS` en pur Xu
- [x] **UI Native, GPU, IA & XACP** : Bureau (`--desktop`), Mobile (`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55 paquets officiels (`v1.63.1`) et contrôle agentique XACP
- [x] **Outillage Développeur & Benchmarks** : `xu debug` (DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, paquets MVS reproductibles et benchmarks multi-langages sur 161 charges et 6 plateformes face à C (Clang), Rust (`rustc`) et Go
- [ ] **Validation Runtime Complète sur Machines Cibles** : Étendre les matrices de tests sur matériel réel pour les 6 cibles hébergées OS × Arch ainsi que les cartes LoongArch64, RISC-V et MCU compilées en croisé
- [ ] **Registre Public de Paquets & Services Witness** : Héberger les services publics `XUPROXY` / `XUSUMDB` et des témoins de transparence indépendants (la vérification côté client est déjà implémentée)

---

## 📚 Documentation & Politiques

- **Docs & Tutoriels** : [Démarrage](https://xulang.org/docs/start/) · [Syntaxe](https://xulang.org/docs/lang/syntax/) · [Modèle Mémoire](https://xulang.org/docs/lang/memory/) · [Concurrence](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [Référence API](https://xulang.org/api/) · [FFI Natif](https://xulang.org/docs/native/)
- **Gouvernance du Projet** : [Notes de Version](RELEASES.md) · [Politique de Sécurité (`XU-CT-CONTRACT v1`)](SECURITY.md) · [Politique de Stabilité & SemVer](STABILITY.md) · [Contribuer](CONTRIBUTING.md)
- **Benchmarks** : [Tableau de Bord 6 Plateformes en Direct](https://xulang.org/benchmarks) · [Sources de la Suite de Benchmarks](https://github.com/xulang-org/bench)

## 📖 Références et Remerciements

Le compilateur auto-hébergé de Xu, le vérificateur de propriété et d'emprunt, l'optimiseur MIR, l'allocateur de registres, le runtime M:N, la suite cryptographique, les bibliothèques de compression/calcul numérique et les noyaux tensoriels reposent sur des décennies de recherche fondamentale et de standards ouverts. Consultez [REFERENCES.md](REFERENCES.md) pour la bibliographie complète (vérifiée et mise à jour avant chaque version).

## 🤝 Communauté & Licence

- ⭐ **Ajoutez une étoile à [xulang-org/xu](https://github.com/xulang-org/xu)** pour suivre les versions et jalons du compilateur.
- 💬 **Signalez des problèmes ou proposez des idées** sur [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribuez** : Forkez le dépôt, créez une branche depuis `dev` et ouvrez une Pull Request en suivant [CONTRIBUTING.md](CONTRIBUTING.md).

Distribué sous [Xu Commercial License 1.0](LICENSE) (gratuit pour un usage personnel, non commercial et d'évaluation ; tout usage commercial, en production ou pour l'entraînement IA/ML nécessite une licence commerciale écrite — voir [xulang.org](https://xulang.org)).
