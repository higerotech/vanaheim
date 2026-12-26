//! Línea de órdenes. Solo existen las opciones del contrato: no hay forma de cambiar la clave pública ni las rutas.

use std::ffi::OsString;
use std::path::PathBuf;

use crate::fallo::Fallo;

/// Uso, que se escribe con cada error de uso (código 2).
pub const USO: &str = "uso: vanaheim-instalar --desde <tar.gz> --sumas <SHA256SUMS> --firma <SHA256SUMS.minisig> \
                       [--forzar-version]\n     vanaheim-instalar --volver";

/// Lo que se pide al instalador.
#[derive(Debug, PartialEq, Eq)]
pub enum Orden {
    /// Instalar el paquete `desde`, verificado con `sumas` y su firma `firma`.
    Instalar {
        /// El tar.gz de la release.
        desde: PathBuf,
        /// El `SHA256SUMS` de la release.
        sumas: PathBuf,
        /// La firma minisign de `SHA256SUMS`.
        firma: PathBuf,
        /// Admitir una versión inferior a la instalada (THR-023).
        forzar_version: bool,
    },
    /// Volver a la versión anterior.
    Volver,
}

/// Analiza los argumentos (sin el nombre del programa). Cualquier opción desconocida, repetida o sin su valor,
/// `--volver` junto con otra opción o la instalación sin una de las tres rutas es un error de uso.
pub fn analizar<I: IntoIterator<Item = OsString>>(args: I) -> Result<Orden, Fallo> {
    let mut desde = None;
    let mut sumas = None;
    let mut firma = None;
    let mut forzar_version = false;
    let mut volver = false;
    let mut it = args.into_iter();
    while let Some(arg) = it.next() {
        match arg.to_str() {
            Some("--desde") => poner(&mut desde, it.next(), "--desde")?,
            Some("--sumas") => poner(&mut sumas, it.next(), "--sumas")?,
            Some("--firma") => poner(&mut firma, it.next(), "--firma")?,
            Some("--forzar-version") => bandera(&mut forzar_version, "--forzar-version")?,
            Some("--volver") => bandera(&mut volver, "--volver")?,
            _ => {
                return Err(Fallo::Uso(format!(
                    "opción desconocida: {}",
                    arg.to_string_lossy()
                )));
            }
        }
    }
    if volver {
        if desde.is_some() || sumas.is_some() || firma.is_some() || forzar_version {
            return Err(Fallo::Uso("--volver no admite otras opciones".to_string()));
        }
        return Ok(Orden::Volver);
    }
    match (desde, sumas, firma) {
        (Some(desde), Some(sumas), Some(firma)) => Ok(Orden::Instalar {
            desde,
            sumas,
            firma,
            forzar_version,
        }),
        _ => Err(Fallo::Uso(
            "para instalar hacen falta --desde, --sumas y --firma".to_string(),
        )),
    }
}

fn poner(
    destino: &mut Option<PathBuf>,
    valor: Option<OsString>,
    opcion: &str,
) -> Result<(), Fallo> {
    if destino.is_some() {
        return Err(Fallo::Uso(format!("{opcion} aparece dos veces")));
    }
    match valor {
        Some(v) if !v.is_empty() && !v.to_string_lossy().starts_with("--") => {
            *destino = Some(PathBuf::from(v));
            Ok(())
        }
        _ => Err(Fallo::Uso(format!("{opcion} necesita una ruta"))),
    }
}

fn bandera(destino: &mut bool, opcion: &str) -> Result<(), Fallo> {
    if *destino {
        return Err(Fallo::Uso(format!("{opcion} aparece dos veces")));
    }
    *destino = true;
    Ok(())
}

#[cfg(test)]
mod pruebas {
    use super::{Orden, analizar};
    use crate::fallo::Fallo;
    use std::ffi::OsString;
    use std::path::PathBuf;

    fn a(args: &[&str]) -> Result<Orden, Fallo> {
        analizar(args.iter().map(OsString::from))
    }

    fn es_uso(r: Result<Orden, Fallo>) -> bool {
        matches!(r, Err(Fallo::Uso(_)))
    }

    #[test]
    fn instalar_con_las_tres_rutas() {
        let orden = a(&[
            "--desde",
            "p.tar.gz",
            "--sumas",
            "S",
            "--firma",
            "S.minisig",
        ])
        .expect("orden válida");
        assert_eq!(
            orden,
            Orden::Instalar {
                desde: PathBuf::from("p.tar.gz"),
                sumas: PathBuf::from("S"),
                firma: PathBuf::from("S.minisig"),
                forzar_version: false
            }
        );
        let orden = a(&[
            "--forzar-version",
            "--firma",
            "f",
            "--desde",
            "d",
            "--sumas",
            "s",
        ])
        .expect("orden válida");
        assert!(matches!(
            orden,
            Orden::Instalar {
                forzar_version: true,
                ..
            }
        ));
    }

    #[test]
    fn volver_solo() {
        assert_eq!(a(&["--volver"]).expect("orden válida"), Orden::Volver);
    }

    #[test]
    fn errores_de_uso() {
        let casos: &[&[&str]] = &[
            &[],
            &["--desde", "d"],
            &["--desde", "d", "--sumas", "s"],
            &["--volver", "--desde", "d", "--sumas", "s", "--firma", "f"],
            &["--volver", "--forzar-version"],
            &["--volver", "--volver"],
            &[
                "--desde", "d", "--desde", "e", "--sumas", "s", "--firma", "f",
            ],
            &["--desde"],
            &["--desde", "--sumas", "s", "--firma", "f"],
            &["--desde", "", "--sumas", "s", "--firma", "f"],
            &["--desde=d", "--sumas", "s", "--firma", "f"],
            &["-p", "otra", "--desde", "d", "--sumas", "s", "--firma", "f"],
            &["d", "--sumas", "s", "--firma", "f"],
        ];
        for caso in casos {
            assert!(es_uso(a(caso)), "{caso:?} tiene que ser un error de uso");
        }
    }
}
