<p align="center">
  <a href="https://xulang.org/fr"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Le Langage de Programmation Xu</h1>

<p align="center">
  <b>Performance Système sans GC, Propriété Inférée et Concurrence Native — Des Noyaux Bare-Metal à l’IA et aux Applications Natives</b><br>
  <sub>Compilateur AOT auto-hébergé avec backends multi-architectures propres — sans LLVM, sans ramasse-miettes et sans annotations manuelles de durées de vie.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <b>Français</b> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Playground en Ligne</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Benchmarks 6 Plateformes</b></a> &nbsp;•&nbsp;
  <a href="#-démarrage-rapide">🚀 <b>Démarrage en 30s</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notes de Version</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Téléchargements</b></a>
</p>

---

## ⚡ Xu en un Coup d’Œil

### 1. Concurrence Structurée, Vues Zéro-Copie & Erreurs Symboliques

```xu
@main
#errors

// Flux symbolique : << retourne, >> lève une erreur, >>> (err) traite localement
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

### 2. Obligations Linéaires (`@obligation`) & Emprunts Disjoints de Champs

```xu
@main

// Obligation linéaire vérifiée à la compilation : oublier .release() échoue avec XU024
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

---

## 🎯 Six Atouts Majeurs

1. **Sécurité Statique Zéro-GC sans Enfer des Lifetimes** : Inférence de propriété/emprunts, emprunts disjoints par chemin de champ, `Opt#&T`, `split_mut` (`[$]T`), réutilisation de slices (`opt_drop_reuse`) et contrats linéaires `@obligation` / `@acquire` / `@release`.
2. **Concurrence Native M:N et `xu.scope`** : Ordonnanceur multi-cœur M:N sur Linux/macOS/Windows, micro-coroutines 16 Kio, canaux rendez-vous zéro-copie et `sync.Shared#T`.
3. **Flux Symbolique Lisible** : `<<` retour, `>>` erreur, `>>>` propagation / `>>> (err)` traitement local, `<-` break, `->` continue et interpolation `${name}`.
4. **Compilateur AOT Auto-Hébergé sans LLVM** : Génère Mach-O (signature ad-hoc intégrée), ELF (PIE/RELRO/CET), PE32+, XuOS `.xex`, `wasm32-wasi`, UEFI et MCU ELF32 (`thumbv7em`/`riscv32imac`/`xtensa-esp32`) en binaires compacts (~32–50 Kio), avec `--fast`, `-j N`, PGO et `--tensor-fusion`.
5. **Un Seul Langage sur Toute la Pile** : `$freestanding` + 25 modules `#core/*`, FFI C (`xu cbind`), `#simd`/`#tile`/`#tensor` + GPU (`Metal`/`CUDA`/`Vulkan`), cryptographie post-quantique (`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`) et `SM2/3/4/9`, UI native bureau (`--desktop`) & mobile (`--phone`), protocole XACP.
6. **Chaîne d’Outils Unifiée en Un Binaire** : `build`, `run`, `check` (`--diag-format=json`), `test`, `debug`, `introspect`, `cbind`, `init`/`get`/`install` (MVS + `xu.lock`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, `update`.

---

## ⚖️ Comparaison des Langages Système

| Critère | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Mémoire & Sécurité** | Manuel *(UB / UAF)* | Manuel + `Allocator` explicite | Propriété *(lifetimes `'a`)* | GC *(pauses STW)* | **Propriété inférée + `@obligation` (zéro GC)** |
| **Runtime & Binaire** | Zéro (~16–50 Kio) | Aucun runtime caché (~50–500 Kio) | Minimal (~400+ Kio) | GC lourd (~2+ Mio) | **Zéro GC, binaire compact (~32–50 Kio)** |
| **Concurrence** | Threads OS / libs | Threads OS / E/S explicites | Threads / `async` *(coloré)* | Goroutines + canaux | **Coroutines M:N `xu` + `chan` + `xu.scope`** |
| **Erreurs & Flux** | Codes / exceptions | Unions d’erreur (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **Symbolique `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compilation Croisée** | Sysroots externes | Intégrée | LLVM + `rustup` | Intégrée (hors CGo) | **AOT auto-hébergé sans LLVM, cibles intégrées** |
| **Bare-Metal / Noyaux** | Natif (unsafe global) | Natif (`freestanding`) | `no_std` (lifetimes lourds) | Non adapté | **`$freestanding` + 25 `#core/*` + `unsafe` isolé** |

---

## 🌍 Écosystème Réel Construit en Xu

| Projet | Preuve Technique |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Micro-noyau hybride x86_64 en Xu pur avec 60 sous-systèmes XNU/Darwin + POSIX vérifiés sur matériel. |
| [**Packages Officiels (`packages`)**](https://github.com/xulang-org/packages) | **55 paquets (`v1.63.0`)** : bases de données/cache/MQ, OpenAI/Anthropic/Gemini, MCP/A2A/Agent/RAG/Guardrails/Eval, `voice_tts` et GPU multi-backends (`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | Moteur multimédia et broadcast GPU-first en Xu pur. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Moteur de jeu 2D/3D en Xu pur (`#gpu` + `#window`, PBR + ombres CSM, physique 3D, GLB/OBJ/STL). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Réseau E2EE post-quantique (`ristretto255`, hybride `X25519 + ML-KEM-768` PQ-TreeKEM, TLS 1.3 + ACME v2 en Xu pur). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 charges multi-langages** (153 publiées sur 6 plateformes ; Batch L étend à 161 avec **Zig `0.17.1`** natif aux côtés de C, Rust, Go et Swift). |

---

## 🚀 Démarrage Rapide

- **Playground Web** : [xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux** : `curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell** : `irm https://xulang.org/install.ps1 | iex` (installeurs GUI sur [GitHub Releases](https://github.com/xulang-org/xu/releases))

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 Documentation et Licence

- [Guide de Démarrage](https://xulang.org/docs/start/) · [Modèle Mémoire](https://xulang.org/docs/lang/memory/) · [Concurrence](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [Référence API](https://xulang.org/api/) · [Statut](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [Licence MIT](LICENSE)
