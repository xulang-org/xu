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
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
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

Le compilateur auto-hébergé de Xu, le vérificateur de propriété et d'emprunts, l'optimiseur MIR, l'allocateur de registres, le runtime M:N, la suite cryptographique, les bibliothèques de compression/calcul numérique ainsi que les noyaux tensoriels et par tuiles s'appuient sur des décennies de recherche fondamentale en langages de programmation, compilation, systèmes, cryptographie, algorithmique et apprentissage automatique. Nous adressons nos sincères remerciements aux auteurs des articles, spécifications et rapports techniques ci-dessous, ainsi qu'aux communautés de recherche et de normalisation (ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS, IEEE CGO / MICRO / EuroS&P / TC, IACR, IETF, NIST, NeurIPS, ICLR, etc.). Outre la littérature académique présentée ci-après, la conception et l'ingénierie de Xu ont également tiré parti des [Rust RFCs](https://rust-lang.github.io/rfcs/) (propriété/NLL), du design de [Go Runtime & MVS](https://research.swtch.com/vgo) et d'[Abseil SwissTables](https://abseil.io/about/design/swisstables).

### Frontal du Compilateur, Propriété et Analyse des Emprunts

- **Durées de Vie Non Lexicales et Emprunts en Deux Phases (NLL & Two-Phase Borrows)** : Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — implémenté dans `src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu` et `src/xu/checker/fn_check.xu`.
- **Points Fixes d'Interprétation Abstraite et Place Capability Graphs (PCG)** : Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973) ; Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122) ([arXiv:2503.21691](https://arxiv.org/abs/2503.21691)) — projection de chemins de champs disjoints et points fixes de Kleene dans les boucles dans `src/xu/borrow/path.xu` et `src/xu/borrow/loop.xu`, avec les types linéaires `@obligation` et la généricité constante à la compilation dans `src/xu/checker/scope_move.xu`, `src/xu/checker/const_generic.xu` et `src/xu/opt/opt_layout.xu`.

### Optimisation MIR, Vectorisation et Allocation de Registres

- **Construction de l'Arbre de Dominance** : Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — implémenté dans `src/xu/opt/analysis.xu`.
- **Réduction de Force pour la Division Entière et Jump Threading Corrélé** : Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249) ; Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — implémenté dans `src/xu/opt/opt_divc.xu` et `src/xu/opt/opt_jump_thread.xu`.
- **Parallélisme au Niveau Supermot (SLP) et Look-Ahead SLP** : Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320) ; Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — implémenté dans `src/xu/opt/opt_slp.xu`, `src/xu/opt/opt_slp_la.xu` et la vectorisation SIMD prédiquée de boucles dans `src/xu/opt/opt_loop_vec.xu`.
- **Réutilisation Mémoire Sur Place Guidée par Libération (Perceus)** : Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — abaissement de libération vers réutilisation dans `src/xu/opt/opt_drop_reuse.xu`.
- **Prédiction Statique de Branchement et Placement Ext-TSP de Blocs de Base** : Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725) ; Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — implémenté dans `src/xu/opt/opt_cfg.xu`.
- **Allocation de Registres Linear-Scan et Rapide en Une Passe** : Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250) ; Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979) ; Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — implémenté dans `src/xu/codegen/regalloc.xu`, `src/xu/codegen/regalloc_fast.xu` et coloration des locales WASM dans `src/xu/codegen/wasm_opt.xu`.
- **Journaux de Transparence et Bases de Sommes Vérifiables** : IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — vérification client des journaux de transparence Merkle dans `src/internal/sumdb/mod.xu` et `src/xu/driver/dep_sumdb.xu`.

### Runtime, Concurrence, Mémoire et Hachage

- **Concurrence M:N, Canaux MPMC Sans Verrou et Tables à Adressage Ouvert** : C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585) ; Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue) ; Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — implémenté dans `src/runtime/core/sched.xu`, `src/runtime/core/chan.xu` et `src/runtime/core/map.xu`.
- **Allocateurs Segregated-Fit et Buddy** : Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — implémenté dans `src/runtime/core/core.xu` et `src/core/alloc/mod.xu`.
- **CRC Slicing-by-8 et Hachage Rapide Non Cryptographique** : Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — implémenté dans `src/hash/crc32/mod.xu`, `src/hash/crc64/mod.xu`, ainsi que XXHash/XXH3 dans `src/hash/xxhash/mod.xu`.

### Cryptographie Moderne, Post-Quantique et Protocoles Réseau

- **Cryptographie Post-Quantique sur Réseaux et KEM Hybride** : NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203), NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204) et Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — implémenté dans `src/crypto/mlkem/mod.xu`, `src/crypto/mldsa/mod.xu` et `src/crypto/kem/mod.xu`.
- **Courbes Elliptiques, Ristretto255, Couplages et Signatures en Anneau** : Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14) ; Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9) ; Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734) ; Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625) ; IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748), [*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032), [*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496) ; Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22) ; Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912) ; Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — implémenté dans `src/crypto/ed25519/mod.xu`, `src/crypto/ed448/mod.xu`, `src/crypto/ecdh/mod.xu`, `src/crypto/ristretto255/mod.xu`, `src/crypto/sm9/pairing.xu` et `src/crypto/ring/mod.xu`.
- **Chiffrement Symétrique, Hachage, KDF Dures en Mémoire et Sécurité du Transport** : NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197), NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202), IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439), [*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452), [*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693), [*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf), Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31), IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914), [*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446), [*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180), [*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113) et [*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — implémenté dans `src/crypto/aes/mod.xu`, `src/crypto/cipher/`, `src/crypto/chacha20poly1305/mod.xu`, `src/crypto/sha3/mod.xu`, `src/crypto/blake2b/mod.xu`, `src/crypto/blake3/mod.xu`, `src/crypto/argon2/mod.xu`, `src/crypto/scrypt/mod.xu`, `src/crypto/tls/mod.xu`, `src/crypto/hpke/mod.xu`, `src/net/http2/` et `src/net/websocket/`.

### Compression, Calcul Numérique, Tri, Texte et Imagerie

- **Compression Sans Perte (ANS / Zstandard, Brotli, DEFLATE et BWT)** : Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540) ; IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878), [*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932), [*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951) ; Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150) ; Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — implémenté dans `src/compress/zstd/`, `src/compress/brotli/`, `src/compress/flate/mod.xu` et `src/compress/bzip2/`.
- **Conversion Flottante, PRNGs et Arithmétique Multiprécision** : Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369) ; Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984) ; William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557) ; David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772) ; Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195) ; Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X) ; Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — implémenté dans `src/strconv/format_float.xu`, `src/strconv/parse_float.xu`, `src/strconv/fast_float.xu`, `src/math/rand/mod.xu`, `src/math/big/` et `src/math/mod.xu`.
- **Tri, Tableaux de Suffixes, Recherche de Chaînes et Expressions Régulières** : Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123) ; Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660) ; David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23) ; Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188) ; Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845) ; Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387) ; Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — implémenté dans `src/sort/pdq.xu`, `src/sort/mod.xu`, `src/index/suffixarray/mod.xu`, `src/strings/view.xu`, `src/regexp/` et les tabulations élastiques dans `src/text/tabwriter/mod.xu`.
- **Codecs d'Image, Composition et Quantification des Couleurs** : Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images* ; Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606) ; Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — implémenté dans `src/image/jpeg/idct.xu`, `src/image/draw/mod.xu` et `src/image/gif/mod.xu`.

### Noyaux Tensoriels, Tuiles et IA

- **LUT-GEMM Bas-Bit, Softmax en Ligne et PagedAttention** : Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099) ([arXiv:2407.00088](https://arxiv.org/abs/2407.00088)) ; Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867) ; Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — implémenté dans `src/tile/lut.xu`, `src/tile/pipe.xu` et `src/xu/lower/lower_tensor_attn.xu`.
- **Architectures Neuronales Modernes et Primitives d'Optimisation** : Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762) ; Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864) ; Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071) ; Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467) ; Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202) ; Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752) ; Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236) ; Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685) ; Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101) ; John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347) ; Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290) ; Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — implémenté dans `src/tensor/ops.xu`.

## 🤝 Communauté & Licence

- ⭐ **Ajoutez une étoile à [xulang-org/xu](https://github.com/xulang-org/xu)** pour suivre les versions et jalons du compilateur.
- 💬 **Signalez des problèmes ou proposez des idées** sur [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribuez** : Forkez le dépôt, créez une branche depuis `dev` et ouvrez une Pull Request en suivant [CONTRIBUTING.md](CONTRIBUTING.md).

Sous [Licence MIT](LICENSE).
