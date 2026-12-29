//! Deja en `VOR_COMMIT` el commit del que se compila (AC-007). Sin repositorio o sin git, dice que no se conoce.

use std::process::Command;

/// Con la ruta explícita, git no busca un repositorio en las carpetas de arriba, que sería otro.
fn git(argumentos: &[&str]) -> Option<String> {
    let salida = Command::new("git")
        .arg("--git-dir=../../.git")
        .args(argumentos)
        .output()
        .ok()?;
    let texto = String::from_utf8(salida.stdout).ok()?;
    salida.status.success().then(|| texto.trim().to_owned())
}

fn main() {
    // `HEAD` cambia con la rama y `logs/HEAD`, con cada commit. Si falta alguno, cargo repite este programa siempre.
    for fichero in ["HEAD", "logs/HEAD"] {
        let ruta = git(&["rev-parse", "--git-path", fichero]);
        println!(
            "cargo::rerun-if-changed={}",
            ruta.unwrap_or_else(|| format!("../../.git/{fichero}"))
        );
    }
    let commit = git(&["rev-parse", "--short=7", "HEAD"]);
    println!(
        "cargo::rustc-env=VOR_COMMIT={}",
        commit.unwrap_or_else(|| "commit desconocido".into())
    );
}
