//! Directorio de trabajo en `/run`, fuera de los árboles que leen los servicios, que se borra solo.

use std::fs::{self, DirBuilder};
use std::os::unix::fs::DirBuilderExt;
use std::path::{Path, PathBuf};

use crate::fallo::Fallo;

/// Directorio 0700 que se borra al soltarlo.
pub struct Temporal(PathBuf);

impl Temporal {
    /// Crea uno vacío.
    pub fn nuevo() -> Result<Temporal, Fallo> {
        let ruta = PathBuf::from(format!("/run/vanaheim-instalar-{}", std::process::id()));
        let _ = fs::remove_dir_all(&ruta);
        DirBuilder::new()
            .mode(0o700)
            .create(&ruta)
            .map_err(|e| Fallo::es(&format!("no se pudo crear {}", ruta.display()), &e))?;
        Ok(Temporal(ruta))
    }

    /// Su ruta.
    pub fn ruta(&self) -> &Path {
        &self.0
    }
}

impl Drop for Temporal {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
